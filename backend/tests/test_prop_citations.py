"""Property 8 : cohérence du Vérificateur_Citations."""

from hypothesis import assume, given, settings, strategies as st

from app.services.verificateur_citations import normalise, verifie

_ALPHABET = st.sampled_from(
    list("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789éèàçÉÀ'’.,-")
    + [" ", " ", "\n", "\t", "\u00a0"]
)
_MOTS = st.text(alphabet=_ALPHABET, max_size=60) | st.lists(
    st.sampled_from(["[MASQUÉ]", "Responsable", "équipe", "chez", "2019", " ", "\n"]),
    max_size=12,
).map("".join)


@st.composite
def _texte_et_sous_chaine(draw):
    texte = draw(st.lists(_MOTS, min_size=1, max_size=5).map(" ".join))
    i = draw(st.integers(0, len(texte)))
    j = draw(st.integers(i, len(texte)))
    return texte, texte[i:j]


# Feature: rh-du-futur-recrutement, Property 8: Cohérence du Vérificateur_Citations
# **Validates: Requirements 4.3, 18.16, 15.1**
@settings(max_examples=200, deadline=None)
@given(_texte_et_sous_chaine())
def test_toute_sous_chaine_du_texte_anonymise_est_acceptee(data):
    texte, sous_chaine = data
    assume(normalise(sous_chaine))  # une citation vide n'est jamais valide
    assert verifie(sous_chaine, texte)
    # insensible à la casse et aux espaces multiples
    assert verifie("  ".join(sous_chaine.upper().split()), texte)


# Feature: rh-du-futur-recrutement, Property 8: Cohérence du Vérificateur_Citations
# **Validates: Requirements 4.3, 18.16, 15.1**
@settings(max_examples=100, deadline=None)
@given(
    st.text(alphabet=st.sampled_from(list("abcdef ")), min_size=1, max_size=40),
)
def test_citation_absente_du_texte_est_rejetee(texte):
    citation = "zzz[MASQUÉ]"  # contient des caractères absents de l'alphabet du texte
    assert not verifie(citation, texte)
