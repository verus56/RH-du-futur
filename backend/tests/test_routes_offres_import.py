"""Import d'une annonce PDF/DOCX : POST /api/offres/extraction-texte (sans LLM, sans persistance)."""

import io

import docx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.main import create_app
from app.services.llm_client import ReplayLLMClient, get_llm_client

PHRASE = "Responsable d'entrepôt logistique, 5 ans de management, horaires décalés"


def _docx(texte: str) -> bytes:
    doc = docx.Document()
    doc.add_paragraph(texte)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pdf(texte: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), texte)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def http():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    app = create_app()

    def _session():
        with Session(engine) as s:
            yield s

    client = ReplayLLMClient(structured=[])
    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_llm_client] = lambda: client
    return TestClient(app), client, engine


def _envoi(http, nom: str, contenu: bytes, mime: str):
    return http.post(
        "/api/offres/extraction-texte",
        files={"fichier": (nom, contenu, mime)},
    )


def test_docx_renvoie_le_texte(http):
    client, llm, _ = http
    r = _envoi(client, "annonce.docx", _docx(PHRASE), "application/octet-stream")
    assert r.status_code == 200
    assert PHRASE in r.json()["texte"]
    assert r.json()["tronque"] is False
    assert llm.calls == []  # aucune extraction de critères à cette étape


def test_pdf_renvoie_le_texte(http):
    client, _, _ = http
    r = _envoi(client, "annonce.pdf", _pdf(PHRASE), "application/pdf")
    assert r.status_code == 200
    assert "entrepôt" in r.json()["texte"]


def test_import_ne_cree_aucune_offre(http):
    client, _, _ = http
    _envoi(client, "annonce.docx", _docx(PHRASE), "application/octet-stream")
    assert client.get("/api/offres").json() == []


def test_format_non_supporte_422(http):
    client, _, _ = http
    r = _envoi(client, "annonce.txt", PHRASE.encode(), "text/plain")
    assert r.status_code == 422
    assert "PDF et DOCX" in r.json()["detail"]


def test_fichier_trop_gros_422(http):
    client, _, _ = http
    r = _envoi(client, "annonce.pdf", b"%PDF-" + b"0" * (5 * 1024 * 1024 + 1), "application/pdf")
    assert r.status_code == 422
    assert "5 Mo" in r.json()["detail"]


def test_fichier_vide_422(http):
    client, _, _ = http
    r = _envoi(client, "annonce.docx", b"", "application/octet-stream")
    assert r.status_code == 422


def test_pdf_sans_texte_scanne_422(http):
    client, _, _ = http
    doc = pymupdf.open()
    doc.new_page()  # page blanche : aucun texte extractible
    data = doc.tobytes()
    doc.close()
    r = _envoi(client, "scan.pdf", data, "application/pdf")
    assert r.status_code == 422
    assert "scanné" in r.json()["detail"]
