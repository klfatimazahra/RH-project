"""Node Builder (Factory Pattern) wiring workflow nodes via dependency injection."""

from __future__ import annotations

from typing import Any, Callable

from config import Settings
from llm.llm_provider import GroqClient, create_groq_client
from nodes.action_handler import create_action_node
from nodes.intent_classifier import classify_intent
from nodes.question_responder import create_question_node
from nodes.scope_refusal import refuse_out_of_scope
from nodes.response_schema import normalize_response
from tools.tool_registry import ToolBundle
import json
from prompts.prompt_templates import build_agent_system_prompt

NodeCallable = Callable[[dict[str, Any]], dict[str, Any]]

def _agent_node(tools: ToolBundle, get_groq_client: Callable[..., GroqClient], route: str) -> NodeCallable:
    def handle(state: dict[str, Any]) -> dict[str, Any]:
        client = get_groq_client()
        history = state.get("history") or []
        system = build_agent_system_prompt() + " Ne modifie jamais la base sauf pour créer un brouillon ou confirmer/annuler explicitement une demande."
        messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": f"Employé: {state.get('emp','E01')}\nDemande: {state.get('q','')}"}]
        result = client.run_agent_with_tools(messages, tools.mcp_client.list_tools(), lambda name, args: tools.mcp_client.call_tool(name, args))
        draft = result.get("draft") if isinstance(result, dict) else None
        normalized = normalize_response(result, fallback_intention=route, fallback_section=state.get("n", 0))
        normalized["intention"] = route
        normalized["mode"] = f"Groq · {client.model}"
        if isinstance(draft, dict) and draft.get("token"):
            label = str(draft.get("label", "demande RH"))
            start = str(draft.get("start_date", "")); end = str(draft.get("end_date", ""))
            days = draft.get("working_days", "")
            period = start if start == end else f"{start} au {end}"
            normalized["reponse"] = f"Brouillon créé pour {label}, du {period}, soit {days} jour(s) ouvré(s). Cliquez sur Confirmer ou Annuler."
            normalized["draft"] = draft
            normalized["pending_draft"] = draft
            normalized["token"] = draft["token"]
        return {**state, **normalized}
    return handle


def build_nodes(
    tools: ToolBundle,
    settings: Settings,
    llm_factory: Callable[..., GroqClient] | None = None,
) -> dict[str, NodeCallable]:
    """Construct all LangGraph nodes with injected tools, settings, and Groq factory."""
    get_groq_client = llm_factory or (
        lambda model_override=None: create_groq_client(
            settings=settings, model_override=model_override
        )
    )

    return {
        "classer": classify_intent,
        "question": _agent_node(tools, get_groq_client, "question"),
        "action": _agent_node(tools, get_groq_client, "action"),
        "hors": lambda state: _agent_node(tools, get_groq_client, "hors")({**state, "q": "Réponds poliment en indiquant que cette demande est hors périmètre RH, sans inventer de politique."}),
    }
