"""LLM-based intent and policy-section classification node for the HR workflow."""

from __future__ import annotations

import unicodedata
from functools import lru_cache
from typing import Any, Literal

from config import load_settings
from llm.llm_provider import GroqClient, create_groq_client
from pydantic import BaseModel, Field

_SYSTEM_PROMPT = """Tu es un routeur pour l'assistant RH d'Atelier Lumen.
Classe le message de l'employé en deux champs :

1. `n` (numéro de section de la politique RH, entier de 0 à 4) :
   - 1 : Congés payés (droit annuel, solde, compteur, report, préavis 10 jours ouvrés, vacances)
   - 2 : Télétravail (distanciel, max 2 jours/semaine, préavis 48h, horaires joignables, étranger, matériel)
   - 3 : Notes de frais (remboursement, repas 22 €, hôtel 110 €, train 2nde classe, justificatifs, alcool)
   - 4 : Suivi des demandes (référence de suivi, validation responsable, corriger une période déjà transmise)
   - 0 : Hors périmètre (tout sujet sans lien avec ces 4 sections RH)

2. `route` :
   - "hors" : sujet hors périmètre RH (n doit être 0).
   - "action" : l'employé demande concrètement de poser, créer, déposer, soumettre ou enregistrer une demande RH (avec ou sans dates explicites).
   - "question" : demande d'information, règle, plafond, délai, consultation de solde, procédure ("comment", "combien", "quel"), ou phrase avec une négation ("je ne veux pas poser...").

Si `n` vaut 0, `route` doit être "hors". Une demande d'action dont le type est implicite est classée dans la section RH la plus probable.

Réponds uniquement avec un objet JSON valide contenant exactement ces deux clés :
{"n": 1, "route": "question"}
"""


class IntentClassification(BaseModel):
    """Structured router output aligned with the existing LangGraph state contract."""

    n: Literal[0, 1, 2, 3, 4] = Field(
        description="Numéro de section de la politique (1 à 4), ou 0 si hors périmètre."
    )
    route: Literal["question", "action", "hors"] = Field(
        description="Branche de routage : question, action ou hors."
    )


@lru_cache(maxsize=1)
def _get_router() -> GroqClient:
    """Lazily initialize the custom Groq client (avoids import-time errors in tests)."""
    settings = load_settings()
    return create_groq_client(settings=settings)


def classify_intent(state: dict[str, Any]) -> dict[str, Any]:
    """Normalize the user message, classify the policy section (0-4), and route via Groq."""
    raw_query = str(state.get("q", ""))
    normalized = (
        unicodedata.normalize("NFKD", raw_query.lower())
        .encode("ascii", "ignore")
        .decode()
    )

    raw_result = _get_router().generate_json(_SYSTEM_PROMPT, raw_query, history=state.get("history"))
    if isinstance(raw_result, str):
        result = IntentClassification.model_validate_json(raw_result)
    else:
        result = IntentClassification.model_validate(raw_result)

    section_num = int(result.n)
    route = result.route
    # Enforce invariant so downstream nodes never get mismatched n / route.
    if section_num == 0 or route == "hors":
        section_num = 0
        route = "hors"

    return {**state, "n": section_num, "text": normalized, "route": route}
