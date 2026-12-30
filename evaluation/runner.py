"""2x2 evaluation matrix runner (LangSmith + local fallback) with rate-limit safety."""

from __future__ import annotations

import argparse
import os
import statistics
import time
from datetime import datetime, timezone
from typing import Any, Callable

from config import EVAL_MODELS, load_settings
from console_logger import log_event
from evaluation.eval_cases import load_eval_cases
from evaluation.evaluators import (
    intent_accuracy,
    refusal_accuracy,
    section_citation_accuracy,
)
from evaluation.judge import build_context_for_case, evaluate_faithfulness, run_calibration
from evaluation.store import get_results_dir, load_experiments, save_experiments
from graph.hr_workflow import build_hr_workflow
from llm.llm_provider import create_groq_client
from tools.tool_registry import evaluation_tools

EXPERIMENT_CONFIGS: list[tuple[int, str]] = [
    (version, model)
    for model in EVAL_MODELS
    for version in (1, 2)
]


def _sync_langsmith_dataset(client: Any, dataset_name: str, cases: list[dict[str, str]]) -> str:
    """Idempotently ensure the 25-question dataset exists in LangSmith."""
    for existing in client.list_datasets(dataset_name=dataset_name, limit=5):
        if existing.name == dataset_name:
            return existing.name
    ds = client.create_dataset(dataset_name, description="Assistant RH Sujet 9 (25 questions)")
    for case in cases:
        client.create_example(
            inputs={"question": case["question"]},
            outputs=case,
            dataset_id=ds.id,
        )
    return ds.name


def run_single_experiment(
    version: int,
    model: str,
    *,
    limit: int | None = None,
    delay_seconds: float = 0.4,
) -> dict[str, Any]:
    """Run one (prompt_version, model) experiment with dry-run actions and 429 safety."""
    settings = load_settings()
    judge_client = create_groq_client(settings=settings, model_override=settings.judge_model)

    cases = load_eval_cases()
    if limit is not None and limit > 0:
        cases = cases[:limit]

    langsmith_url: str | None = None
    if settings.langsmith_configured and settings.langsmith_api_key:
        try:
            from langsmith import Client

            os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
            ls_client = Client()
            _sync_langsmith_dataset(ls_client, settings.langsmith_project, load_eval_cases())
        except Exception:
            ls_client = None
    else:
        ls_client = None

    per_question: list[dict[str, Any]] = []
    latencies: list[float] = []

    with evaluation_tools() as tools:
        workflow = build_hr_workflow(tools=tools, settings=settings)
        for q_idx, case in enumerate(cases, 1):
            started = time.perf_counter()
            output = workflow.invoke(
                {
                    "q": case["question"],
                    "model": model,
                    "version": version,
                }
            )
            elapsed_ms = round(1000 * (time.perf_counter() - started), 1)
            latencies.append(elapsed_ms)

            ev_intent = intent_accuracy(output, case)["score"]
            ev_section = section_citation_accuracy(output, case)["score"]
            ev_refusal = refusal_accuracy(output, case)["score"]
            if case["intention"] == "action":
                # An action is judged by its operational response from cas.csv, not by
                # policy citation: a confirmation is not a policy excerpt.
                expected = case["attendu"].casefold()
                actual = str(output.get("reponse", "")).casefold()
                ev_faith = {
                    "score": int(expected in actual),
                    "comment": f"Réponse action conforme à l'attendu CSV : {case['attendu']}",
                }
            else:
                ctx = build_context_for_case(case["question"], case["section"], tools.policy_sections)
                ev_faith = evaluate_faithfulness(judge_client, case["question"], ctx, output.get("reponse", ""))

            i_ok = "✅" if ev_intent else "❌"
            s_ok = "–" if ev_section is None else ("✅" if ev_section else "❌")
            r_ok = "✅" if ev_refusal else "❌"
            f_ok = "✅" if ev_faith["score"] else "❌"
            log_event(
                "EVAL",
                f"v{version}·{model} | Q[{q_idx}/{len(cases)}] "
                f"(intent: attendu={case['intention']}, prédit={output.get('intention')} {i_ok} | "
                f"section: {s_ok} | refus: {r_ok} | fidélité: {ev_faith['score']}/1 {f_ok} | {round(elapsed_ms/1000, 2)}s)",
            )

            per_question.append(
                {
                    "question": case["question"],
                    "expected_intent": case["intention"],
                    "predicted_intent": output.get("intention"),
                    "expected_section": case["section"] or None,
                    "predicted_section": output.get("section_citee"),
                    "answer": output.get("reponse", ""),
                    "ms": elapsed_ms,
                    "intent_ok": ev_intent,
                    "section_ok": ev_section,
                    "refusal_ok": ev_refusal,
                    "faithfulness_ok": ev_faith["score"],
                    "judge_reason": ev_faith["comment"],
                }
            )
            if delay_seconds > 0:
                time.sleep(delay_seconds)

    if ls_client is not None:
        try:
            exp_prefix = f"v{version}-{model.replace('/', '_')}"

            def replay(inputs):
                q = inputs["question"]
                match = next((x for x in per_question if x["question"] == q), None)
                return {"reponse": match["answer"], "intention": match["predicted_intent"], "section_citee": match["predicted_section"]} if match else {}

            ls_res = ls_client.evaluate(
                replay,
                data=settings.langsmith_project,
                experiment_prefix=exp_prefix,
                max_concurrency=1,
            )
            langsmith_url = getattr(ls_res, "experiment_name", None)
        except Exception:
            langsmith_url = None

    sec_items = [x["section_ok"] for x in per_question if x["section_ok"] is not None]
    summary = {
        "config_id": f"v{version}__{model}",
        "version": f"v{version}",
        "model": model,
        "count": len(per_question),
        "intent_pct": round(100 * sum(x["intent_ok"] for x in per_question) / max(1, len(per_question)), 1),
        "section_pct": round(100 * sum(sec_items) / max(1, len(sec_items)), 1) if sec_items else 0.0,
        "refusal_pct": round(100 * sum(x["refusal_ok"] for x in per_question) / max(1, len(per_question)), 1),
        "faithfulness_pct": round(100 * sum(x["faithfulness_ok"] for x in per_question) / max(1, len(per_question)), 1),
        "avg_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "langsmith_experiment": langsmith_url,
        "details": per_question,
    }
    return summary


def run_matrix(
    config_id: str | None = None,
    *,
    limit: int | None = None,
    initial_results: dict[str, Any] | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Run either 1 selected config or all 4 (2 prompts x 2 models) and persist results."""
    existing = initial_results or load_experiments() or {"runs": {}}
    runs: dict[str, Any] = existing.get("runs", {})

    targets = (
        [(int(config_id.split("__")[0][1:]), config_id.split("__")[1])]
        if config_id and "__" in config_id
        else EXPERIMENT_CONFIGS
    )
    settings = load_settings()
    mode_label = "LangSmith" if settings.langsmith_configured else "local"
    log_event("EVAL", f"Démarrage | configs={len(targets)} | limite={limit or 25} questions | mode={mode_label}")
    for c_idx, (version, model) in enumerate(targets, 1):
        log_event("EVAL", f"Config [{c_idx}/{len(targets)}] : prompt=v{version} | modèle={model}")
        result = run_single_experiment(version, model, limit=limit)
        runs[result["config_id"]] = result
        current = {"runs": runs, "updated_at": datetime.now(timezone.utc).isoformat()}
        if not save_experiments(current):
            raise RuntimeError("Impossible de sauvegarder le résultat de l’expérience.")
        if progress_callback is not None:
            progress_callback(current)
        log_event(
            "EVAL",
            f"Config [{c_idx}/{len(targets)}] terminée : intent={result['intent_pct']}% | "
            f"section={result['section_pct']}% | refus={result['refusal_pct']}% | "
            f"fidélité={result['faithfulness_pct']}% | latence={result['avg_ms']}ms",
        )

    log_event("EVAL", f"Terminée | résultats sauvegardés dans {get_results_dir() / 'latest_experiments.json'}")
    return {"runs": runs, "updated_at": datetime.now(timezone.utc).isoformat()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Lumen RH Evaluation Runner")
    sub = parser.add_subparsers(dest="cmd", required=True)

    cal_p = sub.add_parser("calibrate", help="Run 5-example judge calibration")
    cal_p.add_argument("--judge", default=None, help="Override JUDGE_MODEL")

    run_p = sub.add_parser("run", help="Run 2x2 evaluation matrix")
    run_p.add_argument("--config", default=None, help="Single config_id e.g. v1__openai/gpt-oss-20b")
    run_p.add_argument("--limit", type=int, default=None, help="Smoke-test question limit (e.g. 3)")

    args = parser.parse_args()
    if args.cmd == "calibrate":
        out = run_calibration(judge_model=args.judge)
        print(f"Calibration ({out['judge_model']}): {out['matches']}/{out['total']} ({out['agreement_pct']}%)")
    else:
        out = run_matrix(config_id=args.config, limit=args.limit)
        for cid, summary in out["runs"].items():
            print(f"{cid}: intent={summary['intent_pct']}% sec={summary['section_pct']}% ref={summary['refusal_pct']}% faith={summary['faithfulness_pct']}%")
