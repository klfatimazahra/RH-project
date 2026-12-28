"""Out-of-scope refusal node for non-HR queries."""

from __future__ import annotations

from typing import Any

from nodes.response_schema import REFUSAL_MESSAGE, format_answer, normalize_response
from llm.llm_provider import create_groq_client


def refuse_out_of_scope(state: dict[str, Any]) -> dict[str, Any]:
    """Return a polite refusal listing the supported HR topics."""
    result = create_groq_client().generate_json(
        "Tu réponds en français. Refuse poliment les demandes hors périmètre RH sans inventer de règle. Retourne reponse, section_citee et confiance.",
        str(state.get("q", "")), history=state.get("history"),
    )
    normalized = normalize_response({**result, "intention": "hors", "section_citee": 0}, fallback_intention="hors", fallback_section=0)
    return {**state, **normalized}
