"""Tests des routes candidats (TestClient, ReplayLLMClient, SQLite en mémoire, sans réseau)."""

import io
from datetime import datetime, timedelta, timezone

import docx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.db import get_session
from app.main import create_app
from app.models.enums import CodeCritere, NiveauCritere
from app.models.tables import (
    ActionRecruteur,
    Candidat,
    Critere,
    EchangeEntretien,
    Evaluation,
    JournalTour,
    MessageCandidat,
    Offre,
)
from app.routes.candidats import get_session_factory
from app.services.llm_client import ReplayLLMClient, get_llm_client

CV = "Jean Dupont\nResponsable entrepôt chez Logix, 6 ans, encadrement de 40 personnes.\nSAP EWM.\n"
PROFIL = {
    "experiences": [{
        "poste": "Responsable entrepôt", "duree_mois": 72, "taille_equipe": 40,
        "est_encadrement_hierarchique": True, "citation": "encadrement de 40 personnes",
    }],
    "outils": [{"valeur": "SAP EWM", "citation": "SAP EWM"}],
}


def docx_bytes(texte: str) -> bytes:
    d = docx.Document()
    for ligne in texte.split("\n"):
        d.add_paragraph(ligne)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def pdf_vide() -> bytes:
    d = pymupdf.open()
    d.new_page()
    return d.tobytes()


@pytest.fixture
def ctx():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        offre = Offre(texte_annonce="x", criteres_valides=True)
        sans = Offre(texte_annonce="y")
        s.add(offre)
        s.add(sans)
        s.add(Critere(offre_id=offre.id, libelle="Management", niveau=NiveauCritere.ELIMINATOIRE,
                      code=CodeCritere.MANAGEMENT))
        w = Critere(offre_id=offre.id, libelle="WMS", niveau=NiveauCritere.ELIMINATOIRE,
                    code=CodeCritere.WMS)
        s.add(w)
        s.commit()
        offre_id, sans_id, wms_id = offre.id, sans.id, w.id

    llm = ReplayLLMClient(structured=[
        PROFIL,
        {"evaluations": [{"critere_id": str(wms_id), "statut": "rempli",
                          "citation": "SAP EWM", "explication": "ok"}]},
    ])
    app = create_app()

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides[get_session_factory] = lambda: (lambda: Session(engine))
    return TestClient(app), engine, offre_id, sans_id, llm


def test_upload_traite_et_liste(ctx):
    http, engine, offre_id, _, llm = ctx
    r = http.post(
        f"/api/offres/{offre_id}/candidats",
        files=[
            ("fichiers", ("jean.docx", docx_bytes(CV), "application/octet-stream")),
            ("fichiers", ("note.txt", b"bonjour", "text/plain")),
            ("fichiers", ("faux.pdf", b"%PDF-1.4 casse", "application/pdf")),
            ("fichiers", ("scan.pdf", pdf_vide(), "application/pdf")),
            ("fichiers", ("gros.pdf", b"%PDF-" + b"0" * (5 * 1024 * 1024), "application/pdf")),
        ],
    )
    assert r.status_code == 202
    data = r.json()
    assert {a["nom_fichier"] for a in data["acceptes"]} == {"jean.docx", "scan.pdf"}
    codes = {x["nom_fichier"]: x["code"] for x in data["rejetes"]}
    assert codes == {"note.txt": "type_non_supporte", "faux.pdf": "corrompu", "gros.pdf": "trop_volumineux"}
    assert all(x["message"] for x in data["rejetes"])

    liste = http.get(f"/api/offres/{offre_id}/candidats").json()
    assert liste["total"] == 2
    par_nom = {c["nom_fichier"]: c for c in liste["candidats"]}
    ok = par_nom["jean.docx"]
    assert ok["etat_traitement"] == "termine" and ok["verdict"] == "a_rencontrer"
    assert ok["groupe"] == "a_rencontrer" and ok["motif_principal"]
    assert ok["etat_pre_entretien"] == "non_invite" and ok["nb_alertes"] == 0
    scan = par_nom["scan.pdf"]
    assert scan["etat_traitement"] == "a_traiter_manuellement" and scan["verdict"] is None
    assert scan["nb_alertes"] == 1
    assert liste["compteurs"]["a_rencontrer"] == 1 and liste["compteurs"]["sans_verdict"] == 1

    # filtres
    f = lambda q: http.get(f"/api/offres/{offre_id}/candidats?{q}").json()["total"]  # noqa: E731
    assert f("verdict=a_rencontrer") == 1 and f("verdict=non_retenu") == 0
    assert f("etat=a_traiter_manuellement") == 1
    assert f("avec_alertes=true") == 1

    # fiche complète
    d = http.get(f"/api/candidats/{ok['id']}").json()
    assert "Jean" in d["texte_original"] and "Jean" not in d["texte_anonymise"]
    assert d["regles_appliquees"] and len(d["statuts_criteres"]) == 2
    assert d["profil_structure"]["experiences"]
    assert "api_key" not in str(d).lower()
    scan_d = http.get(f"/api/candidats/{scan['id']}").json()
    assert "scanné" in scan_d["alertes"][0]["message"]


def test_offre_sans_criteres_valides_409(ctx):
    http, _, _, sans_id, _ = ctx
    r = http.post(f"/api/offres/{sans_id}/candidats", files=[("fichiers", ("a.docx", docx_bytes(CV), ""))])
    assert r.status_code == 409 and "critères" in r.json()["detail"]
    assert http.post(f"/api/offres/{sans_id}/candidats").status_code in (400, 409)


def test_offre_inconnue_404(ctx):
    http, *_ = ctx
    from uuid import uuid4
    assert http.get(f"/api/offres/{uuid4()}/candidats").status_code == 404
    assert http.get(f"/api/candidats/{uuid4()}").status_code == 404
    assert http.delete(f"/api/candidats/{uuid4()}").status_code == 404


def test_reponse_en_retard_apres_7_jours(ctx):
    http, engine, offre_id, _, _ = ctx
    with Session(engine) as s:
        vieux = Candidat(offre_id=offre_id, nom_fichier="v.docx",
                         depose_le=datetime.now(timezone.utc) - timedelta(days=8))
        recent = Candidat(offre_id=offre_id, nom_fichier="r.docx",
                          depose_le=datetime.now(timezone.utc) - timedelta(days=2))
        repondu = Candidat(offre_id=offre_id, nom_fichier="ok.docx",
                           depose_le=datetime.now(timezone.utc) - timedelta(days=9))
        s.add_all([vieux, recent, repondu])
        s.commit()
        s.add(MessageCandidat(candidat_id=repondu.id, contenu="m", statut="envoyé (simulé)"))
        s.commit()
    cands = {c["nom_fichier"]: c for c in
             http.get(f"/api/offres/{offre_id}/candidats").json()["candidats"]}
    assert cands["v.docx"]["reponse_en_retard"] is True and cands["v.docx"]["nb_alertes"] == 1
    assert cands["r.docx"]["reponse_en_retard"] is False
    assert cands["ok.docx"]["reponse_en_retard"] is False
    assert http.get(f"/api/offres/{offre_id}/candidats?en_retard=true").json()["total"] == 1


def test_suppression_rgpd_en_cascade(ctx):
    http, engine, offre_id, _, _ = ctx
    with Session(engine) as s:
        c = Candidat(offre_id=offre_id, texte_original="secret")
        autre = Candidat(offre_id=offre_id)
        s.add_all([c, autre])
        s.commit()
        s.add(EchangeEntretien(candidat_id=c.id, question_id="q1", transcript="t", input_mode="text"))
        s.add(MessageCandidat(candidat_id=c.id, contenu="m"))
        s.add(ActionRecruteur(candidat_id=c.id, type="inviter"))
        s.add(JournalTour(candidat_id=c.id, question_id="q1", input_mode="text", reponse="t",
                          analyse_disponible=True, est_ambigu=False, est_hors_sujet=False,
                          est_insulte=False, demande_humain=False, non_reponse=False,
                          reformulation=False))
        s.add(Evaluation(candidat_id=c.id, statut="termine"))
        s.add(EchangeEntretien(candidat_id=autre.id, question_id="q1", transcript="t", input_mode="text"))
        s.commit()
        cid, autre_id = c.id, autre.id
    assert http.delete(f"/api/candidats/{cid}").status_code == 204
    assert http.get(f"/api/candidats/{cid}").status_code == 404
    with Session(engine) as s:
        # RGPD : aucune donnée du candidat ne doit rester, y compris le journal et l'évaluation.
        for table in (EchangeEntretien, MessageCandidat, ActionRecruteur, JournalTour, Evaluation):
            assert s.exec(select(table).where(table.candidat_id == cid)).all() == []
        assert s.get(Candidat, autre_id) is not None
        assert len(s.exec(select(EchangeEntretien).where(EchangeEntretien.candidat_id == autre_id)).all()) == 1
