from app.services.verificateur_citations import normalise, verifie

TEXTE = "Responsable d'équipe de 12 personnes chez [MASQUÉ] depuis 2019.\nFrançais courant."


def test_citation_extraite_acceptee():
    assert verifie("responsable  d'équipe de 12 personnes", TEXTE)


def test_citation_alteree_rejetee():
    assert not verifie("Responsable d'équipe de 15 personnes", TEXTE)
    assert not verifie("Responsable d'équipe de 12 personnesx", TEXTE)


def test_nbsp_et_apostrophe_typographique():
    assert verifie("d’équipe\u00a0de\u202f12", TEXTE)
    assert verifie("D'ÉQUIPE DE 12", "d\u2019équipe\u00a0de 12")


def test_jeton_masque_accepte():
    assert verifie("chez [MASQUÉ] depuis 2019", TEXTE)


def test_citation_vide_rejetee():
    assert not verifie("", TEXTE)
    assert not verifie(" \u00a0\n", TEXTE)


def test_absente_du_texte_anonymise_rejetee():
    assert not verifie("chez Orvane depuis 2019", TEXTE)


def test_normalise():
    assert normalise("  A\u00a0 B\tC ’ ") == "a b c '"
