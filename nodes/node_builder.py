"""Bind the workflow nodes to Groq and the local MCP client."""

from llm.llm_provider import create_groq_client
from nodes.action_handler import handle_action
from nodes.intent_classifier import classify_intent
from nodes.question_responder import respond_to_question
from nodes.scope_refusal import refuse_out_of_scope


def build_nodes(tools, settings, llm_factory=None):
    def client(state):
        if llm_factory is not None:
            return llm_factory()
        return create_groq_client(settings, model_override=state.get("model"))

    return {
        "classer": lambda state: classify_intent(state, client(state)),
        "question": lambda state: respond_to_question(state, client(state), tools.mcp),
        "action": lambda state: handle_action(state, client(state), tools.mcp),
        "hors": lambda state: refuse_out_of_scope(state, client(state)),
    }

