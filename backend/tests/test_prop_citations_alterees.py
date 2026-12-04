# Feature: rh-du-futur-recrutement, Property 9: Rejet d'une citation altérée
# **Validates: Requirements 18.13**
from hypothesis import given, settings, strategies as st

from app.services.verificateur_citations import verifie

# Le texte source n'utilise que les lettres a-h : tout caractère hors de cet
# alphabet (z, #, chiffres) est absent du texte, donc une citation qui en
# contient ne peut pas en être une sous-chaîne.
_MOT = st.text(alphabet="abcdefgh", min_size=1, max_size=8)
_ABSENT = st.text(alphabet="zZ#9", min_size=1, max_size=3)


@st.composite
def _cas(draw):
    mots = draw(st.lists(_MOT, min_size=2, max_size=15))
    i = draw(st.integers(0, len(mots) - 1))
    j = draw(st.integers(i, len(mots) - 1))
    return mots, i, j


@settings(max_examples=200, deadline=None)
@given(_cas(), _ABSENT, st.data())
def test_mot_remplace_par_mot_absent_rejete(cas, absent, data):
    mots, i, j = cas
    source = " ".join(mots)
    citation = mots[i : j + 1]
    assert verifie(" ".join(citation), source)  # précondition : citation valide
    k = data.draw(st.integers(0, len(citation) - 1))
    altere = citation[:k] + [absent] + citation[k + 1 :]
    assert not verifie(" ".join(altere), source)


@settings(max_examples=200, deadline=None)
@given(_cas(), _ABSENT, st.data())
def test_caractere_insere_absent_rejete(cas, absent, data):
    mots, i, j = cas
    source = " ".join(mots)
    citation = " ".join(mots[i : j + 1])
    pos = data.draw(st.integers(0, len(citation)))
    altere = citation[:pos] + absent[0] + citation[pos:]
    assert not verifie(altere, source)


@settings(max_examples=100, deadline=None)
@given(
    st.lists(_MOT, min_size=1, max_size=10),
    st.text(alphabet=" \t\n\r\u00a0\u202f\u2003", max_size=10),
)
def test_citation_vide_ou_blanche_rejetee(mots, blancs):
    assert not verifie(blancs, " ".join(mots))
