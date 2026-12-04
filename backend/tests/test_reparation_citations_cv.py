"""Réparation déterministe des citations non contiguës de l'extraction CV (outils, certifications, langues)."""
from app.models.schemas import ItemAvecCitation, ProfilStructure
from app.services.extracteur_cv import reparer_citation, verifier_citations_profil

# Lignes du CV d'exemple (Karim), tel que transmis après anonymisation
TEXTE = """\
Responsable d'entrepôt logistique
[MASQUÉ] · Permis B
COMPÉTENCES ET LANGUES
Systèmes : SAP EWM (key user puis référent site), Excel avancé, Power BI
Habilitations : CACES R489 catégories 1, 3 et 5, SST
Langues : anglais courant (TOEIC 905), échanges réguliers avec prestataires belges et néerlandais
"""


def _it(valeur: str, citation: str) -> ItemAvecCitation:
    return ItemAvecCitation(valeur=valeur, citation=citation)


def test_citations_reconstruites_sont_reparees_sans_alerte():
    profil = ProfilStructure(
        outils=[
            _it("SAP EWM", "SAP EWM"),
            _it("Excel avancé", "Systèmes : Excel avancé"),
            _it("Power BI", "Systèmes : Power BI"),
        ],
        certifications=[_it("SST", "Habilitations : SST"), _it("CACES R489", "CACES R489")],
    )
    propre, alertes = verifier_citations_profil(profil, TEXTE)
    assert alertes == []
    assert [o.valeur for o in propre.outils] == ["SAP EWM", "Excel avancé", "Power BI"]
    assert [c.valeur for c in propre.certifications] == ["SST", "CACES R489"]
    assert propre.outils[1].citation == "Excel avancé"
    assert propre.certifications[0].citation == "SST"


def test_valeur_absente_reste_ecartee_avec_alerte():
    profil = ProfilStructure(
        outils=[_it("Oracle WMS", "Systèmes : Oracle WMS"), _it("Power BI", "Power BI")],
    )
    propre, alertes = verifier_citations_profil(profil, TEXTE)
    assert [o.valeur for o in propre.outils] == ["Power BI"]
    assert len(alertes) == 1 and alertes[0].type == "citation_rejetee"
    assert "outil" in alertes[0].message


def test_citation_valide_inchangee():
    it = _it("Power BI", "Excel avancé, Power BI")
    propre, alertes = verifier_citations_profil(ProfilStructure(outils=[it]), TEXTE)
    assert alertes == [] and propre.outils[0].citation == "Excel avancé, Power BI"


def test_reparation_unitaire():
    assert reparer_citation(_it("Excel avancé", "Systèmes : Excel avancé"), TEXTE).citation == "Excel avancé"
    assert reparer_citation(_it("Oracle", "Systèmes : Oracle"), TEXTE) is None
    assert reparer_citation(_it("", "x"), TEXTE) is None
    assert reparer_citation(_it("a", "x"), TEXTE) is None


def test_experience_non_reparee():
    """Seuls outils/langues/certifications sont réparés : une expérience à citation fausse est écartée."""
    from app.models.schemas import ExperienceProfil

    exp = ExperienceProfil(poste="Directeur", duree_mois=12, est_encadrement_hierarchique=True,
                           citation="Directeur général monde")
    propre, alertes = verifier_citations_profil(ProfilStructure(experiences=[exp]), TEXTE)
    assert propre.experiences == [] and len(alertes) == 1
