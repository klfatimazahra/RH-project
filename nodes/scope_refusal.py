"""Generate a contextual out-of-scope reply with Groq."""

from nodes.response_schema import format_answer, parse_content
from prompts.prompt_templates import REFUSAL_PROMPT


def refuse_out_of_scope(state, client):
    data = client.generate_json(REFUSAL_PROMPT, state["text"], history=state.get("history"))
    answer = parse_content(data)
    return format_answer(state, answer.reponse, None, answer.confiance,
                                      mode=f"Groq · {client.model}")

