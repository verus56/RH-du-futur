"""Tâche 19.1 : table Evaluation, champs Kanban/décision et migration additive.

Toutes les bases sont temporaires. La vraie base ``backend/data`` n'est qu'*copiée*
(lecture seule) vers un répertoire temporaire, jamais modifiée.
"""
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, create_engine, select

from app.db import DEFAULT_DB_PATH, LEGACY_DB_PATH, create_db_and_tables
from app.models import (
    ActionRecruteur,
    Candidat,
    Evaluation,
    EvaluationContenu,
    Offre,
)
from app.models.schemas import Recommandation


def _contenu(score: int = 70) -> dict:
    return {
        "score_global": score,
        "niveau_confiance": "moyen",
        "points_forts": [{"texte": "Logistique", "source": "cv", "citation": "5 ans"}],
        "competences_manquantes": [],
        "analyse_reponses": [],
        "recommandation": {"valeur": "approfondir", "argumentaire": "x", "references": []},
        "limites": ["limite"],
    }


@pytest.fixture
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{(tmp_path / 't.sqlite').as_posix()}")
    create_db_and_tables(eng)
    return eng


def test_evaluation_contenu_bornes_et_aller_retour():
    c = EvaluationContenu.model_validate(_contenu(100))
    assert EvaluationContenu.model_validate_json(c.model_dump_json()) == c
    for bad in (-1, 101):
        with pytest.raises(ValidationError):
            EvaluationContenu.model_validate(_contenu(bad))
    schema = EvaluationContenu.model_json_schema()
    assert schema["additionalProperties"] is False and "$defs" not in schema
    assert set(schema["required"]) == set(schema["properties"])


def test_evaluation_unique_par_candidat_et_aller_retour(engine):
    with Session(engine) as s:
        o = Offre(texte_annonce="a")
        s.add(o)
        s.commit()
        c = Candidat(offre_id=o.id)
        s.add(c)
        s.commit()
        s.add(
            Evaluation(
                candidat_id=c.id,
                statut="termine",
                contenu=EvaluationContenu.model_validate(_contenu()),
                modele="m",
            )
        )
        s.commit()
        ev = s.exec(select(Evaluation)).one()
        assert ev.contenu.score_global == 70 and ev.statut == "termine"
        s.add(Evaluation(candidat_id=c.id))
        with pytest.raises(IntegrityError):
            s.commit()
        s.rollback()
        # nouveaux champs Candidat et types d'action
        c.selection_entretien_le = datetime(2026, 1, 1, tzinfo=timezone.utc)
        c.decision_finale = "accepter"
        c.decision_finale_message_id = uuid4()
        for t in ("selection_entretien", "retrait_selection", "decision_finale", "annulation_decision"):
            s.add(ActionRecruteur(candidat_id=c.id, type=t))
        s.add(c)
        s.commit()
        assert len(s.exec(select(ActionRecruteur)).all()) == 4


def _creer_ancienne_base(chemin: Path) -> dict:
    """Schéma d'avant la tâche 19.1 : sans table evaluation ni colonnes Kanban."""
    ids = {k: uuid4().hex for k in ("offre", "inv", "clos", "tok", "vide")}
    c = sqlite3.connect(chemin)
    c.executescript(
        """
        CREATE TABLE offre (id CHAR(32) PRIMARY KEY, texte_annonce TEXT NOT NULL, titre VARCHAR,
          reference VARCHAR, cree_le DATETIME NOT NULL, criteres_valides BOOLEAN NOT NULL,
          criteres_valides_le DATETIME);
        CREATE TABLE candidat (id CHAR(32) PRIMARY KEY, offre_id CHAR(32) NOT NULL,
          texte_original TEXT NOT NULL, texte_anonymise TEXT NOT NULL,
          statut_traitement VARCHAR NOT NULL, etat_traitement VARCHAR NOT NULL,
          nom_fichier VARCHAR, empreinte_fichier VARCHAR, depose_le DATETIME NOT NULL,
          traite_le DATETIME, profil_structure JSON, statuts_criteres JSON NOT NULL,
          verdict JSON, alertes JSON NOT NULL, token_entretien VARCHAR, token_expire_le DATETIME,
          voice_consent BOOLEAN, langue_entretien VARCHAR, etat_entretien JSON,
          reponses_structurees JSON NOT NULL);
        CREATE TABLE actionrecruteur (id CHAR(32) PRIMARY KEY, candidat_id CHAR(32) NOT NULL,
          type VARCHAR NOT NULL, date DATETIME NOT NULL);
        CREATE TABLE echangeentretien (id CHAR(32) PRIMARY KEY, candidat_id CHAR(32) NOT NULL,
          question_id VARCHAR NOT NULL, transcript TEXT NOT NULL, input_mode VARCHAR NOT NULL,
          langue_detectee VARCHAR, horodatage DATETIME NOT NULL);
        """
    )
    c.execute(
        "INSERT INTO offre VALUES (?,?,?,?,?,?,?)",
        (ids["offre"], "annonce", "T", None, "2026-01-01 00:00:00.000000", 1, None),
    )

    def cand(cid, token=None, etat=None):
        c.execute(
            "INSERT INTO candidat (id, offre_id, texte_original, texte_anonymise, statut_traitement,"
            " etat_traitement, depose_le, traite_le, statuts_criteres, alertes, token_entretien,"
            " etat_entretien, reponses_structurees) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, ids["offre"], "o", "a", "ok", "termine", "2026-02-01 10:00:00.000000",
             "2026-02-01 10:05:00.000000", "[]", "[]", token,
             json.dumps(etat) if etat is not None else None, "[]"),
        )

    cand(ids["inv"], token="tok1")
    c.execute("INSERT INTO actionrecruteur VALUES (?,?,?,?)",
              (uuid4().hex, ids["inv"], "inviter", "2026-02-02 09:00:00.000000"))
    cand(ids["clos"], token="tok2", etat={"clos": True, "nb_echanges": 2})
    c.execute("INSERT INTO echangeentretien VALUES (?,?,?,?,?,?,?)",
              (uuid4().hex, ids["clos"], "q1", "t", "text", None, "2026-02-03 11:00:00.000000"))
    c.execute("INSERT INTO echangeentretien VALUES (?,?,?,?,?,?,?)",
              (uuid4().hex, ids["clos"], "q2", "t", "text", None, "2026-02-03 11:30:00.000000"))
    cand(ids["tok"], token="tok3", etat={"clos": False})
    cand(ids["vide"])
    c.commit()
    c.close()
    return ids


def _verifier_migration(chemin: Path, ids: dict | None = None) -> None:
    eng = create_engine(f"sqlite:///{chemin.as_posix()}")
    avant = sqlite3.connect(chemin).execute("select count(*) from candidat").fetchone()[0]
    create_db_and_tables(eng)
    create_db_and_tables(eng)  # idempotent
    insp = inspect(eng)
    assert insp.has_table("evaluation")
    cols = {c["name"] for c in insp.get_columns("candidat")}
    assert {"selection_entretien_le", "entretien_termine_le", "decision_finale",
            "decision_finale_le", "decision_finale_message_id"} <= cols
    with Session(eng) as s:
        cands = s.exec(select(Candidat)).all()
        assert len(cands) == avant
        for c in cands:
            assert c.decision_finale is None
            if c.etat_entretien and c.etat_entretien.get("clos") is True:
                assert c.entretien_termine_le is not None
            else:
                assert c.entretien_termine_le is None
            if c.token_entretien:
                assert c.selection_entretien_le is not None
        if ids:
            par_id = {c.id.hex: c for c in cands}
            assert par_id[ids["inv"]].selection_entretien_le == datetime(2026, 2, 2, 9, 0, tzinfo=timezone.utc)
            assert par_id[ids["clos"]].entretien_termine_le == datetime(2026, 2, 3, 11, 30, tzinfo=timezone.utc)
            assert par_id[ids["tok"]].entretien_termine_le is None
            assert par_id[ids["vide"]].selection_entretien_le is None


def test_migration_ancienne_base_simulee(tmp_path):
    chemin = tmp_path / "old.sqlite"
    ids = _creer_ancienne_base(chemin)
    _verifier_migration(chemin, ids)


def test_migration_ne_reecrit_pas_une_valeur_posee_ensuite(tmp_path):
    chemin = tmp_path / "old.sqlite"
    ids = _creer_ancienne_base(chemin)
    eng = create_engine(f"sqlite:///{chemin.as_posix()}")
    create_db_and_tables(eng)
    with Session(eng) as s:
        for c in s.exec(select(Candidat)).all():
            c.selection_entretien_le = None  # ex. retrait de sélection par le Recruteur
            s.add(ActionRecruteur(candidat_id=c.id, type="retrait_selection"))
            s.add(c)
        s.commit()
    create_db_and_tables(eng)
    with Session(eng) as s:
        assert all(c.selection_entretien_le is None for c in s.exec(select(Candidat)).all())


@pytest.mark.parametrize("source", [DEFAULT_DB_PATH, LEGACY_DB_PATH])
def test_migration_copie_de_la_vraie_base(source, tmp_path):
    if not source.is_file():
        pytest.skip("base utilisateur absente")
    copie = tmp_path / "copie.sqlite"
    shutil.copy2(source, copie)
    _verifier_migration(copie)


def test_statuts_evaluation_ascii_et_lecture_tolerante_des_anciens(engine):
    from sqlalchemy import text

    from app.db import normaliser_statut_evaluation, normaliser_statuts_evaluation

    assert normaliser_statut_evaluation("terminé") == "termine"
    assert normaliser_statut_evaluation("échec") == "echec"
    assert normaliser_statut_evaluation("en_cours") == "en_cours"
    with Session(engine) as s:
        o = Offre(texte_annonce="a")
        s.add(o)
        s.commit()
        c = Candidat(offre_id=o.id)
        s.add(c)
        s.commit()
        s.add(Evaluation(candidat_id=c.id))
        s.commit()
    with engine.begin() as conn:
        conn.execute(text("UPDATE evaluation SET statut = 'échec'"))
    assert normaliser_statuts_evaluation(engine) == 1
    assert normaliser_statuts_evaluation(engine) == 0  # idempotent
    with Session(engine) as s:
        assert s.exec(select(Evaluation)).one().statut == "echec"
