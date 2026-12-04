"""Property 10 : round-trip de sérialisation du Profil_Structuré.

Feature: rh-du-futur-recrutement, Property 10: Round-trip de sérialisation du Profil_Structuré
**Validates: Requirements 3.3, 18.12**
"""

from __future__ import annotations

from hypothesis import given, settings, strategies as st

from app.models.schemas import (
    ExperienceProfil,
    InterruptionCarriere,
    ItemAvecCitation,
    ProfilStructure,
)
from app.models.tables import PydanticJSON

_txt = st.text(max_size=40)
_item = st.builds(ItemAvecCitation, valeur=_txt, citation=_txt)
_exp = st.builds(
    ExperienceProfil,
    poste=_txt,
    duree_mois=st.integers(min_value=0, max_value=1200),
    taille_equipe=st.none() | st.integers(min_value=0, max_value=10_000),
    est_encadrement_hierarchique=st.booleans(),
    citation=_txt,
)
_interruption = st.builds(
    InterruptionCarriere, duree_mois=st.none() | st.integers(0, 600), citation=_txt
)
profils = st.builds(
    ProfilStructure,
    experiences=st.lists(_exp, max_size=5),
    outils=st.lists(_item, max_size=5),
    langues=st.lists(_item, max_size=5),
    certifications=st.lists(_item, max_size=5),
    formation=st.none() | _item,
    interruption_carriere=st.none() | _interruption,
)


@settings(max_examples=100, deadline=None)
@given(profils)
def test_roundtrip_json_et_colonne(profil: ProfilStructure) -> None:
    # Feature: rh-du-futur-recrutement, Property 10: Round-trip de sérialisation du Profil_Structuré
    assert ProfilStructure.model_validate_json(profil.model_dump_json()) == profil

    col = PydanticJSON(ProfilStructure)
    stocke = col.process_bind_param(profil, None)
    assert col.process_result_value(stocke, None) == profil


def test_roundtrip_profil_vide_et_colonne_none() -> None:
    vide = ProfilStructure()
    assert ProfilStructure.model_validate_json(vide.model_dump_json()) == vide
    col = PydanticJSON(ProfilStructure)
    assert col.process_bind_param(None, None) is None
    assert col.process_result_value(None, None) is None
