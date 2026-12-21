"""Action node that extracts flexible dates, validates them, and creates confirmation drafts."""

from __future__ import annotations

from typing import Any, Callable

from llm.llm_provider import GroqClient
from nodes.response_schema import format_answer
from tools.date_extractor import extract_hr_request, format_french_date
from tools.tool_registry import ToolBundle

_ERROR_MESSAGES: dict[str, str] = {
    "missing": "Pour quelles dates souhaitez-vous créer cette demande ?",
    "invalid": "Une des dates indiquées n'existe pas dans le calendrier. Pouvez-vous vérifier ?",
    "reversed": "La date de fin est antérieure à la date de début. Pouvez-vous vérifier l'ordre des dates ?",
}


def create_action_node(
    tools: ToolBundle,
    get_groq_client: Callable[[], GroqClient] | None = None,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Build the HR action node with injected tools and optional Groq date extractor."""

    def handle_action(state: dict[str, Any]) -> dict[str, Any]:
        section_num = state["n"]
        if section_num > 2:
            return format_answer(
                state,
                "Veuillez utiliser le portail ou contacter les RH.",
                4,
                1.0,
            )

        extracted = extract_hr_request(
            str(state.get("q", "")),
            section_num=section_num,
            use_llm=bool(state.get("use_llm", False)),
            get_groq_client=get_groq_client,
        )

        if extracted.erreur or not extracted.date_debut or not extracted.date_fin:
            msg = _ERROR_MESSAGES.get(extracted.erreur or "missing", _ERROR_MESSAGES["missing"])
            return format_answer(state, msg, None, 0.0)

        label = tools.policy_sections[section_num].splitlines()[0][3:]
        token = tools.request_store.create_draft(label, extracted.date_debut, extracted.date_fin)
        start_fr = format_french_date(extracted.date_debut)
        end_fr = format_french_date(extracted.date_fin)
        period = start_fr if start_fr == end_fr else f"{start_fr} au {end_fr}"
        return format_answer(
            state,
            f"Confirmer la demande « {label} » du {period} ?",
            section_num,
            1.0,
            token=token,
        )

    return handle_action
