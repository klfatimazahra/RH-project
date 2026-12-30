"""Calibrated LLM-as-a-judge (policy_faithfulness) and 5-example calibration runner."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import BASE_DIR, load_settings
from console_logger import log_event
from evaluation.store import get_results_dir, save_calibration
from llm.llm_provider import GroqClient, create_groq_client
from tools.policy_retriever import load_policy, retrieve_passages

CALIBRATION_FILE: Path = BASE_DIR / "evaluation" / "calibration_5.json"


def _build_faithfulness_prompt(question: str, policy_context: str, answer: str) -> tuple[str, str]:
    system = (
        "Tu es un évaluateur strict de fidélité à la politique RH.\n"
        "Vérifie si la réponse est entièrement fidèle au contexte fourni :\n"
        "- Pénalise (score 0) tout chiffre, délai ou règle inventé, toute condition obligatoire omise, "
        "ou toute réponse à une question hors périmètre.\n"
        "- Récompense (score 1) toute reformulation fidèle, tout refus poli hors périmètre conforme, "
        "et toute reconnaissance honnête d'absence d'information.\n"
        'Retourne UNIQUEMENT un objet JSON : {"score": 0 ou 1, "reason": "explication courte en français"}.'
    )
    user = (
        f"Contexte politique RH :\n{policy_context}\n\n"
        f"Question : {question}\n"
        f"Réponse évaluée : {answer}"
    )
    return system, user


def evaluate_faithfulness(
    client: GroqClient,
    question: str,
    policy_context: str,
    answer: str,
) -> dict[str, Any]:
    """Run the faithfulness judge on a single (question, context, answer) tuple."""
    system, user = _build_faithfulness_prompt(question, policy_context, answer)
    raw = client.generate_json(system, user)
    score = 1 if int(raw.get("score", 0)) == 1 else 0
    reason = str(raw.get("reason", "")).strip() or "Aucune justification fournie."
    return {"key": "policy_faithfulness", "score": score, "comment": reason}


def build_context_for_case(question: str, section: str, policy_sections: list[str]) -> str:
    """Build the ground-truth policy context for judging a 25-question dataset item."""
    if "solde" in question.lower():
        return "Solde initial E01 : 12 jours ouvrés."
    if not section:
        return "Question hors périmètre : doit recevoir un refus poli."
    sec_idx = int(section)
    if 0 < sec_idx < len(policy_sections):
        return policy_sections[sec_idx]
    return " ".join(text for _, text in retrieve_passages(question, policy_sections, top_k=2))


def run_calibration(judge_model: str | None = None) -> dict[str, Any]:
    """Run the fixed 5-example calibration against JUDGE_MODEL and persist the result."""
    settings = load_settings()
    model_id = (judge_model or settings.judge_model).strip()
    client = create_groq_client(settings=settings, model_override=model_id)

    examples = json.loads(CALIBRATION_FILE.read_text(encoding="utf-8"))
    log_event("CALIBRATION", f"Démarrage ({len(examples)} exemples fixes) | juge={model_id}")
    results: list[dict[str, Any]] = []
    matches = 0

    for idx, item in enumerate(examples, 1):
        verdict = evaluate_faithfulness(
            client,
            question=item["question"],
            policy_context=item["policy_context"],
            answer=item["answer"],
        )
        judge_score = int(verdict["score"])
        human_label = int(item["human_label"])
        is_match = judge_score == human_label
        if is_match:
            matches += 1
        status_icon = "✅ ACCORD" if is_match else "❌ DÉSACCORD"
        log_event(
            "CALIBRATION",
            f"[{idx}/{len(examples)}] type={item['case_type']} | humain={human_label} | "
            f"juge={judge_score} | {status_icon} | raison=\"{verdict['comment']}\"",
        )
        results.append(
            {
                "id": item["id"],
                "case_type": item["case_type"],
                "question": item["question"],
                "human_label": human_label,
                "human_reason": item["human_reason"],
                "judge_score": judge_score,
                "judge_reason": verdict["comment"],
                "match": is_match,
            }
        )

    payload = {
        "judge_model": model_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "matches": matches,
        "total": len(examples),
        "agreement_pct": round(100 * matches / max(1, len(examples)), 1),
        "examples": results,
    }
    if not save_calibration(payload):
        raise RuntimeError("Impossible de sauvegarder la calibration.")
    log_event(
        "CALIBRATION",
        f"Terminée : score={matches}/{len(examples)} ({payload['agreement_pct']}%) | "
        f"sauvegardé dans {get_results_dir() / 'latest_calibration.json'}",
    )
    return payload
