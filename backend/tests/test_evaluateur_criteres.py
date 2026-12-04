"""Tests de l'EvaluateurCriteres avec ReplayLLMClient (aucun appel réseau)."""

from uuid import uuid4

from sqlmodel import Session

from app.db import create_db_and_tables, make_engine
from app.models.enums import CodeCritere, NiveauCritere, StatutCritere
from app.models.schemas import ExperienceProfil, ItemAvecCitation, ProfilStructure
from app.models.tables import Critere, Offre
from app.services.evaluateur_criteres import evaluer
from app.services.llm_client import ReplayLLMClient
from app.services.moteur_regles import calcule_verdict

OFFRE = uuid4()


def crit(libelle, niveau, code=None):
    return Critere(offre_id=OFFRE, libelle=libelle, niveau=niveau, code=code)


def exp(poste, mois, taille, manager, citation):
    return ExperienceProfil(
        poste=poste, duree_mois=mois, taille_equipe=taille,
        est_encadrement_hierarchique=manager, citation=citation,
    )


CV_FR = (
    "Responsable entrepôt chez Logix, 6 ans, encadrement de 40 personnes. "
    "Maîtrise de SAP EWM. Français langue maternelle. Bac+3 logistique."
)
CV_EN = "Warehouse manager, 3 years, team of 12. Skilled in SAP EWM. French: B1. English: C1."


def llm_item(c, statut, citation=None, explication="ok"):
    return {"critere_id": str(c.id), "statut": statut, "citation": citation, "explication": explication}


async def test_management_calcule_par_code_pour_trois_profils():
    c = crit("Management", NiveauCritere.ELIMINATOIRE, CodeCritere.MANAGEMENT)
    profils = {
        "karim": ([exp("Responsable entrepôt", 72, 40, True, "encadrement de 40 personnes")], StatutCritere.REMPLI),
        "lea": ([exp("Chef d'équipe", 36, 15, True, "équipe de 15")], StatutCritere.PARTIEL),
        "ines": ([exp("Superviseur", 48, None, True, "supervise une équipe")], StatutCritere.INCONNU),
    }
    for experiences, attendu in profils.values():
        llm = ReplayLLMClient()
        res = await evaluer([c], CV_FR, ProfilStructure(experiences=experiences), llm)
        assert llm.calls == []  # aucun appel LLM : tout est calculé
        assert res.statuts[0].statut == attendu
        assert res.statuts[0].source == "calcule"
        assert not any(a.type == "management_non_identifie" for a in res.alertes)


async def test_statut_llm_avec_citation_verifiee_et_cv_delimite():
    m = crit("Management", NiveauCritere.ELIMINATOIRE, CodeCritere.MANAGEMENT)
    w = crit("WMS", NiveauCritere.ELIMINATOIRE, CodeCritere.WMS)
    llm = ReplayLLMClient(structured=[{"evaluations": [llm_item(w, "rempli", "Maîtrise de SAP  EWM")]}])
    profil = ProfilStructure(experiences=[exp("Responsable entrepôt", 72, 40, True, "encadrement de 40 personnes")])
    res = await evaluer([m, w], CV_FR, profil, llm)
    r = res.statuts[1]
    assert (r.statut, r.source, r.citation) == (StatutCritere.REMPLI, "llm", "Maîtrise de SAP  EWM")
    assert len(llm.calls) == 1  # un seul appel
    assert "<cv_text>" in llm.calls[0][1][0]
    assert res.entrees_moteur[str(w.id)].niveau == NiveauCritere.ELIMINATOIRE
    assert calcule_verdict(res.entrees_moteur).verdict == "a_rencontrer"


async def test_citation_alteree_retrogradee_inconnu_avec_alerte():
    w = crit("WMS", NiveauCritere.ELIMINATOIRE, CodeCritere.WMS)
    llm = ReplayLLMClient(structured=[{"evaluations": [llm_item(w, "rempli", "Expert Manhattan WMS")]}])
    res = await evaluer([w], CV_FR, None, llm)
    assert res.statuts[0].statut == StatutCritere.INCONNU
    assert res.statuts[0].citation is None
    assert any(a.type == "citation_rejetee" for a in res.alertes)


async def test_statut_sans_citation_et_absence_d_information_donnent_inconnu():
    a = crit("WMS", NiveauCritere.IMPORTANT, CodeCritere.WMS)
    b = crit("Anglais", NiveauCritere.IMPORTANT, CodeCritere.ANGLAIS)
    d = crit("Dispo", NiveauCritere.APPRECIE, CodeCritere.DISPONIBILITE)
    llm = ReplayLLMClient(structured=[{"evaluations": [
        llm_item(a, "non_rempli", None),
        llm_item(b, "inconnu", None),
    ]}])  # d absent de la réponse
    res = await evaluer([a, b, d], CV_FR, None, llm)
    assert [s.statut for s in res.statuts] == [StatutCritere.INCONNU] * 3
    assert [x.type for x in res.alertes].count("citation_rejetee") == 1


async def test_francais_evalue_sur_niveau_declare_cv_anglais():
    f = crit("Français", NiveauCritere.ELIMINATOIRE, CodeCritere.FRANCAIS)
    llm = ReplayLLMClient(structured=[{"evaluations": [llm_item(f, "partiel", "French: B1")]}])
    profil = ProfilStructure(langues=[ItemAvecCitation(valeur="Français B1", citation="French: B1")])
    res = await evaluer([f], CV_EN, profil, llm)
    assert res.statuts[0].statut == StatutCritere.PARTIEL
    assert res.entrees_moteur[str(f.id)].est_francais is True
    prompt = llm.calls[0][1][0]
    assert "Français B1" in prompt and "quelle que soit la langue" in prompt
    v = calcule_verdict(res.entrees_moteur)
    assert v.verdict == "a_examiner"  # protection linguistique 6.1


async def test_formation_equivalence_par_experience_logistique():
    fo = crit("Bac+3", NiveauCritere.IMPORTANT, CodeCritere.FORMATION)
    llm = ReplayLLMClient(structured=[{"evaluations": [llm_item(fo, "non_rempli", "Bac+3 logistique")]}])
    profil = ProfilStructure(experiences=[
        exp("Responsable entrepôt", 48, 12, True, "Warehouse manager, 3 years"),
        exp("Cariste", 24, None, False, "Warehouse manager, 3 years"),
    ])
    res = await evaluer([fo], CV_FR, profil, llm)
    assert res.statuts[0].statut == StatutCritere.REMPLI
    assert res.statuts[0].source == "calcule"


async def test_sans_code_repli_llm_avec_alerte_management_non_identifie():
    m = crit("Management", NiveauCritere.ELIMINATOIRE)
    llm = ReplayLLMClient(structured=[{"evaluations": [llm_item(m, "rempli", "encadrement de 40 personnes")]}])
    res = await evaluer([m], CV_FR, None, llm)
    assert res.statuts[0].source == "llm"
    assert res.statuts[0].statut == StatutCritere.REMPLI
    assert any(a.type == "management_non_identifie" for a in res.alertes)
    assert res.entrees_moteur[str(m.id)].est_francais is False


async def test_echec_llm_persistant_donne_inconnu_sans_exception():
    w = crit("WMS", NiveauCritere.ELIMINATOIRE, CodeCritere.WMS)
    res = await evaluer([w], CV_FR, None, ReplayLLMClient(structured=[{"x": 1}, {"x": 2}]))
    assert res.statuts[0].statut == StatutCritere.INCONNU
    assert any(a.type == "evaluation_echec" for a in res.alertes)


def test_code_critere_persiste_en_base(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 't.sqlite'}")
    create_db_and_tables(engine)
    offre = Offre(texte_annonce="a")
    avec = Critere(offre_id=offre.id, libelle="M", niveau=NiveauCritere.ELIMINATOIRE, code=CodeCritere.MANAGEMENT)
    sans = Critere(offre_id=offre.id, libelle="X", niveau=NiveauCritere.APPRECIE)
    id_avec, id_sans = avec.id, sans.id
    with Session(engine) as s:
        s.add(offre); s.commit()
        s.add(avec); s.add(sans); s.commit()
    with Session(engine) as s:
        assert s.get(Critere, id_avec).code == CodeCritere.MANAGEMENT
        assert s.get(Critere, id_sans).code is None
