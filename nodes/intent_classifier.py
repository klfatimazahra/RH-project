"""Intent and policy-section classification node for the HR workflow."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

# Regex keywords mapped to policy section numbers (1..4).
_SECTION_PATTERNS: tuple[tuple[int, str], ...] = (
    (1, r"conge|solde|report|vacances|compteur"),
    (2, r"teletravail|distanciel"),
    (3, r"frais|repas|hotel|rembours|train|justificatif|alcool"),
    (4, r"suivi|corriger une demande"),
)

# Verbs or date-bearing request phrases indicating an actionable HR request.
_ACTION_PATTERN = re.compile(
    r"\b(pose|poser|cree|creer|depose|soumet|reserve|je demande|demande de|je veux prendre|enregistre)\b"
)
_DATE_HINT_PATTERN = re.compile(
    r"\b(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/.\-]\d{1,2}|demain|apres-demain|"
    r"(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre))\b"
)
_NEGATION_OR_HOWTO = re.compile(r"comment|\bne |\bpas |\bquel|\bquelle|\bcombien|\bquand")


def classify_intent(state: dict[str, Any]) -> dict[str, Any]:
    """Normalize the user message, detect the policy section (0-4), and route the request."""
    raw_query = str(state.get("q", ""))
    normalized = (
        unicodedata.normalize("NFKD", raw_query.lower())
        .encode("ascii", "ignore")
        .decode()
    )
    section_num = next(
        (idx for idx, pattern in _SECTION_PATTERNS if re.search(pattern, normalized)),
        0,
    )
    has_action_verb = bool(_ACTION_PATTERN.search(normalized))
    has_date_hint = bool(_DATE_HINT_PATTERN.search(normalized))
    if not section_num and has_action_verb:
        section_num = 1
    is_action = (has_action_verb or (section_num in (1, 2) and has_date_hint)) and not bool(
        _NEGATION_OR_HOWTO.search(normalized)
    )
    route = "hors" if not section_num else "action" if is_action else "question"
    return {**state, "n": section_num, "text": normalized, "route": route}
