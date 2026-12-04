"""Feature: rh-du-futur-recrutement, Property 18: Isolation des dépendances et du secret
Mistral côté Frontend.

Analyse statique du dépôt (aucun appel réseau, aucune dépendance ajoutée).

**Validates: Requirements 20.9, 20.10, 20.11**
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"

EXCLUDED_DIRS = {"node_modules", ".next", ".git"}
SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".css", ".json", ".html"}
SOURCE_NAMES = {"Dockerfile", ".dockerignore", ".gitignore"}
LOCKFILE = "package-lock.json"
# Fichiers de prose (DEPENDENCIES.md, VOICE_MANUAL_TEST.md...) : suffixe .md, non scannés.

# Bibliothèques exclues (exigences 20.9, 20.10) : noms exacts ou préfixes de scope.
EXCLUDED_EXACT = {
    "axios", "redux", "react-redux", "zustand", "next-auth", "ai", "copilotkit",
    "ws", "websocket", "socket.io", "socket.io-client", "i18next", "react-i18next",
    "next-i18next", "next-intl", "react-intl", "react-native-audio", "howler", "tone",
    "wavesurfer.js", "recordrtc", "prisma", "typeorm", "sequelize", "mongoose",
    "knex", "drizzle-orm", "mikro-orm",
}
EXCLUDED_PREFIXES = (
    "@reduxjs/", "@ai-sdk/", "@copilotkit/", "@prisma/", "@auth/", "@mikro-orm/",
    "socket.io-", "@mistralai/",
)

IMPORT_RE = re.compile(
    r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)["']([^"']+)["']"""
)
MISTRAL_ALLOWED_IDENT = "mistral_api_key_present"  # champ booléen du contrat /api/health
KEY_LIKE_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}|\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{32,}\b")
DATA_URI_RE = re.compile(r"data:[\w/+.-]+;base64,[A-Za-z0-9+/=]*")  # médias embarqués, pas des clés
WEBSOCKET_RE = re.compile(r"\bnew\s+WebSocket\s*\(")
MISSING_VAR_RE = re.compile(r'^\s*const\s+MISSING_VAR_NAME\s*=\s*"MISTRAL_API_KEY"\s*;\s*$')


def _is_excluded_lib(name: str) -> bool:
    if name in EXCLUDED_EXACT or name.startswith(EXCLUDED_PREFIXES):
        return True
    return name.split("/")[0] in EXCLUDED_EXACT and not name.startswith(".")


def _source_files(root: Path):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if not p.is_file() or EXCLUDED_DIRS & set(rel.parts):
            continue
        if p.name == LOCKFILE or p.name == "package.json":
            continue  # manifestes : analysés séparément
        if p.suffix in SOURCE_SUFFIXES or p.name in SOURCE_NAMES:
            yield p, rel


def _scan_manifest(path: Path, label: str) -> list[str]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if path.name == LOCKFILE:
        data = data.get("packages", {}).get("", {})
    found = []
    for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        for name in data.get(section, {}) or {}:
            if _is_excluded_lib(name) or "mistral" in name.lower():
                found.append(f"{label}: dépendance exclue '{name}'")
    return found


def scan_frontend(root: Path) -> list[str]:
    """Retourne la liste des violations (vide si le Frontend est isolé)."""
    violations: list[str] = []
    for p, rel in _source_files(root):
        is_health_banner = rel.as_posix() == "components/HealthBanner.tsx"
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            where = f"{rel.as_posix()}:{n}"
            if "api.mistral.ai" in line.lower():
                violations.append(f"{where}: URL de l'API Mistral")
            cleaned = line.replace(MISTRAL_ALLOWED_IDENT, "")
            if "mistral" in cleaned.lower():
                allowed = is_health_banner and (
                    cleaned.lstrip().startswith("//") or MISSING_VAR_RE.match(cleaned)
                )
                if not allowed:
                    violations.append(f"{where}: référence à Mistral")
            if KEY_LIKE_RE.search(DATA_URI_RE.sub("", line)):
                violations.append(f"{where}: chaîne ressemblant à une clé")
            if p.suffix in {".ts", ".tsx"}:
                for m in IMPORT_RE.finditer(line):
                    if _is_excluded_lib(m.group(1)):
                        violations.append(f"{where}: import de '{m.group(1)}'")
                if WEBSOCKET_RE.search(line):
                    violations.append(f"{where}: usage de WebSocket")
    violations += _scan_manifest(root / "package.json", "package.json")
    violations += _scan_manifest(root / LOCKFILE, LOCKFILE)
    return violations


def test_frontend_is_isolated():
    assert FRONTEND.is_dir()
    assert scan_frontend(FRONTEND) == []


@pytest.fixture()
def frontend_copy(tmp_path: Path) -> Path:
    dest = tmp_path / "frontend"
    shutil.copytree(FRONTEND, dest, ignore=shutil.ignore_patterns("node_modules", ".next"))
    assert scan_frontend(dest) == []  # point de départ propre
    return dest


def test_negative_control_mistral_reference(frontend_copy: Path):
    (frontend_copy / "lib" / "leak.ts").write_text(
        'export const URL = "https://api.mistral.ai/v1/chat";\n', encoding="utf-8"
    )
    assert any("Mistral" in v for v in scan_frontend(frontend_copy))


def test_negative_control_mistral_key_variable_outside_exception(frontend_copy: Path):
    (frontend_copy / "lib" / "api.ts").open("a", encoding="utf-8").write(
        'const k = process.env.MISTRAL_API_KEY;\n'
    )
    assert any("Mistral" in v for v in scan_frontend(frontend_copy))


def test_negative_control_key_like_string(frontend_copy: Path):
    (frontend_copy / "lib" / "k.ts").write_text(
        'export const T = "' + "a1" * 20 + '";\n', encoding="utf-8"
    )
    assert any("clé" in v for v in scan_frontend(frontend_copy))


def test_negative_control_axios_import(frontend_copy: Path):
    (frontend_copy / "lib" / "http.ts").write_text(
        'import axios from "axios";\nexport default axios;\n', encoding="utf-8"
    )
    assert any("axios" in v for v in scan_frontend(frontend_copy))


def test_negative_control_socketio_dependency(frontend_copy: Path):
    pkg = frontend_copy / "package.json"
    data = json.loads(pkg.read_text(encoding="utf-8"))
    data["dependencies"]["socket.io-client"] = "4.8.1"
    pkg.write_text(json.dumps(data), encoding="utf-8")
    assert any("socket.io" in v for v in scan_frontend(frontend_copy))


def test_negative_control_lockfile_dependency(frontend_copy: Path):
    lock = frontend_copy / LOCKFILE
    if not lock.exists():
        pytest.skip("pas de lockfile")
    data = json.loads(lock.read_text(encoding="utf-8"))
    data["packages"][""].setdefault("dependencies", {})["zustand"] = "5.0.0"
    lock.write_text(json.dumps(data), encoding="utf-8")
    assert any("zustand" in v for v in scan_frontend(frontend_copy))
