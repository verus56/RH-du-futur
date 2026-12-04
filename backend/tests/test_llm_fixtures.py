"""Sanity des fixtures LLM enregistrées (tâche 15.1, exigence 18.17)."""

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine, select

from app.db import create_db_and_tables
from app.models.tables import Candidat, Critere
from app.seed import seed
from app.services.extracteur_offre import ExtracteurOffre
from app.services.verificateur_citations import verifie
from tests import llm_fixtures as fx

TEXTE_ANNONCE = (
    "Responsable d'entrepôt logistique pour le groupe Orvane, management d'équipes, WMS exigé."
)


@pytest.mark.parametrize("cv", sorted(fx.CVS))
def test_fixtures_valides_et_citations_verbatim(cv):
    fx.valider_schemas(cv)
    texte = fx.texte_anonymise(cv)
    citations = fx.toutes_les_citations(cv)
    assert citations
    for c in citations:
        assert verifie(c, texte), f"{cv}: citation introuvable : {c!r}"


async def test_offre_extraction_rejouee():
    offre = await ExtracteurOffre(fx.FixtureLLMClient()).extract(TEXTE_ANNONCE)
    codes = {c.code.value: c.niveau.value for c in offre.criteres}
    assert codes["management"] == codes["wms"] == codes["francais"] == "eliminatoire"
    assert codes["anglais"] == codes["formation"] == codes["disponibilite"] == "important"
    assert codes["securite"] == "apprecie"


async def test_pipeline_complet_sur_les_six_cv():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    create_db_and_tables(engine)
    llm = fx.FixtureLLMClient()
    rapport = await seed(lambda: Session(engine), llm)

    verdicts = {}
    with Session(engine) as s:
        criteres = {c.id: c.code.value for c in s.exec(select(Critere)).all()}
        for res in rapport.candidats:
            assert res.etat == "termine", (res.nom_fichier, res.alertes)
            cle = next(k for k, (f, _) in fx.CVS.items() if f == res.nom_fichier)
            verdicts[cle] = res.verdict
            c = s.get(Candidat, res.candidat_id)
            st = {criteres[x.critere_id]: x.statut.value for x in c.statuts_criteres}
            attendu = {s_["code"]: s_["statut"] for s_ in fx.statuts(cle)}
            for code, statut in attendu.items():
                if code == "formation" and statut != "rempli":
                    # règle 6.2 : >= 5 ans en poste logistique => formation « rempli » (calculé)
                    assert st[code] in (statut, "rempli"), (cle, code)
                    continue
                assert st[code] == statut, (cle, code)
            assert not [a for a in c.alertes if a.type == "citation_rejetee"], cle
    assert verdicts == fx.VERDICTS_ATTENDUS

    with Session(engine) as s:
        st = lambda cle: {  # noqa: E731
            criteres[x.critere_id]: x.statut.value
            for x in s.get(Candidat, next(r.candidat_id for r in rapport.candidats
                                          if r.nom_fichier == fx.CVS[cle][0])).statuts_criteres
        }
        assert st("karim")["management"] == "rempli"
        assert st("lea")["management"] == "partiel" and st("lea")["wms"] == "rempli"
        assert st("thomas")["management"] == "non_rempli"
        assert st("ines")["management"] == "non_rempli" and st("ines")["wms"] == "non_rempli"
        assert st("paul")["management"] == "partiel" and st("paul")["wms"] == "partiel"
        assert st("ana")["management"] == "rempli" and st("ana")["francais"] == "partiel"
