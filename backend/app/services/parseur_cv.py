"""Service Parsing (ParseurCV) : fichier PDF/DOCX -> texte brut.

Exigences 2.2, 2.3, 2.4, 2.5, 2.7, 2.8.
- Le type réel est déterminé par le contenu (magic bytes), jamais par l'extension
  ni par le type MIME déclaré.
- Les fichiers > 5 Mo sont rejetés avant tout parsing.
- Aucune exception ne sort de `parse` : l'échec d'un fichier n'interrompt pas un lot.
"""

from __future__ import annotations

import io
import logging
import zipfile
from dataclasses import dataclass
from typing import Literal, Optional

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TEXT_CHARS = 30_000

ParseStatus = Literal["ok", "empty", "corrupted", "unsupported_type"]
DetectedType = Literal["pdf", "docx"]


@dataclass
class ParseResult:
    text: Optional[str]
    status: ParseStatus
    truncated: bool = False
    # Précision facultative : "too_large", "encrypted", "not_a_cv_type", ...
    reason: Optional[str] = None


def detect_type(file_bytes: bytes) -> Optional[DetectedType]:
    """Détecte 'pdf' ou 'docx' par les octets du fichier ; None sinon.

    Implémenté à la main (sans libmagic) pour fonctionner sur toutes les plateformes.
    Un ZIP n'est reconnu comme DOCX que s'il contient une entrée `word/`.
    """
    if file_bytes[:1024].find(b"%PDF-") != -1 and file_bytes.lstrip(b"\x00\r\n\t ")[:5] == b"%PDF-":
        return "pdf"
    if file_bytes[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                if any(n.startswith("word/") for n in zf.namelist()):
                    return "docx"
        except zipfile.BadZipFile:
            return None
    return None


def _is_zip_signature(file_bytes: bytes) -> bool:
    return file_bytes[:4] in (b"PK\x03\x04", b"PK\x05\x06")


def _extract_pdf(file_bytes: bytes) -> ParseResult:
    import pymupdf

    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    try:
        if doc.needs_pass or doc.is_encrypted:
            return ParseResult(None, "corrupted", reason="encrypted")
        parts = [page.get_text("text") for page in doc]
    finally:
        doc.close()
    return _finalize("\n".join(parts))


def _extract_docx(file_bytes: bytes) -> ParseResult:
    import docx

    document = docx.Document(io.BytesIO(file_bytes))
    parts: list[str] = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                if cell.text not in cells:  # cellules fusionnées répétées
                    cells.append(cell.text)
            parts.append(" | ".join(cells))
    return _finalize("\n".join(parts))


def _finalize(text: str) -> ParseResult:
    if not text.strip():
        return ParseResult(None, "empty")
    if len(text) > MAX_TEXT_CHARS:
        return ParseResult(text[:MAX_TEXT_CHARS], "ok", truncated=True)
    return ParseResult(text, "ok")


def parse(file_bytes: bytes, declared_mime: str = "") -> ParseResult:
    """Convertit un CV en texte. `declared_mime` est ignoré pour la décision de type."""
    try:
        if len(file_bytes) > MAX_FILE_BYTES:
            return ParseResult(None, "unsupported_type", reason="too_large")
        if not file_bytes:
            return ParseResult(None, "corrupted", reason="empty_file")

        kind = detect_type(file_bytes)
        if kind is None:
            if file_bytes[:5] == b"%PDF-" or _is_zip_signature(file_bytes):
                # Signature reconnue mais contenu inexploitable (ZIP tronqué, etc.)
                if file_bytes[:5] == b"%PDF-":
                    kind = "pdf"
                else:
                    try:
                        zipfile.ZipFile(io.BytesIO(file_bytes)).close()
                        return ParseResult(None, "unsupported_type", reason="not_a_cv_type")
                    except zipfile.BadZipFile:
                        return ParseResult(None, "corrupted", reason="bad_zip")
            else:
                return ParseResult(None, "unsupported_type", reason="not_a_cv_type")

        if kind == "pdf":
            return _extract_pdf(file_bytes)
        return _extract_docx(file_bytes)
    except Exception as exc:  # noqa: BLE001 - un fichier défaillant ne doit jamais casser un lot
        logger.warning("Échec du parsing d'un CV : %s", type(exc).__name__)
        return ParseResult(None, "corrupted", reason=type(exc).__name__)
