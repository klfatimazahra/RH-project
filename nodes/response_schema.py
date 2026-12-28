"""Shared response schema, standard user messages, and formatting helper for nodes."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

UNKNOWN_MESSAGE = "Cette information ne figure pas dans la politique."
REFUSAL_MESSAGE = (
    "Désolé, je peux uniquement vous renseigner sur les congés, le télétravail, "
    "les frais et le suivi RH."
)


class HRResponse(BaseModel):
    """Structured output returned by every HR workflow node."""

    reponse: str = Field(min_length=1)
    section_citee: int = Field(ge=0, le=4)
    confiance: float = Field(ge=0.0, le=1.0)
    intention: Literal["question", "action", "hors"] = "question"
    mode: str = "Groq"


def format_answer(
    state: dict[str, Any],
    message: str,
    section: int | None = None,
    confidence: float = 1.0,
    **extra: Any,
) -> dict[str, Any]:
    """Validate and package a node response dict matching the API and UI contract."""
    route = state.get("route", "question")
    if route not in {"question", "action", "hors"}: route = "question"
    safe_section = section if isinstance(section, int) and 0 <= section <= 4 else 0
    validated = HRResponse(
        reponse=message,
        section_citee=safe_section,
        confiance=max(0.0, min(1.0, float(confidence))),
        intention=route,
        mode=str(extra.pop("mode", "Groq")),
    ).model_dump()
    return {**validated, **extra}


def normalize_response(value: dict[str, Any] | None, *, fallback_intention: str = "question", fallback_section: int = 0) -> dict[str, Any]:
    """Normalize arbitrary model output to the public chat JSON contract."""
    value = value if isinstance(value, dict) else {}
    intention = value.get("intention")
    if intention not in {"question", "action", "hors"}: intention = fallback_intention if fallback_intention in {"question", "action", "hors"} else "question"
    text = value.get("reponse", value.get("response", value.get("answer", value.get("message", value.get("text", value.get("reply", ""))))))
    text = str(text or "").replace("**", "").replace("`", "").strip()
    if not text: raise ValueError("LLM response is missing a non-empty reponse field.")
    section = value.get("section_citee", fallback_section)
    if isinstance(section, bool): section = fallback_section
    try: section = int(section)
    except (TypeError, ValueError): section = fallback_section
    if not 0 <= section <= 4: section = fallback_section if 0 <= fallback_section <= 4 else 0
    if intention == "hors": section = 0
    try: confidence = float(str(value.get("confiance", 0.8)).replace(",", "."))
    except (TypeError, ValueError): confidence = 0.0
    return {"intention": intention, "reponse": text, "section_citee": section, "confiance": max(0.0, min(1.0, confidence)), "mode": str(value.get("mode", "Groq"))}
