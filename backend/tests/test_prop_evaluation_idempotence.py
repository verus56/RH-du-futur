"""Property 22 : idempotence du lancement de l'évaluation (tâche 25.3).

Feature: rh-du-futur-recrutement, Property 22: Idempotence du lancement de l'évaluation

**Validates: Requirements 23.1, 23.2, 23.8, 18.24, 18.27**

LLM factice (délais aléatoires, comptage des appels du prompt d'évaluation), base SQLite
temporaire, aucun réseau.
"""

from __future__ import annotations

import asyncio
import random
import shutil
import tempfile
from pathlib import Path

from hypothesis import HealthCheck, given, settings, strategies as st
from sqlmodel import Session, SQLModel, create_engine, select

from app.models.enums import NiveauCritere
from app.models.schemas import EvaluationContenu
from app.models.tables import Candidat, Critere, Evaluation, Offre
from app.services import evaluation_finale as ef
from app.services.llm_client import LLMUnavailableError

STATUTS_PERMIS = {"en_cours", "termine", "echec"}
VALIDE = {
    "score_global": 70,
    "niveau_confiance": "moyen",
    "points_forts": [],
    "competences_manquantes": [],
    "analyse_reponses": [],
    "recommandation": {"valeur": "approfondir", "argumentaire": "À préciser."},
    "limites": [],
}


class DelayedEvalLLM:
    def __init__(self, seed: int, echoue: bool):
        self.rng = random.Random(seed)
        self.echoue = echoue
        self.nb_eval = 0

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        if json_schema is EvaluationContenu:
            self.nb_eval += 1
            await asyncio.sleep(self.rng.uniform(0, 0.01))
            if self.echoue:
                raise LLMUnavailableError("down")
            return dict(VALIDE)
        raise AssertionError("appel LLM inattendu")


class Collecteur:
    def __init__(self):
        self.taches = []

    def add_task(self, f, *a, **k):
        self.taches.append((f, a, k))

    async def executer_tout(self):
        taches, self.taches = self.taches, []
        await asyncio.gather(*(f(*a, **k) for f, a, k in taches))
        return len(taches)


def _env(cloture: bool):
    from datetime import datetime, timezone

    tmp = Path(tempfile.mkdtemp(prefix="rh_p22_"))
    engine = create_engine(
        f"sqlite:///{(tmp / 'p22.sqlite').as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        offre = Offre(texte_annonce="x", criteres_valides=True)
        s.add(offre)
        s.add(Critere(offre_id=offre.id, libelle="Management", niveau=NiveauCritere.ELIMINATOIRE))
        s.commit()
        c = Candidat(offre_id=offre.id, texte_anonymise="Responsable entrepôt, 6 ans.",
                     etat_traitement="termine",
                     entretien_termine_le=datetime.now(timezone.utc) if cloture else None)
        s.add(c)
        s.commit()
        cid = c.id
    return tmp, engine, cid


def _lignes(engine, cid):
    with Session(engine) as s:
        return s.exec(select(Evaluation).where(Evaluation.candidat_id == cid)).all()


async def _declencher_n(n, cid, engine, llm, col, rng, relance):
    async def un():
        await asyncio.sleep(rng.uniform(0, 0.005))
        return await asyncio.to_thread(
            ef.declencher, cid, lambda: Session(engine), llm, col, relance=relance
        )

    return await asyncio.gather(*(un() for _ in range(n)))


@settings(max_examples=60, deadline=None, suppress_health_check=list(HealthCheck))
@given(
    n=st.integers(1, 8),
    m=st.integers(1, 8),
    k=st.integers(1, 8),
    seed=st.integers(0, 10_000),
    echoue=st.booleans(),
)
def test_property_22_idempotence_lancement_evaluation(n, m, k, seed, echoue):
    """Feature: rh-du-futur-recrutement, Property 22: Idempotence du lancement de l'évaluation"""
    tmp, engine, cid = _env(cloture=True)
    try:
        llm = DelayedEvalLLM(seed, echoue)
        col = Collecteur()
        rng = random.Random(seed)

        async def scenario():
            # n déclenchements automatiques concurrents : une seule tâche planifiée
            res = await _declencher_n(n, cid, engine, llm, col, rng, relance=False)
            assert res.count(True) == 1 and len(col.taches) == 1
            assert len(_lignes(engine, cid)) == 1
            await col.executer_tout()
            lignes = _lignes(engine, cid)
            assert len(lignes) == 1 and lignes[0].statut in STATUTS_PERMIS
            assert lignes[0].statut == ("echec" if echoue else "termine")
            # un seul job : appels bornés (1 appel, ou 1 + 1 relance interne en cas d'échec)
            appels_job = ef.MAX_TENTATIVES if echoue else 1
            assert llm.nb_eval == appels_job

            # nouveaux déclenchements automatiques après la fin : aucune ré-exécution
            res = await _declencher_n(m, cid, engine, llm, col, rng, relance=False)
            assert not any(res) and not col.taches
            assert llm.nb_eval == appels_job and len(_lignes(engine, cid)) == 1

            # k relances concurrentes : une seule exécution
            res = await _declencher_n(k, cid, engine, llm, col, rng, relance=True)
            assert res.count(True) == 1 and len(col.taches) == 1
            await col.executer_tout()
            lignes = _lignes(engine, cid)
            assert len(lignes) == 1 and lignes[0].statut in STATUTS_PERMIS
            assert llm.nb_eval == 2 * appels_job

        asyncio.run(scenario())
    finally:
        engine.dispose()
        shutil.rmtree(tmp, ignore_errors=True)


def test_relance_refusee_409_si_entretien_non_cloture():
    """Exigences 23.8, 18.24 : la route refuse (409) sans clôture et ne crée aucune évaluation."""
    from fastapi.testclient import TestClient

    from app.db import get_session
    from app.main import create_app
    from app.services.llm_client import get_llm_client

    tmp, engine, cid = _env(cloture=False)
    try:
        llm = DelayedEvalLLM(0, False)
        app = create_app()

        def _session():
            with Session(engine) as s:
                yield s

        app.dependency_overrides[get_session] = _session
        app.dependency_overrides[get_llm_client] = lambda: llm
        http = TestClient(app)
        for _ in range(3):
            assert http.post(f"/api/candidats/{cid}/evaluation/relancer").status_code == 409
        assert _lignes(engine, cid) == [] and llm.nb_eval == 0
    finally:
        engine.dispose()
        shutil.rmtree(tmp, ignore_errors=True)
