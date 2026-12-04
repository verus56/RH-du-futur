"""Nom d'affichage du candidat : extraction, migration/backfill, endpoints, jamais envoyé au LLM."""
import io
import os
from pathlib import Path

import docx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.db import create_db_and_tables, get_session, renseigner_noms_manquants
from app.main import create_app
from app.models.enums import CodeCritere, NiveauCritere
from app.models.tables import Candidat, Critere, Offre
from app.services import parseur_cv
from app.services.anonymiseur import extraire_nom
from app.services.llm_client import ReplayLLMClient, get_llm_client
from app.services.pipeline_cv import process_candidat
from app.routes.candidats import nom_depuis_fichier

DOSSIER = Path(
    r"C:\Users\thame\Downloads\Test Full Stack IA - La RH du futur - Dossier candidat-20261201T202726Z-1-001\Dossier candidat"
)
ATTENDUS = {
    "CV 01": "Karim Benali",
    "CV 02": "Léa Fontaine",
    "CV 03": "Thomas Rey",
    "CV 04": "Inès Morel",
    "CV 05": "Paul Vasseur",
    "CV 06": "Ana Ribeiro",
}


def _cvs_reels():
    if not DOSSIER.is_dir():
        return []
    return sorted(p for p in DOSSIER.glob("CV *.docx") if not p.name.startswith("~$"))


@pytest.mark.skipif(not _cvs_reels(), reason="CV d'exemple absents")
def test_extraction_sur_les_6_cv_reels():
    trouves = {}
    for p in _cvs_reels():
        r = parseur_cv.parse(p.read_bytes(), "")
        trouves[p.name[:5]] = extraire_nom(r.text)
    assert trouves == ATTENDUS


@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("Karim BENALI\nResponsable d'entrepôt\n", "Karim Benali"),
        ("Jean-Pierre DUPONT\nChef\n", "Jean-Pierre Dupont"),
        ("\n\nInès MOREL\nCheffe de rayon\n", "Inès Morel"),
        ("Élodie D'ARC\nConsultante\n", "Élodie D'Arc"),
        ("Jean Dupont\nResponsable entrepôt chez Logix\n", "Jean Dupont"),
    ],
)
def test_extraction_synthetique(texte, attendu):
    assert extraire_nom(texte) == attendu


@pytest.mark.parametrize(
    "texte",
    [None, "", "Curriculum Vitae\nProfil\n", "responsable entrepôt\nlyon 69 · 06 41 27 83 90\n",
     "Lyon (69) · karim@mail.fr\nExpérience 12 ans\n"],
)
def test_extraction_incertaine_retourne_none(texte):
    assert extraire_nom(texte) is None


def test_nom_depuis_fichier():
    assert nom_depuis_fichier("CV 01 - Karim Benali.docx") == "Karim Benali"
    assert nom_depuis_fichier("marie_curie.pdf") == "Marie Curie"
    assert nom_depuis_fichier("cv01_karim_benali.docx") == "Karim Benali"
    assert nom_depuis_fichier("CV 02 - Léa Fontaine.DOCX") == "Léa Fontaine"
    assert nom_depuis_fichier("ThameurHamzaoui-dcv.pdf") == "Thameur Hamzaoui"
    assert nom_depuis_fichier("Cvetkovic.pdf") == "Cvetkovic"
    assert nom_depuis_fichier("KARIM BENALI.pdf") == "Karim Benali"
    assert nom_depuis_fichier("CV 01.docx") in ("CV 01", "Cv 01")
    assert nom_depuis_fichier(None) is None
    assert nom_depuis_fichier("   ") is None
    for brut in ("CV 01 - Karim Benali.docx", "x_y.pdf", "CV 03.docx", "rapport.docx"):
        assert not (nom_depuis_fichier(brut) or "").lower().endswith((".docx", ".pdf"))


def test_lecture_paresseuse_persiste_le_nom(ctx_paresseux):
    """Ancien serveur / base non migrée : nom_affiche NULL, texte_original présent -> calculé et persisté."""
    client, (offre, cid), engine = ctx_paresseux
    d = client.get(f"/api/candidats/{cid}").json()
    assert d["nom"] == "Karim Benali" and d["nom_affiche"] == "Karim Benali"
    with Session(engine) as s:
        assert s.get(Candidat, cid).nom_affiche == "Karim Benali"  # persisté
    liste = client.get(f"/api/offres/{offre}/candidats").json()["candidats"]
    assert liste[0]["nom"] == "Karim Benali"


def test_lecture_paresseuse_sans_texte_replie_sur_le_fichier(ctx_paresseux):
    client, (offre, _), engine = ctx_paresseux
    with Session(engine) as s:
        autre = Candidat(offre_id=offre, nom_fichier="CV 05 - Paul Vasseur.docx")
        s.add(autre)
        s.commit()
        aid = autre.id
    d = client.get(f"/api/candidats/{aid}").json()
    assert d["nom"] == "Paul Vasseur" and d["nom_affiche"] is None
    assert ".docx" not in d["nom"]


def test_lecture_paresseuse_ne_modifie_pas_un_nom_existant(ctx_paresseux):
    client, (_, cid), engine = ctx_paresseux
    with Session(engine) as s:
        c = s.get(Candidat, cid)
        c.nom_affiche = "Saisi Manuellement"
        s.add(c)
        s.commit()
    assert client.get(f"/api/candidats/{cid}").json()["nom"] == "Saisi Manuellement"


def test_backfill_et_idempotence(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'b.sqlite').as_posix()}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        o = Offre(texte_annonce="x")
        s.add(o)
        s.commit()
        a = Candidat(offre_id=o.id, texte_original="Léa FONTAINE\nAdjointe\n")
        b = Candidat(offre_id=o.id, texte_original="rien d'identifiable\n")
        c = Candidat(offre_id=o.id, texte_original="Paul VASSEUR\nChef\n", nom_affiche="Déjà Saisi")
        s.add_all([a, b, c])
        s.commit()
        ids = (a.id, b.id, c.id)
    # colonne absente d'une ancienne base : la migration additive la recrée
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE candidat SET nom_affiche = NULL WHERE nom_affiche = 'Déjà Saisi'")
        conn.exec_driver_sql("UPDATE candidat SET nom_affiche = 'Déjà Saisi' WHERE id = :i".replace(":i", f"'{ids[2].hex}'"))
    create_db_and_tables(engine)
    with Session(engine) as s:
        assert s.get(Candidat, ids[0]).nom_affiche == "Léa Fontaine"
        assert s.get(Candidat, ids[1]).nom_affiche is None
        assert s.get(Candidat, ids[2]).nom_affiche == "Déjà Saisi"  # jamais écrasé
    assert renseigner_noms_manquants(engine) == 0


def test_migration_ajoute_la_colonne(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'm.sqlite').as_posix()}")
    SQLModel.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE candidat DROP COLUMN nom_affiche")
    create_db_and_tables(engine)
    with engine.connect() as conn:
        cols = [r[1] for r in conn.exec_driver_sql("PRAGMA table_info(candidat)")]
    assert "nom_affiche" in cols


@pytest.fixture
def ctx():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        o = Offre(texte_annonce="x", criteres_valides=True)
        s.add(o)
        s.commit()
        avec = Candidat(offre_id=o.id, nom_fichier="CV 01 - Karim Benali.docx", nom_affiche="Karim Benali")
        sans = Candidat(offre_id=o.id, nom_fichier="CV 09 - Zoé Petit.docx")
        s.add_all([avec, sans])
        s.commit()
        ids = (o.id, avec.id, sans.id)
    app = create_app()

    def _s():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _s
    return TestClient(app), ids, engine


@pytest.fixture
def ctx_paresseux():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        o = Offre(texte_annonce="x", criteres_valides=True)
        s.add(o)
        s.commit()
        c = Candidat(
            offre_id=o.id, nom_fichier="CV 01 - Karim Benali.docx",
            texte_original="Karim BENALI\nResponsable d'entrepôt logistique\nLyon (69)\n",
        )
        s.add(c)
        s.commit()
        ids = (o.id, c.id)
    app = create_app()

    def _s():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _s
    return TestClient(app), ids, engine


def test_endpoints_exposent_nom(ctx):
    client, (offre, avec, sans), _ = ctx
    liste = {c["id"]: c for c in client.get(f"/api/offres/{offre}/candidats").json()["candidats"]}
    assert liste[str(avec)]["nom"] == "Karim Benali"
    assert liste[str(avec)]["nom_affiche"] == "Karim Benali"
    assert liste[str(avec)]["nom_fichier"] == "CV 01 - Karim Benali.docx"
    assert liste[str(sans)]["nom"] == "Zoé Petit"  # repli : nom de fichier nettoyé
    assert liste[str(sans)]["nom_affiche"] is None
    d = client.get(f"/api/candidats/{avec}").json()
    assert (d["nom"], d["nom_affiche"], d["nom_fichier"]) == (
        "Karim Benali", "Karim Benali", "CV 01 - Karim Benali.docx")


def test_nom_supprime_avec_le_candidat(ctx):
    client, (_, avec, _), engine = ctx
    assert client.delete(f"/api/candidats/{avec}").status_code == 204
    with Session(engine) as s:
        assert s.get(Candidat, avec) is None


def _docx(texte: str) -> bytes:
    d = docx.Document()
    for ligne in texte.split("\n"):
        d.add_paragraph(ligne)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


async def test_pipeline_renseigne_le_nom_et_ne_l_envoie_jamais_au_llm():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    create_db_and_tables(engine)
    with Session(engine) as s:
        o = Offre(texte_annonce="x")
        s.add(o)
        s.commit()
        w = Critere(offre_id=o.id, libelle="WMS", niveau=NiveauCritere.ELIMINATOIRE, code=CodeCritere.WMS)
        s.add(w)
        c = Candidat(offre_id=o.id)
        s.add(c)
        s.commit()
        oid, wid, cid = o.id, w.id, c.id
    profil = {"experiences": [{"poste": "Responsable", "duree_mois": 72, "taille_equipe": 40,
                               "est_encadrement_hierarchique": True, "citation": "40 personnes"}],
              "outils": [{"valeur": "SAP EWM", "citation": "SAP EWM"}]}
    ev = {"evaluations": [{"critere_id": str(wid), "statut": "rempli", "citation": "SAP EWM",
                           "explication": "ok"}]}
    llm = ReplayLLMClient(structured=[profil, ev])
    texte = "Karim BENALI\nResponsable chez Logix, 6 ans, 40 personnes.\nMaîtrise de SAP EWM.\n"
    await process_candidat(cid, lambda: Session(engine), llm, fichier=_docx(texte))
    with Session(engine) as s:
        assert s.get(Candidat, cid).nom_affiche == "Karim Benali"
    assert llm.calls
    for _, args in llm.calls:
        prompt = str(args[0]).lower()
        assert "karim" not in prompt and "benali" not in prompt
