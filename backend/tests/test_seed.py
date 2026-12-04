"""Script_Seed : création sans clé API, idempotence, non-retraitement des candidats terminés."""

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine, select

from app.db import create_db_and_tables
from app.models.tables import Candidat, Critere, Offre
from app.seed import CRITERES_SEED, REFERENCE_OFFRE, seed
from app.services.llm_client import LLMApiKeyMissingError


class LLMSansCle:
    """Client sans clé : lève comme MistralLLMClient, sans réseau ; compte les appels."""

    def __init__(self) -> None:
        self.appels = 0

    async def complete_structured(self, *a, **k):
        self.appels += 1
        raise LLMApiKeyMissingError("absente")


@pytest.fixture
def factory(monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    create_db_and_tables(engine)
    return lambda: Session(engine)


async def test_seed_sans_cle_cree_offre_et_candidats_a_traiter_manuellement(factory):
    rapport = await seed(factory, LLMSansCle())
    assert rapport.offre_creee and rapport.chemin == f"/offres/{rapport.offre_id}"
    assert len(rapport.candidats) == 6
    assert all(c.etat == "a_traiter_manuellement" for c in rapport.candidats)
    assert all(any("MISTRAL_API_KEY" in m for m in c.alertes) for c in rapport.candidats)
    with factory() as s:
        offre = s.exec(select(Offre).where(Offre.reference == REFERENCE_OFFRE)).one()
        assert offre.criteres_valides
        criteres = s.exec(select(Critere).where(Critere.offre_id == offre.id)).all()
        assert len(criteres) == len(CRITERES_SEED)
        assert {c.code.value for c in criteres if c.niveau.value == "eliminatoire"} == {
            "management", "wms", "francais"
        }


async def test_seed_idempotent_sans_doublon_ni_retraitement(factory):
    llm = LLMSansCle()
    premier = await seed(factory, llm)
    # Un candidat terminé ne doit pas être retraité à la relance
    termine = premier.candidats[0].candidat_id
    with factory() as s:
        c = s.get(Candidat, termine)
        c.etat_traitement = "termine"
        s.add(c)
        s.commit()
    appels_avant = llm.appels
    second = await seed(factory, llm)

    assert not second.offre_creee and second.offre_id == premier.offre_id
    with factory() as s:
        assert len(s.exec(select(Offre)).all()) == 1
        assert len(s.exec(select(Candidat)).all()) == 6
        assert len(s.exec(select(Critere)).all()) == len(CRITERES_SEED)
    assert all(not c.cree for c in second.candidats)
    traites = {c.candidat_id for c in second.candidats if c.traite_cette_fois}
    assert termine not in traites and len(traites) == 5
    assert llm.appels - appels_avant == 5


def _etat(factory):
    with factory() as s:
        offres = [(o.id, o.reference, o.criteres_valides) for o in s.exec(select(Offre)).all()]
        criteres = sorted(
            (str(c.id), c.libelle, c.niveau.value, c.code.value if c.code else None)
            for c in s.exec(select(Critere)).all()
        )
        cands = sorted(
            (str(c.id), c.empreinte_fichier, c.nom_fichier, c.etat_traitement)
            for c in s.exec(select(Candidat)).all()
        )
    return offres, criteres, cands


async def test_double_execution_meme_etat_sans_doublon(factory):
    """Exigence 17.3 : deux exécutions => même état, mêmes identifiants, aucun doublon."""
    llm = LLMSansCle()
    await seed(factory, llm)
    etat1 = _etat(factory)
    await seed(factory, llm)
    etat2 = _etat(factory)
    assert etat1 == etat2
    offres, _, cands = etat2
    assert len(offres) == 1 and len(cands) == 6
    assert len({c[1] for c in cands}) == 6  # empreintes distinctes


async def test_relance_ne_retraite_que_les_non_termines(factory):
    llm = LLMSansCle()
    premier = await seed(factory, llm)
    ids = [c.candidat_id for c in premier.candidats]
    termines = set(ids[:2])
    with factory() as s:
        for cid in termines:
            c = s.get(Candidat, cid)
            c.etat_traitement = "termine"
            s.add(c)
        s.commit()
    avant = llm.appels
    second = await seed(factory, llm)
    traites = {c.candidat_id for c in second.candidats if c.traite_cette_fois}
    assert traites == set(ids) - termines
    assert llm.appels - avant == 4
    with factory() as s:
        for cid in termines:
            assert s.get(Candidat, cid).etat_traitement == "termine"
        assert len(s.exec(select(Candidat)).all()) == 6
