"""Persistance de la base : chemin stable, migration additive, adoption de l'ancien fichier."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlmodel import Session, select

from app import db
from app.models.tables import Candidat, Offre

# Colonnes récentes retirées pour simuler une base créée par une ancienne version
RECENTES = {
    "offre": ["reference", "criteres_valides", "criteres_valides_le"],
    "candidat": ["empreinte_fichier", "depose_le", "etat_entretien", "reponses_structurees"],
}


def test_default_url_is_absolute_and_independent_of_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert db.DEFAULT_DB_PATH.is_absolute()
    assert db.DEFAULT_DB_PATH == db.BACKEND_DIR / "data" / "rh_du_futur.sqlite"
    assert db.DEFAULT_DATABASE_URL == f"sqlite:///{db.DEFAULT_DB_PATH.as_posix()}"
    monkeypatch.chdir(db.BACKEND_DIR)
    assert db.DEFAULT_DATABASE_URL == f"sqlite:///{db.DEFAULT_DB_PATH.as_posix()}"


def test_data_survives_engine_recreation(tmp_path):
    url = f"sqlite:///{(tmp_path / 'p.sqlite').as_posix()}"
    e1 = db.make_engine(url)
    db.create_db_and_tables(e1)
    with Session(e1) as s:
        s.add(Offre(texte_annonce="garder", titre="T"))
        s.commit()
    e1.dispose()
    e2 = db.make_engine(url)
    db.create_db_and_tables(e2)  # redémarrage : ne doit rien perdre
    with Session(e2) as s:
        assert [o.texte_annonce for o in s.exec(select(Offre))] == ["garder"]


def _creer_ancienne_base(path: Path) -> None:
    """Crée le schéma actuel sans les colonnes récentes, avec des lignes."""
    e = db.make_engine(f"sqlite:///{path.as_posix()}")
    db.create_db_and_tables(e)
    e.dispose()
    con = sqlite3.connect(path)
    for table, cols in RECENTES.items():
        for c in cols:
            con.execute(f'DROP INDEX IF EXISTS "ix_{table}_{c}"')
            con.execute(f'ALTER TABLE "{table}" DROP COLUMN "{c}"')
    con.execute("INSERT INTO offre (id, texte_annonce, titre, cree_le) VALUES ('11111111111111111111111111111111','a','t','2024-01-01 00:00:00')")
    con.execute(
        "INSERT INTO candidat (id, offre_id, texte_original, texte_anonymise, statut_traitement,"
        " etat_traitement, statuts_criteres, alertes) VALUES ('22222222222222222222222222222222','11111111111111111111111111111111','x','y','ok','termine','[]','[]')"
    )
    con.commit()
    con.close()


def test_additive_migration_preserves_rows_and_is_idempotent(tmp_path):
    path = tmp_path / "old.sqlite"
    _creer_ancienne_base(path)
    e = db.make_engine(f"sqlite:///{path.as_posix()}")
    for _ in range(2):  # idempotent
        db.create_db_and_tables(e)
    insp = inspect(e)
    for table, cols in RECENTES.items():
        noms = {c["name"] for c in insp.get_columns(table)}
        assert set(cols) <= noms
    with Session(e) as s:
        offre = s.exec(select(Offre)).one()
        cand = s.exec(select(Candidat)).one()
    assert offre.texte_annonce == "a" and offre.criteres_valides is False
    assert cand.texte_original == "x" and cand.reponses_structurees == []
    assert cand.depose_le is not None


def test_legacy_file_is_adopted(monkeypatch, tmp_path):
    legacy = tmp_path / "rh_du_futur.sqlite"
    legacy.write_bytes(b"donnees")
    new = tmp_path / "data" / "rh_du_futur.sqlite"
    monkeypatch.setattr(db, "LEGACY_DB_PATH", legacy)
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", new)
    monkeypatch.setattr(db, "DATA_DIR", new.parent)
    monkeypatch.setattr(db, "DEFAULT_DATABASE_URL", f"sqlite:///{new.as_posix()}")
    assert db.resolve_default_database_url() == f"sqlite:///{new.as_posix()}"
    assert new.read_bytes() == b"donnees" and not legacy.exists()
    # Le nouveau fichier existe déjà : l'ancien n'écrase rien
    legacy.write_bytes(b"autre")
    db.resolve_default_database_url()
    assert new.read_bytes() == b"donnees" and legacy.read_bytes() == b"autre"


def test_health_reports_persistence(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'h.sqlite').as_posix()}")
    from app.main import create_app

    db.set_engine(None)
    try:
        with TestClient(create_app()) as tc:
            body = tc.get("/api/health").json()
    finally:
        db.set_engine(None)
    assert body["database"] == {"backend": "sqlite", "persistent": True, "path_basename": "h.sqlite"}
    assert str(tmp_path) not in str(body)


def test_health_memory_database_is_not_persistent():
    e = db.make_engine("sqlite://")
    assert db.describe_database(e) == {"backend": "sqlite", "persistent": False}


def test_suite_does_not_use_real_data_dir(monkeypatch):
    monkeypatch.setattr(db, "_engine", None)
    url = str(db.get_engine().url)
    db.set_engine(None)
    assert str(db.DATA_DIR.as_posix()) not in url
