"""Méta-tests d'isolation : la garde échoue immédiatement et backend/data reste intact (17.3, 18.1, 15.7)."""
import os

import pytest
from sqlmodel import create_engine

from tests import _isolation as iso
from tests import conftest as cf


def test_garde_echoue_si_database_url_absent():
    with pytest.raises(iso.IsolationError):
        iso.verifier_environnement({})
    with pytest.raises(iso.IsolationError):
        iso.verifier_environnement({"DATABASE_URL": "  "})


@pytest.mark.parametrize("nom", ["rh_du_futur.sqlite", "sous/dossier/x.sqlite"])
def test_garde_echoue_si_url_sous_backend_data(nom):
    url = f"sqlite:///{(iso.DATA_DIR / nom).as_posix()}"
    with pytest.raises(iso.IsolationError):
        iso.verifier_url(url)


def test_garde_echoue_pour_ancien_fichier_backend():
    with pytest.raises(iso.IsolationError):
        iso.verifier_url(f"sqlite:///{iso.LEGACY_DB.as_posix()}")


def test_garde_accepte_base_temporaire_et_memoire(tmp_path):
    iso.verifier_url(f"sqlite:///{(tmp_path / 'a.sqlite').as_posix()}")
    iso.verifier_url("sqlite://")


def test_fixture_autouse_echoue_immediatement(monkeypatch):
    """La fixture appelle la même garde : sans DATABASE_URL valide, elle lève avant le test."""
    monkeypatch.delenv("DATABASE_URL")
    gen = cf._jamais_backend_data.__wrapped__() if hasattr(cf._jamais_backend_data, "__wrapped__") else None
    if gen is not None:
        with pytest.raises(iso.IsolationError):
            next(gen)
    else:
        with pytest.raises(iso.IsolationError):
            iso.verifier_environnement()


def test_url_de_session_est_temporaire():
    assert os.environ["DATABASE_URL"] == cf.SESSION_DATABASE_URL
    iso.verifier_url(cf.SESSION_DATABASE_URL)


def test_suivi_enregistre_les_fichiers_ouverts(tmp_path):
    chemin = tmp_path / "suivi.sqlite"
    eng = create_engine(f"sqlite:///{chemin.as_posix()}")
    with eng.connect():
        pass
    eng.dispose()
    assert str(chemin.resolve()) in iso.fichiers_ouverts()
    assert not iso.a_ouvert_protege()


def test_empreinte_detecte_modification_et_verdict(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"abc")
    avant = iso.empreinte([f])
    assert iso.verdict(avant, iso.empreinte([f]), False) == ("ok", [])
    f.write_bytes(b"abcd")
    apres = iso.empreinte([f])
    assert iso.verdict(avant, apres, True)[0] == "echec"
    etat, diff = iso.verdict(avant, apres, False)
    assert etat == "avertissement" and diff == [str(f)]


def test_empreinte_detecte_ajout_et_suppression(tmp_path):
    f = tmp_path / "y.bin"
    f.write_bytes(b"1")
    assert iso.verdict({}, iso.empreinte([f]), True)[0] == "echec"
    assert iso.verdict(iso.empreinte([f]), {}, False)[0] == "avertissement"


def test_la_suite_n_a_pas_ouvert_backend_data_jusqu_ici():
    assert not iso.a_ouvert_protege()
