"""Node Builder (Factory Pattern) wiring workflow nodes via dependency injection."""

from __future__ import annotations

from typing import Any, Callable

from config import Settings
from llm.llm_provider import GroqClient, create_groq_client
from nodes.action_handler import create_action_node
from nodes.intent_classifier import classify_intent
from nodes.question_responder import create_question_node
from nodes.scope_refusal import refuse_out_of_scope
from tools.tool_registry import ToolBundle

NodeCallable = Callable[[dict[str, Any]], dict[str, Any]]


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
        "question": create_question_node(
            tools=tools,
            get_groq_client=get_groq_client,
            default_version=settings.prompt_version,
        ),
        "action": create_action_node(tools=tools, get_groq_client=get_groq_client),
        "hors": refuse_out_of_scope,
    }
