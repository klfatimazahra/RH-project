"""Integrity checker asserting consistency across benchmark CSV, JSON, and calibration files."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from config import MESURES_DIR
from evaluation.eval_cases import load_eval_cases, score_output


def verify_results(folder: Path | None = None) -> None:
    """Validate that comparatif.csv matches essai*.json and calibration.json."""
    target = folder or MESURES_DIR
    csv_path = target / "comparatif.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"Missing {csv_path}. Run benchmark_runner and answer_judge first.")

    cases = load_eval_cases()
    with csv_path.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))

    assert rows, "comparatif.csv is empty."
    assert len(rows) == len({(r["modele"], r["version"], r["contexte"]) for r in rows})

    for idx, row in enumerate(rows, 1):
        data = json.loads((target / f"essai{idx}.json").read_text(encoding="utf-8"))
        assert data["modele"] == f"{row['modele']}-{row['contexte']}"
        assert f"v{data['prompt']}" == row["version"]
        items = data["cas"]
        assert len(items) == len(cases)

        rag_subset = []
        for case in cases:
            entry = items[case["question"]]
            metrics = entry["mesures"]
            assert [int(x) for x in score_output(entry, case)] == [
                metrics[k] for k in ("intention", "section", "refus", "extrait")
            ]
            if "brut" in entry:
                assert metrics["brut"] == int(case["attendu"] in entry["brut"])
                assert entry["rag"] == (row["contexte"] == "rag")
                rag_subset.append(entry)

        for col, metric in (
            ("final25", "extrait"),
            ("section25", "section"),
            ("intention25", "intention"),
            ("juge25", "juge"),
            ("hybride25", "hybride"),
        ):
            assert sum(x["mesures"][metric] for x in items.values()) == int(row[col])

        assert int(row["refus5"]) == sum(
            items[c["question"]]["mesures"]["refus"] for c in cases if c["intention"] == "hors"
        )
        if rag_subset:
            assert int(row["corrige14"]) == sum(int(x.get("correction", False)) for x in rag_subset)
            for key in ("brut", "ms", "extrait"):
                expected = round(sum(x["mesures"][key] for x in rag_subset) / (len(rag_subset) if key == "ms" else 1))
                col = "final14" if key == "extrait" else f"{key}14"
                assert expected == int(row[col])

    cal_path = target / "calibration.json"
    if cal_path.exists():
        cal = json.loads(cal_path.read_text(encoding="utf-8"))
        for key, count in cal["accords"].items():
            assert count == sum(item[key] == item["reference"] for item in cal["cas"])

    print(f"OK: {len(rows)} series verified in {target}.")


if __name__ == "__main__":
    verify_results(Path(sys.argv[1]) if len(sys.argv) > 1 else MESURES_DIR)
