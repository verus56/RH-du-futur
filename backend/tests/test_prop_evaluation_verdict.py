"""Feature: rh-du-futur-recrutement, Property 23: L'évaluation n'altère jamais le Verdict.

**Validates: Requirements 23.9, 24.15, 18.26**

Quel que soit le contenu de l'évaluation (scores, recommandations, points forts) et l'issue
(terminé, échec, clé absente), ``executer`` laisse le Verdict, les statuts de critères, les règles
appliquées, la date de calcul et les Alertes identiques à l'octet près, ne change pas la colonne
du Kanban et ne crée ni décision ni message.
"""

from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path

from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app import kanban
from app.models.enums import StatutCritere
from app.models.schemas import (
    Alerte,
    EvaluationContenu,
    Recommandation,
    StatutCritereResultat,
    VerdictResult,
)
from app.models.tables import ActionRecruteur, Candidat, Evaluation, MessageCandidat
from app.services import evaluation_finale as ef
from app.services.llm_client import LLMApiKeyMissingError, LLMUnavailableError

CV = "Responsable entrepôt chez Logix, 6 ans, encadrement de 40 personnes, avec SAP EWM."
CHAMPS_VERDICT = {"verdict", "statuts_criteres", "alertes", "regles_appliquees", "calcule_le"}
SOURCE = Path(ef.__file__)

PROP = "Feature: rh-du-futur-recrutement, Property 23: L'évaluation n'altère jamais le Verdict"
PBT = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)

scores = st.one_of(st.integers(0, 100), st.integers(-1000, -1), st.integers(101, 100000))
recos = st.sampled_from(["accepter", "refuser", "approfondir"])
confiances = st.sampled_from(["faible", "moyen", "eleve"])
forts = st.lists(
    st.builds(
        lambda texte, src, cit: {"texte": texte, "source": src, "citation": cit},
        st.text(min_size=1, max_size=30),
        st.sampled_from(["cv", "entretien"]),
        st.sampled_from(["Responsable entrepôt", "SAP EWM", "citation inventée"]),
    ),
    max_size=4,
)
issues = st.sampled_from(["termine", "echec", "cle_absente"])


def contenu_dict(score, reco, confiance, points_forts):
    return {
        "score_global": score,
        "niveau_confiance": confiance,
        "points_forts": points_forts,
        "competences_manquantes": [],
        "analyse_reponses": [],
        "recommandation": {"valeur": reco, "argumentaire": "Argumentaire.", "references": []},
        "limites": [],
    }


class LLMStub:
    def __init__(self, issue, contenu):
        self.issue, self.contenu = issue, contenu

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        if self.issue == "cle_absente":
            raise LLMApiKeyMissingError("absente")
        if self.issue == "echec":
            raise LLMUnavailableError("down")
        return self.contenu


def nouvel_env(decision=False):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    cid_critere = __import__("uuid").uuid4()
    with Session(engine) as s:
        c = Candidat(
            offre_id=__import__("uuid").uuid4(),
            texte_anonymise=CV,
            etat_traitement="termine",
            statuts_criteres=[
                StatutCritereResultat(critere_id=cid_critere, statut=StatutCritere.REMPLI, source="calcule")
            ],
            verdict=VerdictResult(
                verdict="a_examiner",
                motif_principal="Un critère reste inconnu.",
                regles_appliquees=["R3", "R5"],
            ),
            alertes=[Alerte(type="insulte", message="Insulte détectée")],
        )
        s.add(c)
        s.commit()
        return engine, c.id


def instantane(engine, cid):
    """Sérialisation JSON canonique des champs du Verdict et du placement Kanban."""
    with Session(engine) as s:
        c = s.get(Candidat, cid)
        v = c.verdict
        d = {
            "verdict": v.model_dump(mode="json") if v else None,
            "regles_appliquees": v.regles_appliquees if v else None,
            "calcule_le": v.calcule_le.isoformat() if v else None,
            "statuts_criteres": [x.model_dump(mode="json") for x in c.statuts_criteres],
            "alertes": [a.model_dump(mode="json") for a in c.alertes],
            "kanban": {
                "selection_entretien_le": str(c.selection_entretien_le),
                "entretien_termine_le": str(c.entretien_termine_le),
                "decision_finale": c.decision_finale,
                "colonne": kanban.colonne_de(
                    kanban.EtatKanban(
                        verdict=v.verdict if v else None,
                        etat_traitement=c.etat_traitement,
                        selection_entretien_le=c.selection_entretien_le,
                        entretien_termine_le=c.entretien_termine_le,
                        decision_finale=c.decision_finale,
                    )
                ),
            },
        }
        return json.dumps(d, sort_keys=True, ensure_ascii=False)


def nb_actions_messages(engine):
    with Session(engine) as s:
        return (
            len(s.exec(select(ActionRecruteur)).all()),
            len(s.exec(select(MessageCandidat)).all()),
        )


# ----------------------------------------------------------------------- propriété dynamique
@given(score=scores, reco=recos, confiance=confiances, pf=forts, issue=issues)
@PBT
def test_prop_executer_ne_touche_pas_au_verdict(score, reco, confiance, pf, issue):
    """Feature: rh-du-futur-recrutement, Property 23: L'évaluation n'altère jamais le Verdict"""
    engine, cid = nouvel_env()
    factory = lambda: Session(engine)  # noqa: E731
    avant = instantane(engine, cid)
    actions_avant = nb_actions_messages(engine)

    assert ef.reserver(factory, cid)
    llm = LLMStub(issue, contenu_dict(score, reco, confiance, pf))
    asyncio.run(ef.executer(cid, factory, llm))

    with Session(engine) as s:
        e = s.exec(select(Evaluation).where(Evaluation.candidat_id == cid)).one()
        if issue == "termine" and 0 <= score <= 100:
            assert e.statut == "termine"
        else:
            assert e.statut == "echec"
    assert instantane(engine, cid) == avant
    assert nb_actions_messages(engine) == actions_avant


@given(score=scores, reco=recos, confiance=confiances, pf=forts)
@PBT
def test_prop_valider_evaluation_pure_scores_hors_bornes(score, reco, confiance, pf):
    """Feature: rh-du-futur-recrutement, Property 23: L'évaluation n'altère jamais le Verdict"""
    engine, cid = nouvel_env()
    avant = instantane(engine, cid)
    brut = EvaluationContenu.model_construct(
        **{
            **EvaluationContenu.model_validate(contenu_dict(50, reco, confiance, [])).__dict__,
            "score_global": score,
            "points_forts": EvaluationContenu.model_validate(
                contenu_dict(50, reco, confiance, pf)
            ).points_forts,
            "recommandation": Recommandation(valeur=reco, argumentaire="x"),
        }
    )
    contenu, _ = ef.valider_evaluation(brut, CV, [], [], {})
    assert 0 <= contenu.score_global <= 100
    assert instantane(engine, cid) == avant
    assert nb_actions_messages(engine) == (0, 0)


# ----------------------------------------------------------------------- vérification statique
def _modules_ast():
    return ast.parse(SOURCE.read_text(encoding="utf-8"))


def _cibles(node):
    if isinstance(node, ast.Assign):
        return node.targets
    if isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        return [node.target]
    if isinstance(node, ast.Delete):
        return node.targets
    return []


def test_static_aucune_ecriture_des_champs_du_verdict():
    tree = _modules_ast()
    for node in ast.walk(tree):
        for t in _cibles(node):
            for sous in ast.walk(t):
                if isinstance(sous, ast.Attribute):
                    assert sous.attr not in CHAMPS_VERDICT, f"écriture de .{sous.attr} l.{node.lineno}"
        if isinstance(node, ast.Call):
            nom = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if nom in {"setattr", "_terminer", "_echec", "update", "values"}:
                for kw in node.keywords:
                    assert kw.arg not in CHAMPS_VERDICT
                for a in node.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        assert a.value not in CHAMPS_VERDICT


def test_static_pas_d_import_du_verdict_ni_des_decisions():
    interdits = ("moteur_regles", "service_messaging", "kanban", "evaluateur_criteres")
    for node in ast.walk(_modules_ast()):
        if isinstance(node, ast.ImportFrom):
            noms = [node.module or ""] + [a.name for a in node.names]
        elif isinstance(node, ast.Import):
            noms = [a.name for a in node.names]
        else:
            continue
        for n in noms:
            assert not any(n.endswith(i) or i in n.split(".") for i in interdits), n
    texte = SOURCE.read_text(encoding="utf-8")
    assert "VerdictResult" not in texte and "calcule_verdict" not in texte
    assert "ActionRecruteur" not in texte and "MessageCandidat" not in texte


def test_static_fonctions_cibles_ne_referencent_pas_le_verdict():
    tree = _modules_ast()
    cibles = {"valider_evaluation", "generer_evaluation", "executer"}
    trouvees = set()
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name in cibles:
            trouvees.add(fn.name)
            for n in ast.walk(fn):
                if isinstance(n, ast.Attribute):
                    assert n.attr not in CHAMPS_VERDICT, f"{fn.name} lit .{n.attr}"
                if isinstance(n, ast.Name):
                    assert n.id not in CHAMPS_VERDICT and n.id != "Candidat"
    assert trouvees == cibles
