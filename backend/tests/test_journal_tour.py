"""Journal par tour d'entretien (JournalTour) : une ligne par message analysé, avec les drapeaux du LLM."""

from sqlmodel import Session, select

from app.models.tables import JournalTour
from tests.test_entretien import FakeLLM, inviter, make_env, msg


def test_journal_une_ligne_par_message_avec_drapeaux_et_reformulation():
    llm = FakeLLM(analyses=[
        {"valeur_texte": "Dans un mois."},  # disponibilité : réponse claire
        {"est_ambigu": True},               # mobilité : réponse ambiguë -> reformulation
        {"valeur_texte": "Oui, mobile."},   # mobilité reposée : réponse claire
    ])
    http, engine, cid = make_env(llm)
    token = inviter(http, cid)
    assert http.get(f"/api/entretien/{token}").status_code == 200

    msg(http, token, "Dans un mois.")
    reformulation = msg(http, token, "Peut-être.")
    msg(http, token, "Oui, mobile.")

    with Session(engine) as s:
        lignes = s.exec(
            select(JournalTour).where(JournalTour.candidat_id == cid).order_by(JournalTour.horodatage)
        ).all()

    assert [l.question_id for l in lignes] == ["disponibilite", "mobilite", "mobilite"]
    assert [l.reformulation for l in lignes] == [False, True, False]
    assert lignes[0].reponse == "Dans un mois." and lignes[0].analyse_disponible is True
    assert lignes[1].est_ambigu is True and lignes[1].non_reponse is True
    assert lignes[1].message_renvoye == reformulation["reponse_agent"]
    assert lignes[2].non_reponse is False
