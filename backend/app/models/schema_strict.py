"""Schéma JSON compatible avec le décodage contraint « strict » de Mistral.

Constat (run réel du seed) : le schéma Pydantic brut (``$defs``/``$ref``, ``default``, champs
optionnels absents de ``required``) fait échouer le décodage contraint de Mistral
(``finish_reason="error"``, JSON tronqué) ou produit des listes vides (``experiences: []``).
Le schéma aplati ci-dessous (références inlinées, sans ``default``/``title``, toutes les
propriétés requises, ``additionalProperties: false``) donne des réponses complètes.

Le mixin remplace ``model_json_schema`` ; les classes restent passées telles quelles au
LLMClient (qui les utilise aussi pour valider la réponse).
"""

from __future__ import annotations

import copy
from typing import Any

from pydantic import BaseModel

_CLES_RETIREES = ("default", "title")


def aplatir(schema: dict[str, Any]) -> dict[str, Any]:
    schema = copy.deepcopy(schema)
    defs = schema.pop("$defs", {})

    def fix(n: Any) -> Any:
        if isinstance(n, dict):
            if "$ref" in n:
                return fix(defs[n["$ref"].split("/")[-1]])
            n = {k: fix(v) for k, v in n.items() if k not in _CLES_RETIREES}
            if n.get("type") == "object" and "properties" in n:
                n["required"] = list(n["properties"])
                n["additionalProperties"] = False
            return n
        if isinstance(n, list):
            return [fix(x) for x in n]
        return n

    return fix(schema)


class SchemaStrictMixin(BaseModel):
    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> dict[str, Any]:  # type: ignore[override]
        return aplatir(super().model_json_schema(*args, **kwargs))
