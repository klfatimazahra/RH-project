"""Benchmark case loader and deterministic scoring function."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from config import CASES_PATH
from nodes.response_schema import REFUSAL_MESSAGE


def load_eval_cases(path: Path = CASES_PATH) -> list[dict[str, str]]:
    """Load evaluation cases from data/cas.csv (semicolon-delimited)."""
    if not path.exists():
        raise FileNotFoundError(f"Evaluation cases file not found: {path}")
    with path.open(encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle, delimiter=";"))


def score_output(output: dict[str, Any], case: dict[str, str]) -> list[bool]:
    """Return [intent_match, section_match, refusal_match, expected_excerpt_match]."""
    return [
        output.get("intention") == case["intention"],
        str(output.get("section_citee") or "") == case["section"],
        (output.get("reponse") == REFUSAL_MESSAGE) == (case["intention"] == "hors"),
        case["attendu"] in str(output.get("reponse", "")),
    ]
