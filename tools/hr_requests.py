"""In-memory HR request ticket and pending confirmation draft store."""

from __future__ import annotations

import secrets
import time
from typing import Any


class HRRequestStore:
    """Manages temporary confirmation tokens and submitted HR tickets for the API mode."""

    def __init__(self, draft_ttl_seconds: int = 600) -> None:
        self.draft_ttl_seconds = draft_ttl_seconds
        self.pending: dict[str, tuple[float, str, str, str]] = {}
        self.tickets: dict[str, tuple[str, str, str]] = {}

    def create_draft(self, request_type: str, start_date: str, end_date: str) -> str:
        """Create a short-lived confirmation token for a proposed HR request."""
        token = secrets.token_urlsafe()
        self.pending[token] = (
            time.time() + self.draft_ttl_seconds,
            request_type,
            start_date,
            end_date,
        )
        return token

    def create_ticket(self, request_type: str, start_date: str, end_date: str) -> str:
        """Persist a confirmed HR request in memory and return its reference code."""
        ref = secrets.token_hex(6)
        self.tickets[ref] = (request_type, start_date, end_date)
        return ref

    def pop_draft(self, token: str) -> tuple[float, str, str, str] | None:
        """Remove and return a pending draft tuple, or None if missing."""
        return self.pending.pop(token, None)

    def resolve_draft(self, token: str, confirmed: bool) -> dict[str, Any]:
        """Confirm or cancel a pending draft; raises ValueError if expired or invalid."""
        draft = self.pending.pop(token, None)
        if not draft or draft[0] < time.time():
            raise ValueError("Confirmation token is expired or invalid.")
        _, request_type, start_date, end_date = draft
        if confirmed:
            ref = self.create_ticket(request_type, start_date, end_date)
            return {
                "message": f"Demande enregistrée sous la référence {ref}",
                "reference": ref,
                "confirmed": True,
            }
        return {"message": "Demande annulée.", "reference": None, "confirmed": False}
