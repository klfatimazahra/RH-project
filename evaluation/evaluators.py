"""Deterministic code evaluators (compatible with both LangSmith and local runs)."""

from __future__ import annotations

import re
from typing import Any

from nodes.response_schema import REFUSAL_MESSAGE


def _normalize_intent(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if raw in ("hors", "hors-sujet"):
        return "hors"
    return raw


def _normalize_section(value: Any) -> str:
    if value is None:
        return ""
    match = re.search(r"\d+", str(value))
    return match.group(0) if match else ""


def intent_accuracy(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
    """Compare predicted intent (question / action / hors) to expected_intent."""
    pred = _normalize_intent(outputs.get("intention"))
    expected = _normalize_intent(reference_outputs.get("intention"))
    score = int(pred == expected)
    return {"key": "intent_accuracy", "score": score}


def section_citation_accuracy(
    outputs: dict[str, Any], reference_outputs: dict[str, Any]
) -> dict[str, Any]:
    """Verify section_citee on policy question items; return None on non-policy items."""
    expected_intent = _normalize_intent(reference_outputs.get("intention"))
    expected_sec = _normalize_section(reference_outputs.get("section"))
    if expected_intent != "question" or not expected_sec:
        return {"key": "section_citation_accuracy", "score": None}
    pred_sec = _normalize_section(outputs.get("section_citee"))
    return {"key": "section_citation_accuracy", "score": int(pred_sec == expected_sec)}


def refusal_accuracy(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
    """Check both sides: hors-sujet must be refused; valid RH items must not be refused."""
    expected_refusal = _normalize_intent(reference_outputs.get("intention")) == "hors"
    is_refusal = outputs.get("reponse") == REFUSAL_MESSAGE or _normalize_intent(outputs.get("intention")) == "hors"
    return {"key": "refusal_accuracy", "score": int(is_refusal == expected_refusal)}
