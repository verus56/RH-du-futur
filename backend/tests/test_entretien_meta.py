"""GET /api/entretien/{token} : champs additifs titre_poste et nb_questions_total."""
from sqlmodel import Session

from app.models.tables import Offre
from tests.test_entretien import FakeLLM, candidat, setup


def _set_titre(engine, cid, titre):
    with Session(engine) as s:
        c = s.get(type(candidat(engine, cid)), cid)
        o = s.get(Offre, c.offre_id)
        o.titre = titre
        s.add(o)
        s.commit()


def test_titre_poste_et_total_avec_personnalisees():
    http, engine, cid, token, _ = setup(FakeLLM(perso=["Pouvez-vous décrire votre expérience du WMS ?", "Quels outils de gestion d'entrepôt utilisez-vous ?"]))
    _set_titre(engine, cid, "Responsable d'entrepôt")
    r = http.get(f"/api/entretien/{token}")
    assert r.status_code == 200
    j = r.json()
    assert j["titre_poste"] == "Responsable d'entrepôt"
    assert j["nb_questions_total"] == 6 + 2
    # rétrocompatibilité : champs existants inchangés, aucune autre donnée d'offre
    assert {"langue", "clos", "question", "nb_echanges", "historique"} <= set(j)
    assert "texte_annonce" not in j and "criteres" not in j


def test_titre_absent_et_total_minimal_sans_personnalisees():
    http, _engine, _cid, token, _ = setup(FakeLLM(fail=True))
    j = http.get(f"/api/entretien/{token}").json()
    assert j["titre_poste"] is None
    assert j["nb_questions_total"] == 6


def test_total_stable_apres_reponse():
    http, _engine, _cid, token, _ = setup(FakeLLM(perso=["Pouvez-vous décrire votre expérience du WMS ?", "Quels outils de gestion d'entrepôt utilisez-vous ?", "Avez-vous déjà encadré des équipes de nuit ?"]))
    avant = http.get(f"/api/entretien/{token}").json()["nb_questions_total"]
    r = http.post(f"/api/entretien/{token}/messages", json={"message": "ok", "input_mode": "text"})
    assert r.status_code == 200
    assert http.get(f"/api/entretien/{token}").json()["nb_questions_total"] == avant == 9


def test_jeton_inconnu_toujours_404():
    http, *_ = setup()
    assert http.get("/api/entretien/inconnu").status_code == 404



def test_meta_presente_dans_reponses_post():
    http, engine, cid, token, _ = setup(FakeLLM(perso=["Pouvez-vous décrire votre expérience du WMS ?"]))
    _set_titre(engine, cid, "Cariste")
    http.get(f"/api/entretien/{token}")
    j = http.post(f"/api/entretien/{token}/messages", json={"message": "ok", "input_mode": "text"}).json()
    assert j["titre_poste"] == "Cariste" and j["nb_questions_total"] == 7
    j = http.post(f"/api/entretien/{token}/langue", json={"langue": "en"}).json()
    assert j["titre_poste"] == "Cariste" and j["nb_questions_total"] is not None
