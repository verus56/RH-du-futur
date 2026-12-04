"""Property 20 : placement unique et conforme à l'état (tâche 25.1).

**Validates: Requirements 21.3, 21.4, 22.2, 22.4, 22.10**
"""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.kanban import COLONNES, EtatKanban, colonne_de, sous_groupe_de
from app.main import create_app
from app.models.schemas import VerdictResult
from app.models.tables import Candidat, Offre

DATE = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
VERDICTS = ("a_rencontrer", "a_examiner", "non_retenu")

etats = st.builds(
    EtatKanban,
    verdict=st.one_of(st.none(), st.sampled_from(VERDICTS)),
    etat_traitement=st.sampled_from(("en_cours", "termine", "a_traiter_manuellement", "erreur")),
    selection_entretien_le=st.one_of(st.none(), st.just(DATE)),
    entretien_termine_le=st.one_of(st.none(), st.just(DATE)),
    decision_finale=st.one_of(st.none(), st.sampled_from(("accepter", "refuser"))),
)


def _colonne_attendue(e: EtatKanban) -> str:
    if e.entretien_termine_le is not None or e.decision_finale is not None:
        return "decision"
    if e.selection_entretien_le is not None:
        return "entretien"
    return "tri"


def _sous_groupe_attendu(e: EtatKanban, colonne: str):
    if colonne == "tri":
        if e.etat_traitement == "en_cours" or e.verdict is None:
            return "sans_verdict"
        return e.verdict
    if colonne == "decision":
        return {"accepter": "acceptes", "refuser": "refuses", None: "sans_decision"}[e.decision_finale]
    return None


# Feature: rh-du-futur-recrutement, Property 20: Placement unique et conforme à l'état
@settings(max_examples=200, deadline=None)
@given(etat=etats)
def test_placement_pur_unique_et_conforme(etat):
    col = colonne_de(etat)
    assert col in COLONNES
    assert [c for c in COLONNES if c == col] == [col]  # exactement une colonne
    assert col == _colonne_attendue(etat)
    sg = sous_groupe_de(etat)
    assert sg == _sous_groupe_attendu(etat, col)
    if col == "tri":
        assert sg in (*VERDICTS, "sans_verdict")
    elif col == "decision":
        assert sg in ("sans_decision", "acceptes", "refuses")
    else:
        assert sg is None


# Feature: rh-du-futur-recrutement, Property 20: Placement unique et conforme à l'état
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(liste=st.lists(etats, min_size=0, max_size=8))
def test_liste_api_chaque_candidat_dans_une_seule_colonne(liste):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        offre = Offre(texte_annonce="x", criteres_valides=True)
        s.add(offre)
        noms = {}
        for i, e in enumerate(liste):
            nom = f"cv{i}"
            noms[nom] = e
            s.add(Candidat(
                offre_id=offre.id, nom_fichier=nom, etat_traitement=e.etat_traitement,
                verdict=VerdictResult(verdict=e.verdict, motif_principal="m") if e.verdict else None,
                selection_entretien_le=e.selection_entretien_le,
                entretien_termine_le=e.entretien_termine_le,
                decision_finale=e.decision_finale,
            ))
        s.commit()
        offre_id = offre.id

    app = create_app()

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    r = TestClient(app).get(f"/api/offres/{offre_id}/candidats")
    assert r.status_code == 200
    data = r.json()

    assert data["total"] == len(liste)
    assert len(data["candidats"]) == len(liste)
    assert len({c["nom_fichier"] for c in data["candidats"]}) == len(liste)  # aucun doublon
    for c in data["candidats"]:
        e = noms[c["nom_fichier"]]
        col = _colonne_attendue(e)
        assert c["colonne"] == col
        assert c["sous_groupe"] == _sous_groupe_attendu(e, col)
    assert set(data["compteurs_colonnes"]) <= set(COLONNES)
    assert sum(data["compteurs_colonnes"].values()) == data["total"]
    for col in COLONNES:
        assert data["compteurs_colonnes"].get(col, 0) == sum(1 for c in data["candidats"] if c["colonne"] == col)
