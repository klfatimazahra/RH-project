"""Dedicated Groq intent classifier for the HR workflow."""

from llm.llm_provider import GroqAPIError
from prompts.prompt_templates import CLASSIFIER_PROMPT


def classify_intent(state, client):
    text = str(state["q"]).strip()
    result = client.generate_json(CLASSIFIER_PROMPT, text, history=state.get("history"))
    raw = result.get("n")
    if not (type(raw) is int or isinstance(raw, str) and raw.strip() in {"0", "1", "2", "3", "4"}):
        raise GroqAPIError("Numéro de section invalide dans la classification Groq.")
    n = int(raw)
    route = result.get("route")
    if route not in ("question", "action", "hors") or n not in range(5) or (n == 0) != (route == "hors"):
        raise GroqAPIError("Classification Groq incohérente.")
    return {**state, "n": n, "text": text, "route": route}

