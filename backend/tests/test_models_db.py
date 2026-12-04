from sqlalchemy import inspect
from sqlmodel import Session, select

from app.db import create_db_and_tables, make_engine
from app.models import (
    Alerte,
    Candidat,
    Critere,
    EchangeEntretien,
    ExperienceProfil,
    NiveauCritere,
    Offre,
    ProfilStructure,
    StatutCritere,
    StatutCritereResultat,
    VerdictResult,
)


def test_tables_created_without_audio_columns(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 't.sqlite'}")
    create_db_and_tables(engine)
    insp = inspect(engine)
    assert {
        "offre", "critere", "candidat", "echangeentretien",
        "actionrecruteur", "messagecandidat",
    } <= set(insp.get_table_names())
    for table in insp.get_table_names():
        for col in insp.get_columns(table):
            assert "audio" not in col["name"].lower()


def test_round_trip_candidat_json_fields(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 't.sqlite'}")
    create_db_and_tables(engine)
    offre = Offre(texte_annonce="annonce")
    crit = Critere(offre_id=offre.id, libelle="Management", niveau=NiveauCritere.ELIMINATOIRE)
    profil = ProfilStructure(
        experiences=[
            ExperienceProfil(
                poste="Resp", duree_mois=36, taille_equipe=None,
                est_encadrement_hierarchique=True, citation="x",
            )
        ]
    )
    cand = Candidat(
        offre_id=offre.id,
        texte_original="o",
        texte_anonymise="a",
        profil_structure=profil,
        statuts_criteres=[
            StatutCritereResultat(critere_id=crit.id, statut=StatutCritere.INCONNU, source="calcule")
        ],
        verdict=VerdictResult(verdict="a_examiner", motif_principal="m", regles_appliquees=["r"]),
        alertes=[Alerte(type="injection", message="m")],
        voice_consent=True,
        langue_entretien="fr",
    )
    with Session(engine) as s:
        s.add(offre)
        s.commit()
        s.add(crit)
        s.add(cand)
        s.commit()
        s.add(EchangeEntretien(candidat_id=cand.id, question_id="q1", transcript="t", input_mode="voice"))
        s.commit()
    with Session(engine) as s:
        got = s.exec(select(Candidat)).one()
        assert got.profil_structure == profil
        assert got.statuts_criteres[0].statut == StatutCritere.INCONNU
        assert got.verdict.verdict == "a_examiner"
        assert got.alertes[0].type == "injection"
        assert got.voice_consent is True and got.langue_entretien == "fr"
        assert s.exec(select(EchangeEntretien)).one().input_mode == "voice"
        assert s.exec(select(Critere)).one().niveau == NiveauCritere.ELIMINATOIRE


def test_lifespan_creates_tables(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'app.sqlite'}")
    from app import db
    from app.main import create_app

    db.set_engine(None)
    with TestClient(create_app()):
        assert "candidat" in inspect(db.get_engine()).get_table_names()
    db.set_engine(None)
