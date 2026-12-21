"""Out-of-scope refusal node for non-HR queries."""

from __future__ import annotations

from typing import Any

from nodes.response_schema import REFUSAL_MESSAGE, format_answer


def refuse_out_of_scope(state: dict[str, Any]) -> dict[str, Any]:
    """Return a polite refusal listing the supported HR topics."""
    return format_answer(state, REFUSAL_MESSAGE, None, 1.0)
