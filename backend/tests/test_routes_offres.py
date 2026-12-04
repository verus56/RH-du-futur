"""Tests des routes /api/offres (TestClient, ReplayLLMClient, SQLite en mémoire)."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.main import create_app
from app.services.llm_client import LLMApiKeyMissingError, ReplayLLMClient, get_llm_client

ANNONCE = (
    "Responsable d'entrepôt logistique (ORV-LOG-2611). 5 ans de management d'équipes de 30+ "
    "personnes, maîtrise d'un WMS, anglais professionnel, Bac+3, horaires décalés."
)
VALIDE = {
    "criteres": [
        {"libelle": "Management", "niveau": "eliminatoire", "description": "5 ans", "code": "management"},
        {"libelle": "WMS", "niveau": "eliminatoire", "description": "WMS", "code": "wms"},
        {"libelle": "CACES", "niveau": "apprecie", "description": "CACES"},
    ]
}


@pytest.fixture
def ctx():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    app = create_app()

    def _session():
        with Session(engine) as s:
            yield s

    client = ReplayLLMClient(structured=[VALIDE])
    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_llm_client] = lambda: client
    return TestClient(app), client


def test_creation_retourne_criteres_non_valides(ctx):
    http, _ = ctx
    r = http.post("/api/offres", json={"texte_annonce": ANNONCE})
    assert r.status_code == 201
    data = r.json()
    assert data["criteres_valides"] is False
    assert [c["code"] for c in data["criteres"]] == ["management", "wms", None]
    assert http.get(f"/api/offres/{data['id']}").json() == data


def test_annonce_inexploitable_400(ctx):
    http, client = ctx
    r = http.post("/api/offres", json={"texte_annonce": "ok"})
    assert r.status_code == 400
    assert "annonce" in r.json()["detail"].lower()
    assert client.calls == []
    assert http.get("/api/offres").json() == []


def test_sans_cle_503(ctx):
    http, _ = ctx
    http.app.dependency_overrides[get_llm_client] = lambda: ReplayLLMClient(
        structured=[LLMApiKeyMissingError("x")]
    )
    r = http.post("/api/offres", json={"texte_annonce": ANNONCE})
    assert r.status_code == 503
    assert r.json()["code"] == "llm_api_key_missing"


def test_sortie_llm_invalide_502(ctx):
    http, _ = ctx
    bad = {"criteres": [{"libelle": "X", "niveau": "critique"}]}
    http.app.dependency_overrides[get_llm_client] = lambda: ReplayLLMClient(structured=[bad, bad])
    # ReplayLLMClient valide le schéma et lève ValidationError, relancée une fois
    r = http.post("/api/offres", json={"texte_annonce": ANNONCE})
    assert r.status_code == 502


def test_put_remplace_et_valide(ctx):
    http, _ = ctx
    oid = http.post("/api/offres", json={"texte_annonce": ANNONCE}).json()["id"]
    nouveaux = [
        {"libelle": "Français", "niveau": "eliminatoire", "description": "C1", "code": "francais"},
        {"libelle": "Anglais", "niveau": "important", "code": "anglais"},
    ]
    r = http.put(f"/api/offres/{oid}/criteres", json={"criteres": nouveaux})
    assert r.status_code == 200
    data = r.json()
    assert data["criteres_valides"] is True and data["criteres_valides_le"]
    assert [c["libelle"] for c in data["criteres"]] == ["Français", "Anglais"]
    assert http.get(f"/api/offres/{oid}").json()["criteres"] == data["criteres"]
    liste = http.get("/api/offres").json()
    assert liste[0]["nb_criteres"] == 2 and liste[0]["criteres_valides"] is True


@pytest.mark.parametrize(
    "critere",
    [
        {"libelle": "A", "niveau": "critique"},
        {"libelle": "A", "niveau": "important", "code": "inconnu"},
        {"libelle": "  ", "niveau": "important"},
    ],
)
def test_put_rejette_valeurs_invalides(ctx, critere):
    http, _ = ctx
    oid = http.post("/api/offres", json={"texte_annonce": ANNONCE}).json()["id"]
    assert http.put(f"/api/offres/{oid}/criteres", json={"criteres": [critere]}).status_code == 422
    assert http.put(f"/api/offres/{oid}/criteres", json={"criteres": []}).status_code == 422
    assert len(http.get(f"/api/offres/{oid}").json()["criteres"]) == 3


def test_offre_inconnue_404(ctx):
    http, _ = ctx
    oid = uuid4()
    assert http.get(f"/api/offres/{oid}").status_code == 404
    body = {"criteres": [{"libelle": "A", "niveau": "important"}]}
    assert http.put(f"/api/offres/{oid}/criteres", json=body).status_code == 404


def test_creation_renseigne_titre_et_reference_et_liste(ctx):
    http, _ = ctx
    data = http.post("/api/offres", json={"texte_annonce": ANNONCE}).json()
    assert data["titre"] == "Responsable d'entrepôt logistique"
    assert data["reference"] == "ORV-LOG-2611"
    item = http.get("/api/offres").json()[0]
    assert (item["titre"], item["reference"]) == (data["titre"], data["reference"])
    assert http.get(f"/api/offres/{data['id']}").json()["reference"] == "ORV-LOG-2611"


def test_put_renomme_titre_et_reference(ctx):
    http, _ = ctx
    oid = http.post("/api/offres", json={"texte_annonce": ANNONCE}).json()["id"]
    r = http.put(f"/api/offres/{oid}", json={"titre": "  Chef  d'entrepôt ", "reference": "X-Y-123"})
    assert r.status_code == 200 and r.json()["titre"] == "Chef d'entrepôt"
    assert r.json()["reference"] == "X-Y-123"
    # titre seul : la référence est conservée ; référence vide : effacée
    assert http.put(f"/api/offres/{oid}", json={"titre": "Autre"}).json()["reference"] == "X-Y-123"
    assert http.put(f"/api/offres/{oid}", json={"reference": " "}).json()["reference"] is None
    assert http.get(f"/api/offres/{oid}").json()["titre"] == "Autre"
    assert http.put(f"/api/offres/{oid}", json={"titre": "   "}).status_code == 422
    assert http.put(f"/api/offres/{uuid4()}", json={"titre": "A"}).status_code == 404


def test_backfill_titres_ne_touche_que_les_titres_vides():
    from app.db import renseigner_titres_manquants
    from app.models.tables import Offre

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    annonce = "GROUPE X\nCariste confirmé (H/F)\nRéf. AB-CD-1234\nMissions variées au quotidien."
    with Session(engine) as s:
        vide, espaces, garde = Offre(texte_annonce=annonce), Offre(texte_annonce=annonce, titre="  "), Offre(
            texte_annonce=annonce, titre="Mon titre", reference="MON-REF-001"
        )
        s.add_all([vide, espaces, garde])
        s.commit()
        ids = (vide.id, espaces.id, garde.id)
    assert renseigner_titres_manquants(engine) == 2
    with Session(engine) as s:
        v, e, g = (s.get(Offre, i) for i in ids)
        assert v.titre == e.titre == "Cariste confirmé (H/F)"
        assert v.reference == "AB-CD-1234" and e.reference is None  # référence déjà prise
        assert (g.titre, g.reference) == ("Mon titre", "MON-REF-001")
    assert renseigner_titres_manquants(engine) == 0
