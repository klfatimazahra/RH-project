"""Run the 25-question Groq benchmark through the persisted evaluation pipeline."""

import json
import sys
from pathlib import Path

from config import MESURES_DIR, load_settings
from evaluation.runner import run_matrix


def run_benchmark(output_dir: Path | None = None) -> None:
    """Publish each prompt run and retain the legacy per-question export format."""
    target = output_dir or MESURES_DIR
    target.mkdir(parents=True, exist_ok=True)
    model = load_settings().groq_model
    for version in (1, 2):
        config_id = f"v{version}__{model}"
        summary = run_matrix(config_id=config_id, limit=25)["runs"][config_id]
        entries = [
            {"question": case["question"], "ms": case["ms"],
             "sortie": {"reponse": case["answer"], "intention": case["predicted_intent"],
                        "section_citee": case["predicted_section"]}}
            for case in summary["details"]
        ]
        path = target / f"groq-v{version}-rag.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)


if __name__ == "__main__":
    run_benchmark(Path(sys.argv[1]) if len(sys.argv) > 1 else MESURES_DIR)

