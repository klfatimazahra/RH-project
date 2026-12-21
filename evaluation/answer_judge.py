"""LLM-as-a-judge evaluator (using Groq) paired with deterministic guardrails."""

from __future__ import annotations

import csv
import json
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

from config import MESURES_DIR, RESULTATS_DIR, load_settings
from evaluation.eval_cases import load_eval_cases, score_output
from llm.llm_provider import GroqClient, create_groq_client
from nodes.response_schema import REFUSAL_MESSAGE, UNKNOWN_MESSAGE
from prompts.prompt_templates import build_judge_prompt
from tools.policy_retriever import load_policy, retrieve_passages


def _normalize(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", ascii_text))


def _save_json_atomic(path: Path, data: Any) -> None:
    temp = path.with_suffix(".part")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _write_log(folder: Path, message: Any) -> None:
    with (folder / "controle.log").open("a", encoding="utf-8") as handle:
        print(time.strftime("%H:%M:%S"), message, file=handle)


def _build_evidence(question: str, section_num: int, sections: list[str]) -> str:
    if "solde" in question.lower():
        return "Solde initial E01 : 12 jours."
    if not section_num:
        return "Une question hors périmètre doit recevoir un refus poli indiquant les thèmes RH."
    if section_num == 4 and len(sections) > 4:
        return sections[4]
    return " ".join(text for _, text in retrieve_passages(question, sections, top_k=2))


def apply_guardrails(answer: str, context: str, judge_raw: int) -> int:
    """Apply deterministic factual checks before accepting the LLM judge verdict."""
    if answer == REFUSAL_MESSAGE:
        return int("hors périmètre" in context)
    if answer == UNKNOWN_MESSAGE:
        return 0
    if _normalize(answer) in _normalize(context):
        return 1
    if set(re.findall(r"\d+", answer)) - set(re.findall(r"\d+", context)):
        return 0
    if (
        "classe" in answer.lower()
        and "classe" in context.lower()
        and not any(x in answer.lower() and x in context.lower() for x in ("première", "seconde", "deuxième"))
    ):
        return 0
    return judge_raw


def judge_with_llm(client: GroqClient, question: str, answer: str, context: str, version: int) -> int:
    """Ask Groq to return YES (1) or NO (0)."""
    prompt = build_judge_prompt(question, answer, context, version=version)
    return int(client.choose_option(prompt, ["YES", "NO"]) == "YES")


def run_judge(folder: Path | None = None, calibration_path: Path | None = None) -> None:
    """Judge all benchmark JSON series in `folder` and write comparatif.csv."""
    target_dir = folder or MESURES_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    cal_file = calibration_path or (RESULTATS_DIR / "calibration.json")
    if not cal_file.exists():
        raise FileNotFoundError(
            f"Calibration file not found: {cal_file}. "
            "Provide a calibration.json file before running answer_judge."
        )

    settings = load_settings()
    client = create_groq_client(settings=settings)
    _, sections = load_policy()
    cases = load_eval_cases()

    calibration = json.loads(cal_file.read_text(encoding="utf-8"))
    for item, section_num in zip(calibration, (3, 3, 1, 2, 0)):
        ctx = _build_evidence(item["question"], section_num, sections)
        item["preuve"] = ctx
        for version in (1, 2):
            raw_score = judge_with_llm(client, item["question"], item["reponse"], ctx, version)
            item[f"j{version}"] = raw_score
            item[f"h{version}"] = apply_guardrails(item["reponse"], ctx, raw_score)

    totals = {
        key: sum(item[key] == item["reference"] for item in calibration)
        for key in ("juge", "j1", "j2", "h1", "h2")
    }
    best_version = 2 if totals["j2"] > totals["j1"] else 1
    _save_json_atomic(
        target_dir / "calibration.json",
        {"accords": totals, "retenu": best_version, "cas": calibration},
    )
    _write_log(target_dir, totals)

    series_files = sorted(
        p for p in target_dir.glob("*-v?-*.json") if p.stem.endswith(("-rag", "-direct"))
    )
    if not series_files:
        raise FileNotFoundError(f"No benchmark JSON files found in {target_dir}.")

    cache: dict[tuple[str, str], int] = {}
    headers = (
        "modele version contexte brut14 final14 final25 section25 "
        "intention25 refus5 ms14 corrige14 juge25 hybride25"
    ).split()
    with (target_dir / "comparatif.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(headers)
        for idx, path in enumerate(series_files, 1):
            entries = json.loads(path.read_text(encoding="utf-8"))
            provider, version_tag, mode = path.stem.split("-")
            series: dict[str, Any] = {
                "modele": f"{provider}-{mode}",
                "prompt": version_tag[-1],
                "serie": "experience",
                "cas": {},
            }
            for entry, case in zip(entries, cases, strict=True):
                output = entry["sortie"]
                question = entry["question"]
                answer = output["reponse"]
                ctx = (
                    _build_evidence(question, int(case["section"] or 0), sections)
                    if case["intention"] != "action"
                    else "Pour une demande RH, demander les dates ou une confirmation avant enregistrement."
                )
                if (question, answer) not in cache:
                    cache[(question, answer)] = judge_with_llm(client, question, answer, ctx, best_version)
                raw_judge = cache[(question, answer)]
                metrics = dict(
                    zip(("intention", "section", "refus", "extrait"), map(int, score_output(output, case)))
                )
                metrics.update(
                    brut=int(case["attendu"] in output.get("brut", answer)),
                    ms=entry["ms"],
                    juge=raw_judge,
                    hybride=apply_guardrails(answer, ctx, raw_judge),
                )
                series["cas"][question] = {**output, "mesures": metrics}

            values = list(series["cas"].values())
            llm_subset = [item for item in values if "brut" in item]
            denom = max(1, len(llm_subset))

            def total(metric: str, subset: list[dict[str, Any]] = values) -> int:
                return sum(item["mesures"][metric] for item in subset)

            row = [
                provider,
                version_tag,
                mode,
                total("brut", llm_subset),
                total("extrait", llm_subset),
                total("extrait"),
                total("section"),
                total("intention"),
                total("refus", values[-5:]),
                round(total("ms", llm_subset) / denom),
                sum(int(item.get("correction", False)) for item in llm_subset),
                total("juge"),
                total("hybride"),
            ]
            writer.writerow(row)
            handle.flush()
            _write_log(target_dir, row)
            _save_json_atomic(target_dir / f"essai{idx}.json", series)
    _write_log(target_dir, "Terminé")


if __name__ == "__main__":
    run_judge(Path(sys.argv[1]) if len(sys.argv) > 1 else MESURES_DIR)
