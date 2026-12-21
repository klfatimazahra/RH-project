"""Optional LangSmith uploader for replaying local evaluation JSON files."""

from __future__ import annotations

import getpass
import json
import os
import sys
import time
from pathlib import Path

from langsmith import Client

from config import MESURES_DIR
from evaluation.eval_cases import load_eval_cases


def _write_log(folder: Path, message: str) -> None:
    print(message, flush=True)
    with (folder / "publication.log").open("a", encoding="utf-8") as handle:
        print(time.strftime("%H:%M:%S"), message, file=handle)


def publish_results(folder: Path | None = None) -> None:
    """Upload all essai*.json evaluation files from `folder` to LangSmith."""
    target = folder or MESURES_DIR
    target.mkdir(parents=True, exist_ok=True)
    cases = load_eval_cases()

    client = Client()
    dataset = None
    for existing in client.list_datasets(dataset_name_contains="Lumen-", limit=10):
        if not existing.name.startswith("Lumen-"):
            continue
        examples = list(client.list_examples(dataset_id=existing.id, limit=len(cases) + 1))
        if len(examples) == len(cases) and all(
            any(e.inputs == {"q": c["question"]} and e.outputs == c for e in examples) for c in cases
        ):
            dataset = existing
            break

    if dataset is None:
        dataset = client.create_dataset(f"Lumen-RH-{int(time.time())}")
        for case in cases:
            client.create_example(
                inputs={"q": case["question"]},
                outputs=case,
                dataset_id=dataset.id,
            )

    _write_log(target, "LangSmith connecté. Publication des résultats locaux...")

    def metrics_evaluator(inputs, outputs, reference_outputs):
        return {"results": [{"key": k, "score": v} for k, v in outputs["mesures"].items()]}

    for path in sorted(target.glob("essai*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        tag = f"Lumen-{data['modele']}-v{data['prompt']}-{data['serie']}".replace(":", "_")
        marker = target / f"publie-{tag}.txt"
        if marker.exists():
            continue

        def replay(inputs, _data=data):
            return _data["cas"][inputs["q"]]

        result = client.evaluate(
            replay,
            data=dataset.name,
            experiment_prefix=tag,
            evaluators=[metrics_evaluator],
            max_concurrency=0,
        )
        rows = list(result)
        marker.write_text(str(result.experiment_name), encoding="utf-8")
        _write_log(target, f"{tag} : {len(rows)} résultats évalués")

    _write_log(target, "Publication terminée")


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else MESURES_DIR
    while True:
        api_key = os.getenv("LANGSMITH_API_KEY") or getpass.getpass(
            "Clé LangSmith (saisie masquée, Entrée pour quitter) : "
        ).strip()
        if not api_key:
            break
        os.environ["LANGSMITH_API_KEY"] = api_key
        try:
            publish_results(folder)
            break
        except Exception as exc:
            _write_log(folder, f"Erreur {type(exc).__name__}: {exc}")
            os.environ.pop("LANGSMITH_API_KEY", None)
            if input("Entrée pour réessayer, Q pour quitter : ").lower() == "q":
                break
