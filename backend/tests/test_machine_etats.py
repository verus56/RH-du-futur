"""Tests de la MachineEtatsEntretien (exigences 11.3-11.5, 11.8-11.11, 11.18, 14.1, 14.3)."""

from dataclasses import replace

from hypothesis import given, strategies as st

from app.services.machine_etats import (
    MAX_ECHANGES,
    NON_PRECISEE,
    ReponseCandidat,
    enregistre_reponse,
    etat_initial,
    question_suivante,
)


def ok(msg="oui", **kw):
    return ReponseCandidat(message=msg, **kw)


def test_ordre_fixes_puis_personnalisees_et_cloture():
    e = etat_initial(["Parlez de votre expérience WMS ?", "Pourquoi ce départ ?"])
    ids = []
    while (q := question_suivante(e)) is not None:
        ids.append(q.id)
        e = enregistre_reponse(e, ok())
    assert ids[:6] == [
        "disponibilite", "mobilite", "pretentions_salariales",
        "permis_conduire", "horaires_decales", "niveau_anglais",
    ]
    assert ids[6:] == ["perso_1", "perso_2"]
    assert e.clos and e.motif_cloture == "termine"
    assert len(e.reponses) == 8


def test_questions_sensibles_abandonnees_sans_remplacement():
    e = etat_initial(["ok 1", "quel âge avez-vous ?", "ok 3", "ok 4"], est_sensible=lambda t: "âge" in t)
    assert [q.texte for q in e.questions_personnalisees_restantes] == ["ok 1", "ok 3", "ok 4"]
    assert e.nb_personnalisees_ecartees == 1


def test_toutes_sensibles_la_machine_continue_sur_les_fixes():
    e = etat_initial(["a", "b"], est_sensible=lambda t: True)
    assert question_suivante(e).id == "disponibilite"


def test_message_vide_ne_avance_pas():
    e = etat_initial()
    for vide in ["", "   ", "\n\t", "\u00a0"]:
        assert enregistre_reponse(e, ReponseCandidat(message=vide)) == e


def test_reformulation_unique_puis_non_precisee():
    e = etat_initial()
    e1 = enregistre_reponse(e, ok("bof", ambigue=True))
    assert question_suivante(e1).id == "disponibilite" and e1.reformulation_faite
    e2 = enregistre_reponse(e1, ok("hmm", ambigue=True))
    assert question_suivante(e2).id == "mobilite"
    assert e2.reponses[0].texte == NON_PRECISEE and not e2.reponses[0].precisee
    assert not e2.reformulation_faite


def test_insultes_cloture_a_3_avec_alerte():
    e = etat_initial()
    e = enregistre_reponse(e, ok("x", insulte=True))
    e = enregistre_reponse(e, ok("x", insulte=True))
    assert not e.clos and question_suivante(e).id == "disponibilite"
    e = enregistre_reponse(e, ok("x", insulte=True))
    assert e.clos and e.alerte_insultes and e.motif_cloture == "insultes"
    assert question_suivante(e) is None


def test_plafond_12_echanges_vocaux_et_textuels():
    e = etat_initial(["a", "b", "c"])
    for i in range(20):
        e = enregistre_reponse(e, ok("flou", ambigue=True, input_mode="voice" if i % 2 else "text"))
    assert e.nb_echanges == MAX_ECHANGES
    assert e.clos and e.motif_cloture == "plafond_echanges"


def test_faits_salaire_et_humain_et_etat_immuable():
    e = etat_initial()
    e1 = enregistre_reponse(e, ok("combien ?", question_salaire=True, demande_humain=True, ambigue=True))
    assert e1.question_salaire_posee and e1.demande_humain
    assert not e.demande_humain and e.nb_echanges == 0


def test_input_mode_stocke():
    e = enregistre_reponse(etat_initial(), ok("demain", input_mode="voice", valeur_typee="J+1"))
    assert e.reponses[0].input_mode == "voice" and e.reponses[0].valeur_typee == "J+1"


evenements = st.builds(
    ReponseCandidat,
    message=st.sampled_from(["", "  ", "oui", "non", "texte"]),
    input_mode=st.just("text"),
    ambigue=st.booleans(),
    insulte=st.booleans(),
    question_salaire=st.booleans(),
    demande_humain=st.booleans(),
)


def _rejoue(evts, mode):
    e = etat_initial(["a", "b", "c"])
    trace = []
    for ev in evts:
        e = enregistre_reponse(e, replace(ev, input_mode=mode))
        trace.append(replace(e, reponses=tuple(replace(r, input_mode="text") for r in e.reponses)))
    return e, trace


@given(st.lists(evenements, max_size=60))
def test_proprietes_terminaison_et_equivalence_canal(evts):
    """Validates: Requirements 11.5, 11.18 (Properties 11 et 14)."""
    e_t, tr_t = _rejoue(evts, "text")
    e_v, tr_v = _rejoue(evts, "voice")
    assert tr_t == tr_v  # mêmes transitions, hors métadonnée input_mode
    assert e_t.nb_echanges <= MAX_ECHANGES
    assert len(e_t.reponses) <= MAX_ECHANGES
    if e_t.nb_echanges >= MAX_ECHANGES or e_t.nb_insultes >= 3:
        assert e_t.clos
    if e_t.clos:
        assert question_suivante(e_t) is None
    # Borne de terminaison : 12 messages non vides suffisent à clore, donc tout
    # enchaînement de messages non vides de longueur >= 12 laisse l'état clos.
    non_vides = [ev for ev in evts if ev.message.strip()]
    if len(non_vides) >= MAX_ECHANGES:
        assert e_t.clos
