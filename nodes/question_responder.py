"""Policy Q&A node supporting balance lookup, Groq (RAG / Direct), and rule fallback."""

from __future__ import annotations

import re
from typing import Any, Callable

from llm.llm_provider import GroqClient
from nodes.response_schema import HRResponse, UNKNOWN_MESSAGE, format_answer
from prompts.prompt_templates import (
    build_passage_selection_prompt,
    build_policy_qa_prompt,
)
from tools.tool_registry import ToolBundle


def _rule_based_answer(state: dict[str, Any], tools: ToolBundle) -> dict[str, Any]:
    """Deterministic regex lookup used as fallback or offline rules-only mode."""
    query = state["text"]
    section_num = state["n"]
    if not 0 < section_num < len(tools.policy_sections):
        return format_answer(state, UNKNOWN_MESSAGE, None, 0.0)

    rules: list[tuple[str, str]] = [
        ("31 mars|jusqu|expiration", "Les jours reportés"),
        ("report", "Le report"),
        ("vendredi|actualis", "Les RH"),
        (
            "delai|avance|avant|prevenir",
            "La demande"
            if section_num == 1
            else "Le salarié demande"
            if section_num == 2
            else "Les notes",
        ),
        ("horaire|joignable", "Il reste"),
        ("etranger", "Le travail"),
        ("cumul", "Les jours inutilisés"),
        ("alcool", "Les boissons"),
        ("repas", "Le plafond des repas"),
        ("hotel", "Le plafond hôtelier"),
        ("train", "Le train"),
        ("justificatif", "Chaque dépense"),
        ("depos", "Les notes"),
        ("rembours", "Le remboursement"),
        ("corriger", "Pour corriger"),
        ("suivi", "La confirmation"),
        ("combien|droit|limite|maximum|par semaine", "Le droit" if section_num == 1 else "Le télétravail"),
    ]
    section_text = tools.policy_sections[section_num]
    for pattern, sentence_start in rules:
        if re.search(pattern, query):
            match = re.search(re.escape(sentence_start) + r"[^.]*\.", section_text)
            if match:
                return format_answer(state, match.group(0), section_num, 1.0)
    return format_answer(state, UNKNOWN_MESSAGE, None, 0.0)


def _select_passage(
    client: GroqClient,
    question: str,
    passages: list[tuple[int, str]],
    version: int,
) -> tuple[int, str] | None:
    """Ask Groq to choose the single passage answering `question`."""
    if not passages:
        return None
    lettered = {chr(65 + idx): item for idx, item in enumerate(passages)}
    prompt = build_passage_selection_prompt(question, lettered, version=version)
    choice = client.choose_option(prompt, list(lettered.keys()) + ["X"])
    return lettered.get(choice)


def create_question_node(
    tools: ToolBundle,
    get_groq_client: Callable[[], GroqClient],
    default_version: int = 2,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Build the policy Q&A node with injected tools and Groq client factory."""

    def handle_question(state: dict[str, Any]) -> dict[str, Any]:
        query = state["text"]
        section_num = state["n"]

        # Deterministic shortcut for personal leave balance questions.
        if section_num == 1 and re.search(r"solde|reste|disponible", query):
            balance = state["balance"] if "balance" in state else tools.get_leave_balance("E01")
            return format_answer(state, f"Votre solde est de {balance} jours.", 1, 1.0)

        # Offline / rules-only mode when use_llm is False.
        if not state.get("use_llm", False):
            return _rule_based_answer(state, tools)

        version = int(state.get("version") or default_version)
        model_override = state.get("model") or None
        try:
            client = get_groq_client(model_override)
        except TypeError:
            client = get_groq_client()

        if state.get("rag", False):
            docs = tools.retrieve_passages(state["q"], 2)
            selected = _select_passage(client, state["q"], docs, version)
            raw_answer = selected[1] if selected else UNKNOWN_MESSAGE
            rule_result = _rule_based_answer(state, tools)
            corrected = (
                rule_result["section_citee"] is not None
                and rule_result["reponse"] != raw_answer
            )
            if corrected:
                result = rule_result
            elif selected:
                result = format_answer(state, raw_answer, selected[0], 0.8)
            else:
                result = format_answer(state, UNKNOWN_MESSAGE, None, 0.0)
            result.update(
                brut=raw_answer,
                section_brute=selected[0] if selected else None,
                correction=corrected,
                rag=True,
                passages=docs,
            )
            return result

        # Direct mode: send full policy and verify exact quote + section number.
        system_prompt = build_policy_qa_prompt(tools.policy_text, version=version)
        parsed = HRResponse(**client.generate_json(system_prompt, state["q"]))
        if (
            parsed.section_citee == section_num
            and parsed.reponse.strip()
            and 0 < section_num < len(tools.policy_sections)
            and parsed.reponse in tools.policy_sections[section_num]
        ):
            return format_answer(state, parsed.reponse, section_num, parsed.confiance)

        # Fall back to deterministic rule lookup when citation check does not match.
        return _rule_based_answer(state, tools)

    return handle_question
