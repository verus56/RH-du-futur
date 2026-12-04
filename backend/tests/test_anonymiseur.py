"""Tests de l'Anonymiseur (tâche 3.2 ; exigences 3.7, 3.8, 15.1, 5.8)."""

from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from app.services.anonymiseur import MASK, anonymize

CV_DIR = Path(
    r"C:\Users\thame\Downloads\Test Full Stack IA - La RH du futur - Dossier candidat-20261201T202726Z-1-001\Dossier candidat"
)


def _docx_text(path: Path) -> str:
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf8")
    xml = xml.replace("</w:p>", "\n").replace("</w:tc>", " | ")
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def _cv(prefix: str) -> str:
    files = list(CV_DIR.glob(f"{prefix}*.docx"))
    if not files:
        pytest.skip("CV d'exemple indisponible")
    return _docx_text(files[0])


# (préfixe, nom, e-mail, téléphone, âge, faits à conserver)
CASES = [
    ("CV 01", ["Karim", "BENALI"], "karim.benali.logistique@mail.fr", "06 41 27 83 90", "38 ans",
     ["Lyon (69)", "Douze ans", "45 collaborateurs", "Mars 2018", "SAP EWM", "TOEIC 905", "18 préparateurs"]),
    ("CV 02", ["Léa", "FONTAINE"], "lea.fontaine@mail.fr", "07 82 16 45 03", "27 ans",
     ["Lille (59)", "12 préparateurs", "Sept. 2022", "Manhattan WMS", "anglais courant (C1)"]),
    ("CV 03", ["Thomas", "REY"], "thomas.rey@mail.fr", "06 09 54 71 22", "34 ans",
     ["Huit ans", "Sept. 2017", "3 à 5 consultants"]),
    ("CV 04", ["Inès", "MOREL"], "ines.morel@mail.fr", "06 73 38 19 64", "35 ans",
     ["Dix ans", "équipe de 8 employés", "2016 à aujourd'hui"]),
    ("CV 05", ["Paul", "VASSEUR"], "paul.vasseur@mail.fr", "06 25 90 47 18", "31 ans",
     ["Six ans", "15 agents de quai", "Janv. 2020", "CACES R489"]),
    ("CV 06", ["Ana", "RIBEIRO"], "ana.ribeiro.pt@mail.com", "+33 6 58 14 72 30", "41 years old",
     ["Lyon, France", "team of 70 including 6 shift leaders", "B1 reached", "French (intermediate, B1)",
      "Ten years", "2012 to 2022", "English (fluent)"]),
]


@pytest.mark.parametrize("prefix,names,email,phone,age,facts", CASES)
def test_sample_cvs(prefix, names, email, phone, age, facts):
    original = _cv(prefix)
    out = anonymize(original)
    for n in names:
        assert n not in out
    assert email not in out
    assert phone not in out
    assert age not in out
    assert MASK in out
    for f in facts:
        assert f in out, f
    assert anonymize(out) == out


def test_header_name_masked_first_line():
    out = anonymize("Karim BENALI\nResponsable d'entrepôt\nLyon (69)")
    assert out.splitlines()[0] == MASK
    assert "Responsable d'entrepôt" in out


def test_email_masked_entirely_when_local_part_holds_a_name():
    out = anonymize("Karim BENALI\nContact : karim.benali@exemple-logistique.fr")
    assert "@" not in out and "exemple-logistique" not in out
    assert anonymize(out) == out


def test_hint_names_masked_everywhere():
    out = anonymize("Profil\nContact : Madame Dupont, rattachée à Jean-Luc", {"nom": "Dupont", "prenom": "Jean-Luc"})
    assert "Dupont" not in out and "Jean-Luc" not in out


def test_age_variants_masked_but_experience_kept():
    assert "38" not in anonymize("Lyon · 38 ans · Permis B")
    assert "41" not in anonymize("Lyon · 41 years old")
    assert "45" not in anonymize("Âgé de 45 ans, Lyon")
    assert "1987" not in anonymize("Né le 12/03/1987 à Lyon")
    kept = "10 ans d'expérience en logistique, dont 7 ans en direction de site, équipe de 45 personnes"
    assert anonymize(kept) == kept


def test_gender_nationality_and_urls():
    out = anonymize("Sexe : Homme\nNationalité : française\nM. Martin\nhttps://www.linkedin.com/in/jean-dupont\nlinkedin.com/in/x")
    for s in ("Homme", "française", "M. Martin", "linkedin", "jean-dupont"):
        assert s not in out
    assert "Martin" in out  # seule la civilité est masquée


def test_language_levels_and_dates_kept():
    t = "Langues : français B1, anglais C1 · Janv. 2020 à aujourd'hui · +18 % · 35 000 m² · 2x8"
    assert anonymize(t) == t


def test_empty_and_pure():
    assert anonymize("") == ""
    hint = {"nom": "X"}
    anonymize("Jean DUPONT", hint)
    assert hint == {"nom": "X"}


@settings(max_examples=100, deadline=None)
@given(st.text(max_size=300))
def test_idempotent_property(s):
    """**Validates: Requirements 3.7, 15.1**"""
    once = anonymize(s)
    assert anonymize(once) == once
