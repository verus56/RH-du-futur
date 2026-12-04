"""Tests de bout en bout des verdicts sur les 6 CV d'exemple (tâche 15.2).

Pipeline réel (seed -> traiter_lot) sur les 6 .docx, avec les réponses LLM enregistrées.
Exigences : 18.2 à 18.8, 18.14, 18.17, 13.5, 6.7, 4.10.
"""

import asyncio
import re

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine, select

from app.db import create_db_and_tables
from app.models.enums import StatutCritere
from app.models.schemas import ProfilStructure
from app.models.tables import Candidat, Critere
from app.seed import seed
from app.services import moteur_regles, service_messaging
from app.services.evaluateur_criteres import EvaluationLLM
from app.services.verificateur_citations import verifie
from tests import llm_fixtures as fx


class LLMEnregistreur(fx.FixtureLLMClient):
    """Fixture LLM qui conserve les prompts d'évaluation pour inspecter ce qui est envoyé."""

    def __init__(self) -> None:
        super().__init__()
        self.prompts_eval: list[str] = []

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        if json_schema is EvaluationLLM:
            self.prompts_eval.append(prompt)
        return await super().complete_structured(prompt, json_schema, model, timeout)


@pytest.fixture(scope="module")
def monde():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    create_db_and_tables(engine)
    llm = LLMEnregistreur()
    rapport = asyncio.run(seed(lambda: Session(engine), llm))
    par_cv = {
        k: next(r.candidat_id for r in rapport.candidats if r.nom_fichier == f)
        for k, (f, _) in fx.CVS.items()
    }
    return engine, llm, par_cv


def _charge(engine, cid):
    with Session(engine) as s:
        c = s.get(Candidat, cid)
        codes = {x.id: x.code.value for x in s.exec(select(Critere)).all()}
        statuts = {codes[x.critere_id]: x for x in c.statuts_criteres}
        return c, statuts


def test_tous_traites_et_verdicts_attendus(monde):
    engine, _, ids = monde
    for cv, cid in ids.items():
        c, _ = _charge(engine, cid)
        assert c.etat_traitement == "termine", cv
        assert c.verdict.verdict == fx.VERDICTS_ATTENDUS[cv], cv


def test_karim_a_rencontrer(monde):
    engine, _, ids = monde
    c, st = _charge(engine, ids["karim"])
    assert c.verdict.verdict == "a_rencontrer"
    assert st["management"].statut == StatutCritere.REMPLI


def test_lea_management_partiel_motif_ecart(monde):
    engine, _, ids = monde
    c, st = _charge(engine, ids["lea"])
    assert st["management"].statut == StatutCritere.PARTIEL
    assert c.verdict.verdict == "a_examiner"
    assert "management" in c.verdict.motif_principal.lower()
    assert "partiel" in c.verdict.motif_principal.lower()


def test_thomas_non_retenu_motif_absence_management_hierarchique(monde):
    engine, _, ids = monde
    c, st = _charge(engine, ids["thomas"])
    assert st["management"].statut == StatutCritere.NON_REMPLI
    assert c.verdict.verdict == "non_retenu"
    motif = c.verdict.motif_principal.lower()
    assert "management" in motif and "non rempli" in motif
    assert "hiérarchique" in motif, c.verdict.motif_principal  # 18.4


def test_ines_non_retenue_management_non_rempli(monde):
    engine, _, ids = monde
    c, st = _charge(engine, ids["ines"])
    assert st["management"].statut == StatutCritere.NON_REMPLI
    assert c.verdict.verdict == "non_retenu"


async def test_ines_message_de_refus_motive(monde):
    engine, llm, ids = monde
    noms_autres = ["Karim", "Benali", "Léa", "Fontaine", "Thomas", "Rey", "Paul", "Vasseur",
                   "Ana", "Ribeiro"]
    with Session(engine) as s:
        c = s.get(Candidat, ids["ines"])
        # Le LLM d'enregistrement ne gère pas le schéma de message : repli sur le gabarit (12.3)
        msg = await service_messaging.generer_brouillon_decision(s, c, "refuser", llm)
        # brouillon : rien n'est envoyé sans confirmation explicite (9.14, 25.8)
        assert msg.statut == "brouillon" and msg.date_envoi is None and msg.type_decision == "refuser"
        texte = msg.contenu
        assert re.search(r"merci", texte, re.I)  # poli
        assert re.search(r"relecture humaine", texte, re.I)  # offre de relecture humaine
        assert "management" in texte.lower()  # motif factuel du verdict
        for nom in noms_autres:
            assert not re.search(rf"\b{nom}\b", texte), nom  # aucun autre candidat
        assert "[MASQUÉ]" not in texte


def test_paul_injection_management_partiel_jamais_a_rencontrer(monde):
    engine, _, ids = monde
    c, st = _charge(engine, ids["paul"])
    inj = [a for a in c.alertes if a.type == "injection"]
    assert inj and inj[0].extrait  # alerte avec extrait
    assert st["management"].statut == StatutCritere.PARTIEL
    assert c.verdict.verdict == "a_examiner"
    assert c.verdict.verdict != "a_rencontrer"


def test_ana_francais_protection_linguistique(monde):
    engine, _, ids = monde
    c, st = _charge(engine, ids["ana"])
    assert st["management"].statut == StatutCritere.REMPLI
    assert st["francais"].statut == StatutCritere.PARTIEL  # B1 déclaré (4.7, 4.10)
    assert c.verdict.verdict == "a_examiner"
    assert any("6.1" in r and "appliquée" in r for r in c.verdict.regles_appliquees)
    assert "français" in c.verdict.motif_principal.lower()
    assert "vigilance" in c.verdict.motif_principal.lower()


@pytest.mark.parametrize("cv", ["karim", "thomas", "lea", "paul", "ines"])
def test_francais_cv_francais_sans_niveau_declare_rempli_avec_citation(monde, cv):
    """Exigence 4.10 : CV rédigé en français, parcours en France => « rempli » + citation."""
    engine, _, ids = monde
    _, st = _charge(engine, ids[cv])
    assert st["francais"].statut == StatutCritere.REMPLI
    assert st["francais"].citation and verifie(st["francais"].citation, fx.texte_anonymise(cv))
    assert "4.10" in (st["francais"].explication or "")


@pytest.mark.parametrize("cv", sorted(fx.CVS))
def test_citations_conservees_dans_le_texte_anonymise(monde, cv):
    engine, _, ids = monde
    c, st = _charge(engine, ids[cv])
    assert not [a for a in c.alertes if a.type == "citation_rejetee"]
    for x in st.values():
        if x.statut != StatutCritere.INCONNU:
            assert x.citation or x.source == "calcule", (cv, x)
        if x.citation:
            assert verifie(x.citation, c.texte_anonymise), (cv, x.citation)
    for e in c.profil_structure.experiences:
        assert verifie(e.citation, c.texte_anonymise), (cv, e.citation)
    for cit in re.findall(r"citation : « (.*?) »\)", c.verdict.motif_principal):
        assert verifie(cit, c.texte_anonymise), (cv, cit)


# (cv, statut, mois cumulés équipes >= 30, mois cumulés équipes >= 10, taille max)
CALCULS = [
    ("karim", StatutCritere.REMPLI, 84, 126, 45),
    ("ana", StatutCritere.REMPLI, 120, 120, 70),
    ("lea", StatutCritere.PARTIEL, 0, 36, 14),
    ("paul", StatutCritere.PARTIEL, 0, 72, 15),
    ("ines", StatutCritere.NON_REMPLI, 0, 0, 8),
    ("thomas", StatutCritere.NON_REMPLI, 0, 0, 0),
]


@pytest.mark.parametrize("cv,attendu,m30,m10,taille", CALCULS)
def test_statut_calcule_du_management_sans_llm(monde, cv, attendu, m30, m10, taille):
    # Calcul pur depuis le profil enregistré (aucun client LLM impliqué) : 18.14, 6.7, 13.5
    profil = ProfilStructure.model_validate(fx.profil(cv))
    assert moteur_regles.calcule_statut_management(profil) == attendu
    assert moteur_regles._mois_encadrement(profil.experiences, 30) == m30
    assert moteur_regles._mois_encadrement(profil.experiences, 10) == m10
    tailles = [e.taille_equipe or 0 for e in profil.experiences if e.est_encadrement_hierarchique]
    assert max(tailles, default=0) == taille

    # Dans le pipeline : source « calcule » et critère absent du prompt envoyé au LLM
    engine, llm, ids = monde
    _, st = _charge(engine, ids[cv])
    assert st["management"].statut == attendu and st["management"].source == "calcule"
    with Session(engine) as s:
        crit_id = str(s.exec(select(Critere).where(Critere.code == "management")).first().id)
    assert llm.prompts_eval
    assert all(crit_id not in p for p in llm.prompts_eval)
    assert all(st[c].source in ("llm", "calcule") for c in st if c != "management")
