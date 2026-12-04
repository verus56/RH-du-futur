"""Property 11 : borne et terminaison de la Machine_États.

Feature: rh-du-futur-recrutement, Property 11: Borne et terminaison de la Machine_États
**Validates: Requirements 11.4, 11.5, 11.11**
"""

from __future__ import annotations

from hypothesis import given, settings, strategies as st

from app.services.machine_etats import (
    MAX_ECHANGES,
    MAX_QUESTIONS_PERSONNALISEES,
    QUESTIONS_FIXES,
    ReponseCandidat,
    enregistre_reponse,
    etat_initial,
    question_suivante,
)

evenements = st.builds(
    ReponseCandidat,
    message=st.one_of(st.just(""), st.just("   "), st.text(max_size=30)),
    input_mode=st.sampled_from(["text", "voice"]),
    ambigue=st.booleans(),
    insulte=st.booleans(),
    question_salaire=st.booleans(),
    demande_humain=st.booleans(),
)

# Événements « normaux » : non vides, ni ambigus ni insultants.
evenements_normaux = st.builds(
    ReponseCandidat,
    message=st.text(min_size=1, max_size=20).filter(lambda s: s.strip()),
    input_mode=st.sampled_from(["text", "voice"]),
    question_salaire=st.booleans(),
    demande_humain=st.booleans(),
)

questions_perso = st.lists(st.text(max_size=20), max_size=6)


def _initial(textes, sensibles_mask):
    sens = {t for t, m in zip(textes, sensibles_mask) if m}
    return etat_initial(textes, est_sensible=lambda t: t in sens)


def _est_vide(e: ReponseCandidat) -> bool:
    return not e.message or not e.message.strip()


@settings(max_examples=200, deadline=None)
@given(
    textes=questions_perso,
    mask=st.lists(st.booleans(), min_size=6, max_size=6),
    events=st.lists(evenements, max_size=40),
)
def test_borne_terminaison_et_questions_personnalisees(textes, mask, events):
    # Feature: rh-du-futur-recrutement, Property 11: Borne et terminaison de la Machine_États
    etat = _initial(textes, mask)
    gardees = len(etat.questions_personnalisees_restantes)
    assert etat.nb_personnalisees_ecartees + gardees == len(
        [t for t in textes if t.strip()][:MAX_QUESTIONS_PERSONNALISEES]
    )
    posees: set[str] = set()
    non_vides = 0
    for ev in events:
        q = question_suivante(etat)
        if etat.clos:
            assert q is None  # aucune question après clôture
        else:
            # jamais bloqué : sans clôture, il y a toujours une question suivante
            assert q is not None
            if q.type == "personnalisee":
                posees.add(q.id)
        avant = etat
        etat = enregistre_reponse(etat, ev)
        if avant.clos:
            assert etat == avant
        elif not _est_vide(ev):
            non_vides += 1
        assert etat.nb_echanges <= MAX_ECHANGES
        assert len(etat.reponses) <= MAX_ECHANGES
        assert len(posees) <= gardees
        if non_vides >= MAX_ECHANGES:
            assert etat.clos
        if not etat.questions_fixes_restantes and not etat.questions_personnalisees_restantes:
            assert etat.clos  # 11.4
    if etat.clos:
        assert question_suivante(etat) is None
    else:
        assert question_suivante(etat) is not None
    perso_repondues = [r for r in etat.reponses if r.question_type == "personnalisee"]
    assert len(perso_repondues) <= gardees


@settings(max_examples=100, deadline=None)
@given(
    textes=questions_perso,
    mask=st.lists(st.booleans(), min_size=6, max_size=6),
    events=st.lists(evenements_normaux, min_size=12, max_size=12),
)
def test_cloture_quand_toutes_questions_repondues(textes, mask, events):
    # Feature: rh-du-futur-recrutement, Property 11: Borne et terminaison de la Machine_États
    etat = _initial(textes, mask)
    gardees = len(etat.questions_personnalisees_restantes)
    total = len(QUESTIONS_FIXES) + gardees
    for i, ev in enumerate(events, start=1):
        assert not etat.clos or i > total
        etat = enregistre_reponse(etat, ev)
        if i == total:
            assert etat.clos and etat.motif_cloture == "termine"
            assert len(etat.reponses) == total
    assert etat.clos
    assert etat.nb_echanges == total
    assert question_suivante(etat) is None
