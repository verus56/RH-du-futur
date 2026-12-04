"""Preuve lexicale des critères : une citation doit contenir un mot-clé du critère (sécurité, formation)."""

import pytest

from app.models.enums import CodeCritere
from app.services.evaluateur_criteres import _cite_le_critere


@pytest.mark.parametrize(
    "citation",
    [
        "Taux de fréquence des accidents divisé par deux en trois ans",
        "Habilitations : CACES R489 catégorie 1",
        "Formation SST et plan sécurité",
        "Responsable de la prévention des risques",
    ],
)
def test_citation_securite_avec_mot_cle(citation):
    assert _cite_le_critere(citation, CodeCritere.SECURITE.value)


@pytest.mark.parametrize(
    "citation",
    [
        "Encadrement d'une équipe de 12 préparateurs et 2 caristes",
        "Diagnostics de productivité d'entrepôts : plans d'action à 8-15 % de gains",
        "Cheffe de rayon textile, en reconversion vers la logistique",
    ],
)
def test_citation_securite_sans_mot_cle_rejetee(citation):
    assert not _cite_le_critere(citation, CodeCritere.SECURITE.value)


@pytest.mark.parametrize(
    "citation",
    [
        "2012 · Licence professionnelle Logistique et pilotage des flux, IUT Lyon 1",
        "Diplôme d'ingénieur, École Centrale de Nantes",
        "BTS Management des unités commerciales",
        "Bac professionnel Logistique",
    ],
)
def test_citation_formation_avec_mot_cle(citation):
    assert _cite_le_critere(citation, CodeCritere.FORMATION.value)


def test_citation_formation_sans_mot_cle_rejetee():
    assert not _cite_le_critere("Cheffe de rayon textile, en reconversion vers la logistique",
                                CodeCritere.FORMATION.value)


def test_mot_cle_doit_commencer_un_mot():
    # « dut » ne doit pas matcher l'intérieur d'un autre mot.
    assert not _cite_le_critere("Pilotage de l'équipe dutch", CodeCritere.FORMATION.value)
