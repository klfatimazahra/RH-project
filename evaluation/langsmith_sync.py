"""Admin-safe LangSmith synchronization for already saved local results."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit
from uuid import uuid4

from config import BASE_DIR, load_settings
from evaluation.eval_cases import load_eval_cases
from evaluation.store import get_results_dir

CALIBRATION_DATASET = "calibration_5"
EVALUATION_DATASET = "dataset_25"


def _project_url(project: str, client: Any | None = None) -> str:
    configured = os.getenv("LANGSMITH_PROJECT_URL", "").strip()
    if configured:
        return configured
    if client is not None:
        try:
            live_project = client.read_project(project_name=project)
            tenant_id = getattr(live_project, "tenant_id", None)
            project_id = getattr(live_project, "id", None)
            host = getattr(client, "_host_url", "").rstrip("/")
            if tenant_id and project_id and host:
                return f"{host}/o/{tenant_id}/projects/p/{project_id}"
        except Exception:
            pass
    endpoint = os.getenv("LANGSMITH_ENDPOINT", "").strip()
    host = urlsplit(endpoint).hostname or ""
    if host == "aws.api.smith.langchain.com":
        web_host = "aws.smith.langchain.com"
    elif host == "eu.api.smith.langchain.com":
        web_host = "eu.smith.langchain.com"
    else:
        web_host = "smith.langchain.com"
    return f"https://{web_host}/projects/p/{quote(project, safe='')}"


def _web_url() -> str:
    configured = os.getenv("LANGSMITH_PROJECT_URL", "").strip()
    if configured:
        parts = urlsplit(configured)
        return urlunsplit((parts.scheme, parts.netloc, "", "", "")).rstrip("/")
    endpoint = os.getenv("LANGSMITH_ENDPOINT", "").strip()
    host = urlsplit(endpoint).hostname or ""
    if host == "aws.api.smith.langchain.com":
        return "https://aws.smith.langchain.com"
    if host == "eu.api.smith.langchain.com":
        return "https://eu.smith.langchain.com"
    return "https://smith.langchain.com"


def _dataset_url(dataset_id: str) -> str:
    project_url = _project_url("_")
    parts = urlsplit(project_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/datasets/{dataset_id}", "", ""))


def get_configured_project_url() -> str:
    """Resolve the safe dashboard URL without contacting LangSmith."""
    return _project_url(load_settings().langsmith_project)


def _client() -> Any:
    settings = load_settings()
    if not settings.langsmith_configured or not settings.langsmith_api_key:
        raise RuntimeError("LANGSMITH_API_KEY est absent ou vide.")
    from langsmith import Client

    return Client(
        api_key=settings.langsmith_api_key,
        api_url=os.getenv("LANGSMITH_ENDPOINT", "").strip() or None,
        workspace_id=os.getenv("LANGSMITH_WORKSPACE_ID", "").strip() or None,
        web_url=_web_url(),
    )


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Fichier JSON invalide ou illisible : {path} ({exc})") from exc


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2))
        temp = Path(handle.name)
    temp.replace(path)


def _find_dataset(client: Any, name: str) -> Any | None:
    return next(iter(client.list_datasets(dataset_name=name, limit=1)), None)


def _sync_dataset(client: Any, name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    dataset = _find_dataset(client, name)
    if dataset is None:
        dataset = client.create_dataset(name, description=f"Lumen RH - {name}")
    existing = {str(example.inputs.get("question", "")): example for example in client.list_examples(dataset_id=dataset.id, limit=1000)}
    added = 0
    updated = 0
    for row in rows:
        question = str(row.get("question", ""))
        inputs = {"question": question}
        outputs = {key: value for key, value in row.items() if key not in {"question", "policy_context", "answer"}}
        if question in existing:
            client.update_example(existing[question].id, inputs=inputs, outputs=outputs)
            updated += 1
        else:
            client.create_example(inputs=inputs, outputs=outputs, dataset_id=dataset.id)
            added += 1
    return {"name": name, "dataset_id": str(dataset.id), "url": _dataset_url(str(dataset.id)), "example_ids": {str(example.inputs.get("question", "")): str(example.id) for example in client.list_examples(dataset_id=dataset.id, limit=1000)}, "added": added, "updated": updated, "count": len(rows)}


def get_langsmith_status() -> dict[str, Any]:
    """Return a safe, non-secret status snapshot. This performs no Groq call."""
    settings = load_settings()
    status: dict[str, Any] = {
        "status": "disabled" if not settings.langsmith_configured else "error",
        "project": settings.langsmith_project,
        "project_url": _project_url(settings.langsmith_project),
        "tracing": os.getenv("LANGSMITH_TRACING", "false").strip().lower() in {"1", "true", "yes", "on"},
        "datasets": {},
        "last_sync": None,
        "error": None,
    }
    for filename in ("latest_calibration.json", "latest_experiments.json"):
        saved = _read_json(get_results_dir() / filename)
        if saved and saved.get("langsmith_synced_at"):
            status["last_sync"] = max(status["last_sync"] or "", saved["langsmith_synced_at"])
    if not settings.langsmith_configured:
        return status
    try:
        client = _client()
        status["project_url"] = _project_url(settings.langsmith_project, client)
        for name in (CALIBRATION_DATASET, EVALUATION_DATASET):
            dataset = _find_dataset(client, name)
            status["datasets"][name] = {
                "present": dataset is not None,
                "count": len(list(client.list_examples(dataset_id=dataset.id, limit=1000))) if dataset else 0,
                "url": _dataset_url(str(dataset.id)) if dataset else None,
            }
        status["status"] = "connected"
    except Exception as exc:
        status["error"] = str(exc)
    return status


def sync_datasets() -> dict[str, Any]:
    client = _client()
    calibration = json.loads((BASE_DIR / "evaluation" / "calibration_5.json").read_text(encoding="utf-8"))
    cases = load_eval_cases()
    result = {
        "calibration_5": _sync_dataset(client, CALIBRATION_DATASET, calibration),
        "dataset_25": _sync_dataset(client, EVALUATION_DATASET, cases),
        "synced_at": datetime.now(timezone.utc).isoformat(),
    }
    for item in result.values():
        if isinstance(item, dict):
            print(f"[LANGSMITH] Dataset '{item['name']}' : {item['added']} ajoutés, {item['updated']} mis à jour", flush=True)
    return result


def _create_result_run(
    client: Any,
    project: str,
    name: str,
    inputs: dict[str, Any],
    outputs: dict[str, Any],
    reference_example_id: str | None = None,
) -> dict[str, str]:
    run_id = str(uuid4())
    kwargs: dict[str, Any] = {}
    if reference_example_id:
        kwargs["reference_example_id"] = reference_example_id
    client.create_run(id=run_id, name=name, inputs=inputs, outputs=outputs, run_type="chain", project_name=project, **kwargs)
    project_url = _project_url(project, client)
    project_id = None
    try:
        project_id = str(client.read_project(project_name=project).id)
    except Exception:
        pass
    return {"run_id": run_id, "url": f"{project_url.rstrip('/')}/r/{run_id}?poll=true", "session_id": project_id or ""}


def _feedback(client: Any, run_id: str, key: str, score: int, comment: str | None = None, session_id: str | None = None) -> None:
    kwargs = {"run_id": run_id, "key": key, "score": score, "comment": comment}
    if session_id:
        kwargs["session_id"] = session_id
    client.create_feedback(**kwargs)


def _sync_results_direct_runs_legacy() -> dict[str, Any]:
    """Publish saved JSON only; this function never calls Groq or the judge."""
    client = _client()
    settings = load_settings()
    now = datetime.now(timezone.utc).isoformat()
    results_dir = get_results_dir()
    calibration = _read_json(results_dir / "latest_calibration.json")
    experiments = _read_json(results_dir / "latest_experiments.json")
    if calibration is None and experiments is None:
        raise RuntimeError(f"Aucun résultat local trouvé dans {results_dir}.")

    dataset_cal = _sync_dataset(client, CALIBRATION_DATASET, json.loads((BASE_DIR / "evaluation" / "calibration_5.json").read_text(encoding="utf-8")))
    dataset_eval = _sync_dataset(client, EVALUATION_DATASET, load_eval_cases())
    output: dict[str, Any] = {"synced_at": now, "project_url": _project_url(settings.langsmith_project, client), "datasets": {CALIBRATION_DATASET: dataset_cal["url"], EVALUATION_DATASET: dataset_eval["url"]}}
    if calibration is not None:
        source_examples = {str(item.get("id")): item for item in json.loads((BASE_DIR / "evaluation" / "calibration_5.json").read_text(encoding="utf-8"))}
        calibration_project = f"calibration_5__{calibration.get('timestamp', now).replace(':', '-')}"
        calibration["langsmith_experiment_url"] = _project_url(calibration_project, client)
        for item in calibration.get("examples", []):
            source = source_examples.get(str(item.get("id")), {})
            item.setdefault("policy_context", source.get("policy_context", ""))
            item.setdefault("answer", source.get("answer", ""))
            if item.get("langsmith_run_id"):
                continue
            run = _create_result_run(
                client,
                calibration_project,
                f"Calibration {item.get('id', 'example')}",
                {"question": item.get("question", ""), "policy_context": item.get("policy_context", "")},
                {"answer": item.get("answer", ""), "judge_score": item.get("judge_score"), "judge_reason": item.get("judge_reason", "")},
                dataset_cal["example_ids"].get(str(item.get("question", ""))),
            )
            item["langsmith_run_id"] = run["run_id"]
            item["langsmith_run_url"] = run["url"]
            calibration["langsmith_experiment_url"] = run["url"]
            _feedback(client, run["run_id"], "human_label", int(item.get("human_label", 0)), item.get("human_reason"), run.get("session_id"))
            _feedback(client, run["run_id"], "judge_score", int(item.get("judge_score", 0)), item.get("judge_reason"), run.get("session_id"))
            _feedback(client, run["run_id"], "agreement", int(bool(item.get("match"))), item.get("judge_reason"), run.get("session_id"))
        calibration["langsmith_dataset_url"] = dataset_cal["url"]
        calibration["langsmith_synced_at"] = now
        _write_json_atomic(results_dir / "latest_calibration.json", calibration)
        output["calibration"] = {"url": calibration["langsmith_experiment_url"], "runs": len(calibration.get("examples", []))}
        print(f"[LANGSMITH] Calibration synchronisée (score={calibration.get('matches', 0)}/{calibration.get('total', 0)}) -> {calibration['langsmith_experiment_url']}", flush=True)
    if experiments is not None:
        links = {}
        for config_id, run_data in experiments.get("runs", {}).items():
            experiment_project = f"dataset_25__{config_id.replace('/', '_')}__{run_data.get('timestamp', now).replace(':', '-')}"
            run_data["langsmith_experiment"] = _project_url(experiment_project, client)
            synced = 0
            for q_idx, detail in enumerate(run_data.get("details", []), 1):
                if detail.get("langsmith_run_id"):
                    synced += 1
                    continue
                question = str(detail.get("question", ""))
                run = _create_result_run(
                    client,
                    experiment_project,
                    f"{config_id} Q{q_idx}",
                    {"question": question},
                    {"answer": detail.get("answer", ""), "predicted_intent": detail.get("predicted_intent"), "predicted_section": detail.get("predicted_section"), "latency_ms": detail.get("ms")},
                    dataset_eval["example_ids"].get(question),
                )
                detail["langsmith_run_id"] = run["run_id"]
                detail["langsmith_run_url"] = run["url"]
                run_data["langsmith_experiment"] = run["url"]
                _feedback(client, run["run_id"], "intent_accuracy", int(bool(detail.get("intent_ok"))), session_id=run.get("session_id"))
                if detail.get("section_ok") is not None:
                    _feedback(client, run["run_id"], "section_citation_accuracy", int(bool(detail.get("section_ok"))), session_id=run.get("session_id"))
                _feedback(client, run["run_id"], "refusal_accuracy", int(bool(detail.get("refusal_ok"))), session_id=run.get("session_id"))
                _feedback(client, run["run_id"], "policy_faithfulness", int(bool(detail.get("faithfulness_ok"))), detail.get("judge_reason"), run.get("session_id"))
                synced += 1
            run_data["langsmith_dataset_url"] = dataset_eval["url"]
            links[config_id] = {"url": run_data["langsmith_experiment"], "runs": synced}
            print(f"[LANGSMITH] Expérience synchronisée : {config_id} ({synced} runs) -> {run_data['langsmith_experiment']}", flush=True)
        experiments["langsmith_synced_at"] = now
        experiments["langsmith_project_url"] = _project_url(settings.langsmith_project, client)
        experiments["langsmith_dataset_url"] = dataset_eval["url"]
        _write_json_atomic(results_dir / "latest_experiments.json", experiments)
        output["experiments"] = links
    return output


def _experiment_url(client: Any, experiment_name: str) -> str:
    """Build a URL from the actual LangSmith project UUID, never a project name."""
    return _project_url(experiment_name, client)


def sync_results(force: bool = False) -> dict[str, Any]:
    """Create real LangSmith experiments from saved JSON only; never calls Groq."""
    from langsmith import evaluate

    client = _client()
    results_dir = get_results_dir()
    calibration = _read_json(results_dir / "latest_calibration.json")
    experiments = _read_json(results_dir / "latest_experiments.json")
    if calibration is None and experiments is None:
        raise RuntimeError(f"Aucun résultat local trouvé dans {results_dir}.")

    datasets = sync_datasets()
    synced_at = datetime.now(timezone.utc).isoformat()
    output: dict[str, Any] = {"synced_at": synced_at, "project_url": _project_url(load_settings().langsmith_project, client), "experiments": {}}

    if calibration is not None and (force or not calibration.get("langsmith_experiment_name")):
        by_question = {str(item.get("question", "")): item for item in calibration.get("examples", [])}

        def calibration_target(inputs: dict[str, Any]) -> dict[str, Any]:
            item = by_question.get(str(inputs.get("question", "")), {})
            return {"answer": item.get("answer", ""), "human_label": item.get("human_label"), "judge_score": item.get("judge_score"), "agreement": int(bool(item.get("match")))}

        def human_label_eval(inputs: dict[str, Any], outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
            return {"key": "human_label", "score": int(outputs.get("human_label", 0))}

        def judge_score_eval(inputs: dict[str, Any], outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
            item = by_question.get(str(inputs.get("question", "")), {})
            return {"key": "judge_score", "score": int(outputs.get("judge_score", 0)), "comment": str(item.get("judge_reason", ""))}

        def agreement_eval(inputs: dict[str, Any], outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
            item = by_question.get(str(inputs.get("question", "")), {})
            return {"key": "agreement", "score": int(outputs.get("agreement", 0)), "comment": str(item.get("judge_reason", ""))}

        model = str(calibration.get("judge_model", "judge")).replace("/", "-")
        prefix = f"calibration_judge_{model}"
        result = evaluate(
            calibration_target,
            data=CALIBRATION_DATASET,
            evaluators=[human_label_eval, judge_score_eval, agreement_eval],
            experiment_prefix=prefix,
            metadata={"dataset": CALIBRATION_DATASET, "source": "saved_results", "groq_calls": 0},
            max_concurrency=1,
            client=client,
            blocking=True,
        )
        name = str(getattr(result, "experiment_name", prefix))
        url = _experiment_url(client, name)
        calibration["langsmith_experiment_name"] = name
        calibration["langsmith_experiment_url"] = url
        calibration["langsmith_dataset_url"] = datasets["calibration_5"]["url"]
        calibration["langsmith_synced_at"] = synced_at
        _write_json_atomic(results_dir / "latest_calibration.json", calibration)
        output["experiments"]["calibration"] = {"name": name, "url": url, "runs": len(by_question)}
        print(f"[LANGSMITH] Experiment créé : {name} | runs={len(by_question)} | url={url}", flush=True)
    elif calibration is not None:
        output["experiments"]["calibration"] = {"name": calibration.get("langsmith_experiment_name"), "url": calibration.get("langsmith_experiment_url"), "runs": len(calibration.get("examples", [])), "skipped": True}

    if experiments is not None:
        for config_id, run_data in experiments.get("runs", {}).items():
            if run_data.get("langsmith_experiment_name") and not force:
                output["experiments"][config_id] = {"name": run_data.get("langsmith_experiment_name"), "url": run_data.get("langsmith_experiment_url"), "runs": len(run_data.get("details", [])), "skipped": True}
                continue
            by_question = {str(item.get("question", "")): item for item in run_data.get("details", [])}

            def eval_target(inputs: dict[str, Any], _lookup=by_question) -> dict[str, Any]:
                item = _lookup.get(str(inputs.get("question", "")), {})
                return {"reponse": item.get("answer", ""), "intention": item.get("predicted_intent"), "section_citee": item.get("predicted_section"), "latence_ms": item.get("ms")}

            def make_score_evaluator(key: str, field: str):
                def evaluator(inputs: dict[str, Any], outputs: dict[str, Any], reference_outputs: dict[str, Any], _lookup=by_question) -> dict[str, Any] | None:
                    item = _lookup.get(str(inputs.get("question", "")), {})
                    if field == "section_ok" and item.get(field) is None:
                        return {"key": key, "value": "not_applicable", "comment": "Section non applicable à cette question."}
                    return {"key": key, "score": int(bool(item.get(field))), "comment": str(item.get("judge_reason", "")) if key == "policy_faithfulness" else None}
                return evaluator

            config_name = f"{run_data.get('version', 'v?')}_{str(run_data.get('model', config_id)).replace('/', '_')}"
            result = evaluate(
                eval_target,
                data=EVALUATION_DATASET,
                evaluators=[
                    make_score_evaluator("intent_accuracy", "intent_ok"),
                    make_score_evaluator("section_citation_accuracy", "section_ok"),
                    make_score_evaluator("refusal_accuracy", "refusal_ok"),
                    make_score_evaluator("policy_faithfulness", "faithfulness_ok"),
                ],
                experiment_prefix=config_name,
                metadata={"prompt": run_data.get("version"), "model": run_data.get("model"), "dataset": EVALUATION_DATASET, "source": "saved_results", "groq_calls": 0},
                max_concurrency=1,
                client=client,
                blocking=True,
            )
            name = str(getattr(result, "experiment_name", config_name))
            url = _experiment_url(client, name)
            run_data["langsmith_experiment_name"] = name
            run_data["langsmith_experiment_url"] = url
            run_data["langsmith_dataset_url"] = datasets["dataset_25"]["url"]
            for detail in run_data.get("details", []):
                detail.pop("langsmith_run_id", None)
                detail["langsmith_experiment_url"] = url
            output["experiments"][config_id] = {"name": name, "url": url, "runs": len(by_question)}
            print(f"[LANGSMITH] Experiment créé : {name} | runs={len(by_question)} | url={url}", flush=True)
        experiments["langsmith_synced_at"] = synced_at
        experiments["langsmith_project_url"] = output["project_url"]
        _write_json_atomic(results_dir / "latest_experiments.json", experiments)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Synchronisation LangSmith des résultats Lumen RH existants")
    parser.add_argument("command", choices=("status", "datasets", "results", "all"))
    parser.add_argument("--force", action="store_true", help="Créer un nouvel experiment même si un lien existe déjà")
    args = parser.parse_args()
    try:
        if args.command == "status":
            print(json.dumps(get_langsmith_status(), ensure_ascii=False, indent=2))
        elif args.command == "datasets":
            print(json.dumps(sync_datasets(), ensure_ascii=False, indent=2))
        elif args.command == "results":
            print(json.dumps(sync_results(force=args.force), ensure_ascii=False, indent=2))
        else:
            print(json.dumps({"status": get_langsmith_status(), "datasets": sync_datasets(), "results": sync_results(force=args.force)}, ensure_ascii=False, indent=2))
    except Exception as exc:
        print(f"[ERREUR] [LANGSMITH] {args.command} : {exc}", flush=True)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
