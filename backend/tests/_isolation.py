"""Garde d'isolation des tests : jamais de base ni de fichier de backend/data (17.3, 18.1, 15.7).

Ce module ne dépend pas de ``app.db`` pour décider : il lit ``DATABASE_URL`` directement afin de ne
jamais déclencher ``resolve_default_database_url`` (qui crée backend/data ou déplace un ancien fichier).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data"
LEGACY_DB = BACKEND_DIR / "rh_du_futur.sqlite"


class IsolationError(AssertionError):
    """Un test utiliserait les vraies données."""


def est_protege(chemin: str | os.PathLike) -> bool:
    p = Path(chemin).resolve()
    return p == LEGACY_DB.resolve() or p == DATA_DIR.resolve() or DATA_DIR.resolve() in p.parents


def verifier_url(url: str | None) -> str:
    """Lève IsolationError si l'URL est absente ou pointe vers backend/data (ou l'ancien fichier)."""
    if not url or not url.strip():
        raise IsolationError("DATABASE_URL est absent : un test utiliserait la base par défaut (backend/data)")
    parsed = make_url(url.strip())
    if not parsed.get_backend_name() == "sqlite":
        return url
    chemin = parsed.database
    if not chemin or chemin == ":memory:":
        return url
    if est_protege(chemin):
        raise IsolationError("Un test pointe vers backend/data")
    return url


def verifier_environnement(env: dict | None = None) -> str:
    return verifier_url((os.environ if env is None else env).get("DATABASE_URL"))


# --- Suivi des fichiers SQLite réellement ouverts par ce processus -----------------------------

_ouverts: set[str] = set()
_installe = False


def _on_do_connect(dialect, conn_rec, cargs, cparams):  # pragma: no cover - appelé par SQLAlchemy
    chemin = cparams.get("database") or (cargs[0] if cargs else None)
    if isinstance(chemin, str) and chemin and chemin != ":memory:" and not chemin.startswith("file:"):
        _ouverts.add(str(Path(chemin).resolve()))


def installer_suivi() -> None:
    global _installe
    if not _installe:
        event.listen(Engine, "do_connect", _on_do_connect)
        _installe = True


def fichiers_ouverts() -> set[str]:
    return set(_ouverts)


def a_ouvert_protege() -> bool:
    return any(est_protege(c) for c in _ouverts)


# --- Empreinte -----------------------------------------------------------------------------------

def cibles() -> list[Path]:
    fichiers: list[Path] = []
    if DATA_DIR.is_dir():
        fichiers.extend(p for p in DATA_DIR.rglob("*") if p.is_file())
    for p in (LEGACY_DB,):
        if p.is_file():
            fichiers.append(p)
    return sorted(fichiers)


def empreinte(fichiers: list[Path] | None = None) -> dict[str, tuple[int, int, str]]:
    """{chemin: (taille, mtime_ns, sha256)} pour chaque fichier existant."""
    res: dict[str, tuple[int, int, str]] = {}
    for p in cibles() if fichiers is None else fichiers:
        try:
            st = p.stat()
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for bloc in iter(lambda: f.read(1 << 20), b""):
                    h.update(bloc)
            res[str(p)] = (st.st_size, st.st_mtime_ns, h.hexdigest())
        except OSError:
            continue
    return res


def differences(avant: dict, apres: dict) -> list[str]:
    return sorted(
        set(avant) ^ set(apres) | {k for k in set(avant) & set(apres) if avant[k] != apres[k]}
    )


def verdict(avant: dict, apres: dict, ouvert_protege: bool) -> tuple[str, list[str]]:
    """('ok'|'echec'|'avertissement', fichiers modifiés)."""
    diff = differences(avant, apres)
    if not diff:
        return "ok", []
    return ("echec" if ouvert_protege else "avertissement"), diff
