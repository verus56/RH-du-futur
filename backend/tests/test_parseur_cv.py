import io
import os
from pathlib import Path

import pymupdf
import pytest
from docx import Document
from hypothesis import given, settings, strategies as st

from app.services.parseur_cv import MAX_TEXT_CHARS, detect_type, parse


def make_docx(text: str) -> bytes:
    d = Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_pdf(text: str | None) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_docx_ok():
    r = parse(make_docx("Responsable entrepot Lyon"), "application/pdf")  # MIME ignoré
    assert r.status == "ok" and "Responsable entrepot" in r.text and not r.truncated


def test_pdf_ok():
    r = parse(make_pdf("Hello logistique"), "text/plain")
    assert r.status == "ok" and "Hello logistique" in r.text


def test_empty_pdf():
    assert parse(make_pdf(None), "application/pdf").status == "empty"


def test_empty_docx():
    assert parse(make_docx(""), "x").status == "empty"


def test_corrupted_pdf_and_docx():
    assert parse(b"%PDF-1.4\ngarbage garbage", "application/pdf").status == "corrupted"
    assert parse(make_docx("abc")[:200], "x").status == "corrupted"


def test_encrypted_pdf_is_captured():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "secret")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    r = parse(data, "application/pdf")
    assert r.status == "corrupted" and r.text is None


def test_renamed_txt_is_unsupported():
    assert parse(b"just some text", "application/pdf").status == "unsupported_type"


def test_zip_without_word_is_unsupported():
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sheet.xml", "x")
    assert detect_type(buf.getvalue()) is None
    assert parse(buf.getvalue(), "x").status == "unsupported_type"


def test_over_5mb_rejected_before_parsing():
    r = parse(b"%PDF-" + b"0" * (5 * 1024 * 1024), "application/pdf")
    assert r.status == "unsupported_type" and r.reason == "too_large"


def test_truncation():
    r = parse(make_docx("a" * (MAX_TEXT_CHARS + 500)), "x")
    assert r.status == "ok" and r.truncated and len(r.text) == MAX_TEXT_CHARS


@settings(max_examples=50, deadline=None)
@given(st.binary(max_size=2000))
def test_never_raises_on_arbitrary_bytes(data):
    """**Validates: Requirements 2.5, 2.7**"""
    r = parse(data, "application/pdf")
    assert r.status in {"ok", "empty", "corrupted", "unsupported_type"}


SAMPLES = Path(r"C:\Users\thame\Downloads\Test Full Stack IA - La RH du futur - Dossier candidat-20261201T202726Z-1-001\Dossier candidat")


@pytest.mark.skipif(not SAMPLES.exists(), reason="CV d'exemple absents")
def test_real_sample_cvs():
    for f in SAMPLES.glob("CV *.docx"):
        r = parse(f.read_bytes(), "application/pdf")
        assert r.status == "ok" and len(r.text) > 100, f.name
