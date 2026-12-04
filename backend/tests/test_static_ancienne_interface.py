"""Feature: rh-du-futur-recrutement, tâche 24.5 : retrait de l'ancienne interface.

Analyse statique du code source du Frontend (aucun appel réseau).

Choix de périmètre : seul `frontend/` est analysé (.ts/.tsx/.css/.json et les
documents .md de `frontend/`, hors node_modules, .next, .git), de façon stricte
et sans liste blanche. Le README.md racine et `docs/` ne sont pas analysés : le
README mentionne volontairement le retrait de ces éléments (« n'existent plus »).

Interdits : « Après votre décision », « Décisions du recruteur » (insensible à la
casse, aux accents et aux espaces multiples), le titre de colonne « Invités » et
toute référence aux composants retirés DashboardBoard, DashboardCandidateCard,
FicheActions.

**Validates: Requirements 26.7, 26.8, 18.31**
"""
from __future__ import annotations

import re
import shutil
import unicodedata
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"

EXCLUDED_DIRS = {"node_modules", ".next", ".git"}
SCANNED_SUFFIXES = {".ts", ".tsx", ".css", ".json", ".md"}
LOCKFILE = "package-lock.json"

REMOVED_COMPONENTS = ("DashboardBoard", "DashboardCandidateCard", "FicheActions")
COMPONENT_RE = re.compile(r"\b(?:" + "|".join(REMOVED_COMPONENTS) + r")\b")
FORBIDDEN_PHRASES = {
    "apres votre decision": "section « Après votre décision »",
    "decisions du recruteur": "section « Décisions du recruteur »",
}
# « Invités » comme titre de colonne : littéral de chaîne ou texte JSX.
LANE_RE = re.compile(r"""["'`>]\s*invites\s*["'`<]|\btitre?\s*[:=]\s*["'`]\s*invites\b""")


def _norm(text: str) -> str:
    """Minuscules, sans accents, espaces multiples réduits."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", stripped.casefold())


def _files(root: Path):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if not p.is_file() or EXCLUDED_DIRS & set(rel.parts):
            continue
        if p.name == LOCKFILE or p.suffix not in SCANNED_SUFFIXES:
            continue
        yield p, rel


def scan_ancienne_interface(root: Path) -> list[str]:
    violations: list[str] = []
    for p, rel in _files(root):
        text = p.read_text(encoding="utf-8", errors="replace")
        # Phrases : recherche sur le texte entier pour couvrir les retours à la ligne.
        flat = _norm(text)
        for phrase, label in FORBIDDEN_PHRASES.items():
            if phrase in flat:
                violations.append(f"{rel.as_posix()}: {label}")
        for n, line in enumerate(text.splitlines(), 1):
            where = f"{rel.as_posix()}:{n}"
            if LANE_RE.search(_norm(line)):
                violations.append(f"{where}: colonne « Invités »")
            if p.suffix in {".ts", ".tsx"} and COMPONENT_RE.search(line):
                violations.append(f"{where}: composant retiré {COMPONENT_RE.search(line).group(0)}")
    return violations


def test_ancienne_interface_absente():
    assert FRONTEND.is_dir()
    assert scan_ancienne_interface(FRONTEND) == []


@pytest.fixture()
def frontend_copy(tmp_path: Path) -> Path:
    dest = tmp_path / "frontend"
    shutil.copytree(FRONTEND, dest, ignore=shutil.ignore_patterns("node_modules", ".next"))
    assert scan_ancienne_interface(dest) == []  # point de départ propre
    return dest


@pytest.mark.parametrize(
    "name,content,expected",
    [
        ("a.tsx", "<h2>Après votre décision</h2>\n", "Après votre décision"),
        ("b.tsx", "<h2>Décisions du recruteur</h2>\n", "Décisions du recruteur"),
        ("c.tsx", "<h2>APRES VOTRE DECISION</h2>\n", "Après votre décision"),
        ("d.tsx", "<h2>décisions   du\u00a0recruteur</h2>\n", "Décisions du recruteur"),
        ("e.tsx", "<h2>Après\nvotre décision</h2>\n", "Après votre décision"),
        ("f.tsx", 'const lanes = [{ titre: "Invités" }];\n', "Invités"),
        ("g.tsx", "<h3>Invités</h3>\n", "Invités"),
        ("h.tsx", 'import DashboardBoard from "@/components/DashboardBoard";\n', "DashboardBoard"),
        ("i.tsx", 'import DashboardCandidateCard from "./DashboardCandidateCard";\n', "DashboardCandidateCard"),
        ("j.tsx", 'import { FicheActions } from "@/components/FicheActions";\n', "FicheActions"),
        ("k.md", "## Après votre décision\n", "Après votre décision"),
    ],
)
def test_negative_control_injected_text_is_flagged(frontend_copy: Path, name, content, expected):
    target = frontend_copy / "components" / name
    target.parent.mkdir(exist_ok=True)
    target.write_text(content, encoding="utf-8")
    violations = scan_ancienne_interface(frontend_copy)
    assert any(name in v and expected in v for v in violations), violations


def test_excluded_dirs_are_ignored(frontend_copy: Path):
    hidden = frontend_copy / ".next" / "x.json"
    hidden.parent.mkdir(exist_ok=True)
    hidden.write_text('"Après votre décision" DashboardBoard', encoding="utf-8")
    assert scan_ancienne_interface(frontend_copy) == []
