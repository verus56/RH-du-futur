"""Tests de manifestes et de configuration (tâche 1.4 ; exigences 17.8, 17.9, 20.2, 20.5-20.7).

Analyse statique uniquement : aucun appel réseau, aucune lecture de .env (le vrai fichier .env,
git-ignoré, peut contenir un secret et n'est jamais ouvert ici).
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"

# 20.6 : dépendances backend autorisées (noms normalisés en minuscules, '_' -> '-').
BACKEND_RUNTIME_ALLOWED = {
    "fastapi", "uvicorn", "pydantic", "sqlmodel", "mistralai", "pymupdf", "python-docx",
    "python-multipart",
}
BACKEND_DEV_ALLOWED = {"pytest", "hypothesis", "pytest-asyncio", "httpx"}

# 20.7 : next, react, typescript, tailwindcss. react-dom est le compagnon obligatoire de react ;
# @types/*, postcss et autoprefixer sont l'outillage requis par TypeScript et Tailwind.
FRONTEND_ALLOWED = {"next", "react", "react-dom", "typescript", "tailwindcss", "postcss", "autoprefixer"}
FRONTEND_ALLOWED_PREFIXES = ("@types/",)

# 20.2 : frameworks d'agents interdits dans le code du backend.
AGENT_FRAMEWORKS = {
    "langchain", "langchain_core", "langchain_community", "langgraph", "langsmith",
    "google.adk", "google_adk", "adk", "llama_index", "llamaindex", "autogen", "crewai",
    "haystack", "semantic_kernel", "smolagents", "pydantic_ai", "agents", "swarm",
}


# --------------------------------------------------------------------------- helpers
def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_requirements(text: str) -> dict[str, str]:
    """{nom normalisé: spécificateur de version} ; ignore commentaires, options et lignes vides."""
    deps: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?\s*(.*)$", line)
        assert m, f"ligne de requirements illisible : {raw!r}"
        deps[_normalise(m.group(1))] = m.group(3).strip()
    return deps


def disallowed_python(deps: dict[str, str], allowed: set[str]) -> list[str]:
    return sorted(set(deps) - allowed)


def disallowed_frontend(pkg: dict) -> list[str]:
    names = set(pkg.get("dependencies", {})) | set(pkg.get("devDependencies", {}))
    names |= set(pkg.get("peerDependencies", {})) | set(pkg.get("optionalDependencies", {}))
    return sorted(
        n for n in names
        if n not in FRONTEND_ALLOWED and not n.startswith(FRONTEND_ALLOWED_PREFIXES)
    )


def forbidden_imports(source: str) -> list[str]:
    """Modules importés (ou importés dynamiquement par chaîne) appartenant à un framework d'agents."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules = [node.module]
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, (ast.Name, ast.Attribute))
            and getattr(node.func, "id", getattr(node.func, "attr", "")) in {"import_module", "__import__"}
            and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
        ):
            modules = [node.args[0].value]
        for mod in modules:
            parts = mod.split(".")
            if any(".".join(parts[: i + 1]) in AGENT_FRAMEWORKS for i in range(len(parts))):
                found.append(mod)
    return found


def backend_sources() -> list[Path]:
    app = BACKEND / "app"
    return sorted(p for p in app.rglob("*.py") if "__pycache__" not in p.parts)


def parse_env_file(text: str) -> dict[str, str]:
    env: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            env[k.strip()] = v.strip()
    return env


# --------------------------------------------------------------------------- 20.6 backend
def test_requirements_runtime_dans_la_liste_autorisee():
    deps = parse_requirements((BACKEND / "requirements.txt").read_text(encoding="utf-8"))
    assert deps, "requirements.txt vide"
    assert disallowed_python(deps, BACKEND_RUNTIME_ALLOWED) == []
    assert deps["pydantic"].startswith("==2."), "pydantic v2 exigé"


def test_requirements_dev_dans_la_liste_autorisee():
    deps = parse_requirements((BACKEND / "requirements-dev.txt").read_text(encoding="utf-8"))
    assert deps, "requirements-dev.txt vide"
    assert disallowed_python(deps, BACKEND_DEV_ALLOWED) == []


def test_controle_negatif_dependance_python_non_autorisee():
    deps = parse_requirements("fastapi==1\nlangchain==0.1\nGoogle_ADK>=1  # agent\n-r autre.txt\n")
    assert disallowed_python(deps, BACKEND_RUNTIME_ALLOWED) == ["google-adk", "langchain"]


# --------------------------------------------------------------------------- 20.7 frontend
def test_package_json_dans_la_liste_autorisee():
    pkg = json.loads((REPO / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert disallowed_frontend(pkg) == []
    for requis in ("next", "react", "typescript", "tailwindcss"):
        assert requis in {**pkg["dependencies"], **pkg["devDependencies"]}


def test_controle_negatif_dependance_frontend_non_autorisee():
    pkg = {"dependencies": {"next": "1", "axios": "1"}, "devDependencies": {"@types/node": "1", "zustand": "1"}}
    assert disallowed_frontend(pkg) == ["axios", "zustand"]


# --------------------------------------------------------------------------- 20.2 frameworks d'agents
def test_aucun_import_de_framework_d_agents_dans_le_backend():
    fichiers = backend_sources()
    assert fichiers, "aucun fichier backend/app analysé"
    fautifs = {
        str(p.relative_to(BACKEND)): mods
        for p in fichiers
        if (mods := forbidden_imports(p.read_text(encoding="utf-8")))
    }
    assert fautifs == {}


def test_controle_negatif_import_de_framework_d_agents_detecte():
    assert forbidden_imports("import langchain.agents\n") == ["langchain.agents"]
    assert forbidden_imports("from google.adk.agents import Agent\n") == ["google.adk.agents"]
    assert forbidden_imports("from llama_index.core import X\n") == ["llama_index.core"]
    assert forbidden_imports("import importlib\nimportlib.import_module('crewai')\n") == ["crewai"]
    assert forbidden_imports("import json\nfrom mistralai.client import Mistral\n") == []


# --------------------------------------------------------------------------- 17.8 Dockerfile
def test_dockerfile_backend_installe_ffmpeg():
    dockerfile = (BACKEND / "Dockerfile").read_text(encoding="utf-8")
    instructions = re.sub(r"\\\r?\n", " ", dockerfile)  # joint les continuations de ligne
    installs = [
        line for line in instructions.splitlines()
        if line.strip().startswith("RUN") and "apt-get install" in line
    ]
    assert any(re.search(r"\bffmpeg\b", line) for line in installs), "ffmpeg absent du Dockerfile"


# --------------------------------------------------------------------------- 17.9 / 20.5 .env.example
def test_env_example_documente_les_modeles_audio_et_aucune_cle():
    env = parse_env_file((REPO / ".env.example").read_text(encoding="utf-8"))
    assert env.get("MISTRAL_STT_MODEL") == "voxtral-mini-transcribe-3-0"
    assert env.get("MISTRAL_TTS_MODEL") == "voxtral-mini-tts-3-0"
    assert env.get("MISTRAL_LLM_MODEL"), "modèle texte par défaut non documenté"
    assert "MISTRAL_API_KEY" in env, "variable MISTRAL_API_KEY non documentée"
    assert env["MISTRAL_API_KEY"] == "", "MISTRAL_API_KEY doit être vide dans .env.example"


def test_env_example_ne_contient_aucun_motif_de_secret():
    texte = (REPO / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"mstrl_|sk-[A-Za-z0-9]{16,}|[A-Za-z0-9_\-]{32,}", texte)


def test_controle_negatif_cle_non_vide_detectee():
    assert parse_env_file("MISTRAL_API_KEY=abc\n")["MISTRAL_API_KEY"] != ""
    assert parse_env_file("MISTRAL_API_KEY=\n")["MISTRAL_API_KEY"] == ""


def test_dotenv_est_ignore_par_git():
    lignes = {l.strip() for l in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()}
    assert ".env" in lignes
    assert "!.env.example" in lignes


# --------------------------------------------------------------------------- chargeur .env (config.py)
def test_chargeur_dotenv_ne_remplace_pas_l_environnement(tmp_path, monkeypatch):
    from app.config import load_dotenv_file

    fichier = tmp_path / ".env"
    fichier.write_text("# commentaire\nA_TEST_VAR=depuis_fichier\nB_TEST_VAR='quoted'\nC_TEST_VAR=\n", encoding="utf-8")
    monkeypatch.setenv("A_TEST_VAR", "existante")
    monkeypatch.delenv("B_TEST_VAR", raising=False)
    monkeypatch.delenv("C_TEST_VAR", raising=False)
    try:
        chargees = load_dotenv_file([tmp_path / "absent.env", fichier])
        import os

        assert os.environ["A_TEST_VAR"] == "existante"
        assert os.environ["B_TEST_VAR"] == "quoted"
        assert os.environ["C_TEST_VAR"] == ""
        assert sorted(chargees) == ["B_TEST_VAR", "C_TEST_VAR"]
    finally:
        import os

        os.environ.pop("B_TEST_VAR", None)
        os.environ.pop("C_TEST_VAR", None)


def test_chargeur_dotenv_sans_fichier_est_sans_effet(tmp_path):
    from app.config import load_dotenv_file

    assert load_dotenv_file([tmp_path / "nope.env"]) == []
