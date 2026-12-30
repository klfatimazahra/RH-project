"""Use the shared Groq agent on the action branch."""

from nodes.question_responder import respond_to_question


def handle_action(state, client, mcp):
    return respond_to_question(state, client, mcp)

