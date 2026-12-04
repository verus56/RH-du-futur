"""Fixtures pytest partagées : audio synthétique et clients LLM rejoués (18.18, 18.19)."""
import os
import tempfile
from pathlib import Path

import pytest

# Les tests ne doivent jamais toucher backend/data (vraies données) : base temporaire par défaut.
os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.mkdtemp(prefix='rh_tests_')).as_posix()}/tests.sqlite"
SESSION_DATABASE_URL = os.environ["DATABASE_URL"]

from sqlmodel import SQLModel, create_engine

from tests import _isolation, audio_fixtures as af

_isolation.installer_suivi()
_isolation.verifier_url(SESSION_DATABASE_URL)  # 17.3 : URL temporaire imposée pour toute la session
_EMPREINTE_AVANT: dict = {}


def pytest_sessionstart(session):
    _EMPREINTE_AVANT.clear()
    _EMPREINTE_AVANT.update(_isolation.empreinte())


def pytest_sessionfinish(session, exitstatus):
    """Compare l'empreinte de backend/data : échec si un test l'a ouvert, avertissement sinon."""
    etat, diff = _isolation.verdict(_EMPREINTE_AVANT, _isolation.empreinte(), _isolation.a_ouvert_protege())
    if etat == "ok":
        return
    tr = session.config.pluginmanager.get_plugin("terminalreporter")
    noms = ", ".join(Path(d).name for d in diff)
    if etat == "echec":
        msg = f"ISOLATION VIOLEE : backend/data modifie PAR UN TEST ({noms})"
        session.exitstatus = 1
    else:
        msg = (
            f"AVERTISSEMENT : backend/data a change ({noms}) mais aucun moteur de cette session "
            "n'y a pointe (serveur de dev concurrent probable) : verification ignoree"
        )
    if tr:
        tr.write_line(msg, red=(etat == "echec"), yellow=(etat != "echec"))
    else:
        print(msg)


@pytest.fixture(autouse=True)
def _jamais_backend_data():
    """Garantit qu'aucun test n'utilise la base réelle de backend/data (base temporaire imposée)."""
    _isolation.verifier_environnement()
    yield


@pytest.fixture
def temp_db(tmp_path):
    """Moteur SQLite vierge dans un répertoire temporaire (tables créées, jamais backend/data)."""
    from app.db import DATA_DIR

    chemin = tmp_path / "test.sqlite"
    assert DATA_DIR.resolve() not in chemin.resolve().parents
    engine = create_engine(f"sqlite:///{chemin.as_posix()}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture(params=sorted(af.VALID_AUDIO))
def valid_audio_file(request):
    """(format, octets, type MIME) pour chaque format audio valide."""
    data, mime = af.valid_audio(request.param)
    return request.param, data, mime


@pytest.fixture
def silence_audio():
    return af.silence_audio()


@pytest.fixture(params=sorted(af.INVALID_AUDIO))
def invalid_audio_file(request):
    data, mime = af.invalid_audio(request.param)
    return request.param, data, mime


@pytest.fixture
def oversize_audio():
    return af.make_oversize_blob()


@pytest.fixture
def replay_stt():
    return af.replay_stt


@pytest.fixture
def replay_tts():
    return af.replay_tts
