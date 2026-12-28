"""Tool Registry (Factory Pattern) that constructs and registers HR tools cleanly."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from config import BALANCES_PATH, HOLIDAYS_PATH, POLICY_PATH
from tools.hr_requests import HRRequestStore
from tools.leave_balance import get_leave_balance
from tools.policy_retriever import load_policy, retrieve_passages, section_sentences
from tools.work_calendar import load_holidays, validate_request_rules, working_days
from tools.mcp_client import MCPClient


@dataclass(frozen=True)
class ToolBundle:
    """Typed container holding all initialized tools injected into workflow nodes."""

    policy_text: str
    policy_sections: list[str]
    holidays: dict[Any, str]
    request_store: HRRequestStore
    get_leave_balance: Callable[[str], int]
    retrieve_passages: Callable[[str, int], list[tuple[int, str]]]
    section_sentences: Callable[[int], list[tuple[int, str]]]
    working_days: Callable[[Any, Any], list[Any]]
    validate_request_rules: Callable[..., None]
    mcp_client: MCPClient | None = None


def _build_leave_balance_tool() -> Callable[[str], int]:
    """Create the leave-balance lookup tool bound to the configured CSV path."""
    return lambda employee_id: get_leave_balance(employee_id, BALANCES_PATH)


def _build_policy_retriever_tool(sections: list[str]) -> Callable[[str, int], list[tuple[int, str]]]:
    """Create the BM25 passage-retrieval tool bound to loaded policy sections."""
    return lambda query, top_k=2: retrieve_passages(query, sections, top_k=top_k)


def _build_section_sentences_tool(sections: list[str]) -> Callable[[int], list[tuple[int, str]]]:
    """Create the helper returning all sentences from a given policy section."""
    return lambda section_num: section_sentences(sections, section_num)


def _build_calendar_tools(holidays: dict[Any, str]) -> dict[str, Callable[..., Any]]:
    """Create calendar calculation and validation tools bound to loaded holidays."""
    return {
        "working_days": lambda start, end: working_days(start, end, holidays),
        "validate_request_rules": lambda conn, emp, kind, a, b, now=None: validate_request_rules(
            conn, emp, kind, a, b, holidays, now=now
        ),
    }


def create_tool(name: str, **context: Any) -> Any:
    """Factory function instantiating a single tool by registry name."""
    if name == "leave_balance":
        return _build_leave_balance_tool()
    if name == "request_store":
        return HRRequestStore(draft_ttl_seconds=context.get("draft_ttl_seconds", 600))
    if name == "policy_retriever":
        _, sections = context.get("policy") or load_policy(POLICY_PATH)
        return _build_policy_retriever_tool(sections)
    if name == "section_sentences":
        _, sections = context.get("policy") or load_policy(POLICY_PATH)
        return _build_section_sentences_tool(sections)
    if name == "calendar":
        holidays = context.get("holidays") or load_holidays(HOLIDAYS_PATH)
        return _build_calendar_tools(holidays)
    raise ValueError(
        f"Unknown tool name {name!r}. "
        "Available: leave_balance, request_store, policy_retriever, section_sentences, calendar."
    )


def create_all_tools(draft_ttl_seconds: int = 600) -> ToolBundle:
    """Factory function building all HR tools once with shared loaded data."""
    policy_text, policy_sections = load_policy(POLICY_PATH)
    holidays = load_holidays(HOLIDAYS_PATH)
    calendar_tools = create_tool("calendar", holidays=holidays)

    return ToolBundle(
        policy_text=policy_text,
        policy_sections=policy_sections,
        holidays=holidays,
        request_store=create_tool("request_store", draft_ttl_seconds=draft_ttl_seconds),
        get_leave_balance=create_tool("leave_balance"),
        retrieve_passages=create_tool("policy_retriever", policy=(policy_text, policy_sections)),
        section_sentences=create_tool("section_sentences", policy=(policy_text, policy_sections)),
        working_days=calendar_tools["working_days"],
        validate_request_rules=calendar_tools["validate_request_rules"],
        mcp_client=MCPClient(),
    )
