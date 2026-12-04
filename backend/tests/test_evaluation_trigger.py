"""Tâche 21.3 : déclenchement, exécution et relance de l'Évaluation_Finale (LLM factice, sans réseau)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.db import create_db_and_tables
from app.models.schemas import EvaluationContenu
from app.models.tables import Candidat, Evaluation
from app.services import evaluation_finale as ef
from app.services import service_entretien as svc
from app.services.llm_client import LLMApiKeyMissingError, LLMUnavailableError
from test_entretien import FakeLLM, candidat, inviter, make_env, msg

VALIDE = {
    "score_global": 70,
    "niveau_confiance": "moyen",
    "points_forts": [],
    "competences_manquantes": [],
    "analyse_reponses": [],
    "recommandation": {"valeur": "approfondir", "argumentaire": "À préciser."},
    "limites": [],
}
INSULTES = ("connard", "idiot", "nul")


class EvalLLM(FakeLLM):
    """Entretien piloté par FakeLLM ; l'évaluation suit ``evals`` (dict valide ou exception)."""

    def __init__(self, evals=None):
        super().__init__([{"est_insulte": True}] * 3)
        self.evals = list(evals if evals is not None else [VALIDE])
        self.nb_eval = 0

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        if json_schema is EvaluationContenu:
            self.nb_eval += 1
            sortie = self.evals.pop(0) if self.evals else VALIDE
            if isinstance(sortie, Exception):
                raise sortie
            return sortie
        return await super().complete_structured(prompt, json_schema, model, timeout)


def env(llm):
    http, engine, cid = make_env(llm)
    token = inviter(http, cid)
    return http, engine, cid, token


def cloturer_http(http, token, mots=INSULTES):
    for t in mots:
        r = msg(http, token, t)
    assert r["clos"] is True
    return r


def evaluations(engine, cid):
    with Session(engine) as s:
        return s.exec(select(Evaluation).where(Evaluation.candidat_id == cid)).all()


def ev(engine, cid):
    (e,) = evaluations(engine, cid)
    return e


class Collecteur:
    def __init__(self):
        self.taches = []

    def add_task(self, f, *a, **k):
        self.taches.append((f, a, k))


def factory(engine):
    return lambda: Session(engine)


# --------------------------------------------------------------------------- déclenchement
def test_cloture_cree_l_evaluation_et_la_date_de_fin():
    http, engine, cid, token = env(EvalLLM())
    cloturer_http(http, token)
    e = ev(engine, cid)
    assert e.statut == "termine" and e.contenu.score_global == 70
    assert e.modele and e.calculee_le is not None and e.motif_echec is None
    assert candidat(engine, cid).entretien_termine_le is not None


def test_cloture_repetee_sans_doublon_ni_seconde_tache():
    llm = EvalLLM()
    http, engine, cid, token = env(llm)
    cloturer_http(http, token)
    http.post(f"/api/entretien/{token}/messages", json={"message": "encore"})
    with Session(engine) as s:
        svc.cloturer(s, s.get(Candidat, cid))
    col = Collecteur()
    assert ef.declencher(cid, factory(engine), llm, col) is False and not col.taches
    assert len(evaluations(engine, cid)) == 1 and llm.nb_eval == 1


def test_declenchement_concurrent_une_seule_tache():
    llm = EvalLLM()
    http, engine, cid = make_env(llm)
    col = Collecteur()

    async def go():
        async def un():
            await asyncio.sleep(0)
            return ef.declencher(cid, factory(engine), llm, col)

        return await asyncio.gather(*(un() for _ in range(5)))

    res = asyncio.run(go())
    assert res.count(True) == 1 and len(col.taches) == 1
    assert len(evaluations(engine, cid)) == 1


def test_cle_absente_echec_sans_planter_la_cloture():
    http, engine, cid, token = env(EvalLLM([LLMApiKeyMissingError("absente")]))
    cloturer_http(http, token)  # 200 malgré l'échec
    e = ev(engine, cid)
    assert e.statut == "echec" and e.motif_echec == "clé API manquante"


def test_sortie_invalide_deux_fois_echec():
    llm = EvalLLM([{"x": 1}, {"y": 2}])
    http, engine, cid, token = env(llm)
    cloturer_http(http, token)
    e = ev(engine, cid)
    assert e.statut == "echec" and e.motif_echec and llm.nb_eval == 2


def test_cloture_repond_200_quand_le_llm_est_en_panne_verdict_inchange():
    http, engine, cid = make_env(FakeLLM(fail=True))
    token = inviter(http, cid)
    avant = candidat(engine, cid)
    verdict, alertes = avant.verdict, [a.type for a in avant.alertes]
    cloturer_http(http, token, ("espèce de connard", "ta gueule", "fuck you"))
    apres = candidat(engine, cid)
    assert ev(engine, cid).statut == "echec"
    assert apres.verdict.verdict == verdict.verdict == "a_examiner"
    assert apres.statuts_criteres == avant.statuts_criteres
    assert [a.type for a in apres.alertes] == [*alertes, "insulte"]


def test_evaluation_ne_modifie_ni_verdict_ni_statuts_ni_alertes():
    http, engine, cid, token = env(EvalLLM([VALIDE, VALIDE]))
    cloturer_http(http, token)
    c1 = candidat(engine, cid)
    assert http.post(f"/api/candidats/{cid}/evaluation/relancer").status_code == 202
    c2 = candidat(engine, cid)
    assert c2.verdict == c1.verdict and c2.statuts_criteres == c1.statuts_criteres
    assert c2.alertes == c1.alertes


# --------------------------------------------------------------------------- relance
def test_relancer_409_avant_cloture_puis_202_apres():
    llm = EvalLLM([VALIDE, {**VALIDE, "score_global": 55}])
    http, engine, cid, token = env(llm)
    r = http.post(f"/api/candidats/{cid}/evaluation/relancer")
    assert r.status_code == 409 and "pas terminé" in r.json()["detail"]
    assert evaluations(engine, cid) == []
    cloturer_http(http, token)
    r = http.post(f"/api/candidats/{cid}/evaluation/relancer")
    assert r.status_code == 202
    e = ev(engine, cid)
    assert e.statut == "termine" and e.contenu.score_global == 55 and e.version_precedente is None


def test_relancer_candidat_inconnu_404():
    import uuid

    http, *_ = make_env(EvalLLM())
    assert http.post(f"/api/candidats/{uuid.uuid4()}/evaluation/relancer").status_code == 404


def test_relance_en_echec_conserve_l_evaluation_precedente():
    llm = EvalLLM([VALIDE, LLMUnavailableError("down"), LLMUnavailableError("down")])
    http, engine, cid, token = env(llm)
    cloturer_http(http, token)
    assert http.post(f"/api/candidats/{cid}/evaluation/relancer").status_code == 202
    e = ev(engine, cid)
    assert e.statut == "echec" and e.motif_echec
    assert e.contenu is not None and e.contenu.score_global == 70


def test_version_precedente_conservee_pendant_la_relance():
    llm = EvalLLM()
    http, engine, cid, token = env(llm)
    cloturer_http(http, token)
    assert ef.reserver(factory(engine), cid, relance=True) is True
    e = ev(engine, cid)
    assert e.statut == "en_cours" and e.version_precedente.score_global == 70
    # une seconde relance pendant l'exécution est refusée (pas de seconde tâche)
    assert ef.reserver(factory(engine), cid, relance=True) is False
    assert http.post(f"/api/candidats/{cid}/evaluation/relancer").status_code == 409


# --------------------------------------------------------------------------- démarrage
def test_evaluation_en_cours_perimee_marquee_interrompue_au_demarrage():
    http, engine, cid, token = env(EvalLLM())
    with Session(engine) as s:
        s.add(Evaluation(candidat_id=cid, statut="en_cours",
                         demarree_le=datetime.now(timezone.utc) - timedelta(seconds=ef.DELAI_EN_COURS_S + 60)))
        s.commit()
    create_db_and_tables(engine)
    e = ev(engine, cid)
    assert e.statut == "echec" and e.motif_echec == "interrompue"
    assert ef.marquer_interrompues(engine) == 0  # idempotent


def test_evaluation_en_cours_recente_laissee_au_demarrage():
    http, engine, cid, token = env(EvalLLM())
    with Session(engine) as s:
        s.add(Evaluation(candidat_id=cid, statut="en_cours", demarree_le=datetime.now(timezone.utc)))
        s.commit()
    assert ef.marquer_interrompues(engine) == 0
    assert ev(engine, cid).statut == "en_cours"
