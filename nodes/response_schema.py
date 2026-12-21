"""Shared response schema, standard user messages, and formatting helper for nodes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

UNKNOWN_MESSAGE = "Cette information ne figure pas dans la politique."
REFUSAL_MESSAGE = (
    "Désolé, je peux uniquement vous renseigner sur les congés, le télétravail, "
    "les frais et le suivi RH."
)


class HRResponse(BaseModel):
    """Structured output returned by every HR workflow node."""

    reponse: str
    section_citee: int | None
    confiance: float = Field(ge=0.0, le=1.0)


def format_answer(
    state: dict[str, Any],
    message: str,
    section: int | None = None,
    confidence: float = 1.0,
    **extra: Any,
) -> dict[str, Any]:
    """Validate and package a node response dict matching the API and UI contract."""
    validated = HRResponse(
        reponse=message,
        section_citee=section,
        confiance=confidence,
    ).model_dump()
    return {"intention": state.get("route", "question"), **validated, **extra}
