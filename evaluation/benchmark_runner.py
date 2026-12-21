"""Benchmark runner evaluating Groq (Llama 3.1 8B Instant) across prompts and RAG modes."""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from config import MESURES_DIR, load_settings, require_groq_key
from evaluation.eval_cases import load_eval_cases
from graph.hr_workflow import build_hr_workflow
from tools.tool_registry import create_all_tools


def _write_log(folder: Path, message: Any) -> None:
    with (folder / "progression.log").open("a", encoding="utf-8") as handle:
        print(time.strftime("%H:%M:%S"), message, file=handle)


def _save_json_atomic(path: Path, data: Any) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def run_benchmark(output_dir: Path | None = None) -> None:
    """Run direct and RAG evaluations against the configured Groq model."""
    settings = load_settings()
    require_groq_key(settings)

    target_dir = output_dir or MESURES_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    tools = create_all_tools()
    workflow = build_hr_workflow(tools=tools, settings=settings)
    cases = load_eval_cases()

    for version in (1, 2):
        for use_rag in (False, True):
            run_name = f"groq-v{version}-{'rag' if use_rag else 'direct'}"
            out_file = target_dir / f"{run_name}.json"
            if out_file.exists():
                continue
            _write_log(target_dir, f"Début {run_name}")
            results: list[dict[str, Any]] = []
            for case in cases:
                started = time.perf_counter()
                output = workflow.invoke(
                    {
                        "q": case["question"],
                        "use_llm": True,
                        "version": version,
                        "rag": use_rag,
                    }
                )
                elapsed_ms = round(1000 * (time.perf_counter() - started), 2)
                token = output.pop("token", None)
                if token:
                    tools.request_store.pop_draft(token)
                results.append({"question": case["question"], "sortie": output, "ms": elapsed_ms})

            _save_json_atomic(out_file, results)
            llm_items = [item for item in results if "brut" in item["sortie"]]
            mean_ms = round(statistics.mean(item["ms"] for item in llm_items)) if llm_items else 0
            raw_hits = sum(
                case["attendu"] in item["sortie"].get("brut", "")
                for case, item in zip(cases, results)
            )
            final_hits = sum(
                case["attendu"] in item["sortie"]["reponse"]
                for case, item in zip(cases, results)
            )
            _write_log(target_dir, [run_name, len(llm_items), raw_hits, final_hits, mean_ms])


if __name__ == "__main__":
    run_benchmark(output_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else MESURES_DIR)
