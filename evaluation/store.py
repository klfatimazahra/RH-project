"""Atomic JSON persistence for Admin calibration and experiment results."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import BASE_DIR


def get_results_dir() -> Path:
    """Return the writable evaluation results directory (configurable via EVAL_RESULTS_DIR)."""
    override = os.getenv("EVAL_RESULTS_DIR", "").strip()
    return Path(override) if override else (BASE_DIR / "evaluation" / "results")


RESULTS_DIR: Path = get_results_dir()
CALIBRATION_RESULT_PATH: Path = RESULTS_DIR / "latest_calibration.json"
EXPERIMENTS_RESULT_PATH: Path = RESULTS_DIR / "latest_experiments.json"


def check_results_writable() -> tuple[bool, str]:
    """Verify that the evaluation results directory can be created and written to."""
    target = get_results_dir()
    try:
        target.mkdir(parents=True, exist_ok=True)
        probe = target / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True, str(target)
    except OSError as exc:
        print(f"[ERREUR] Impossible d'écrire dans {target} : {exc}", flush=True)
        return False, f"{target} ({exc})"


def _write_atomic(path: Path, data: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as handle:
            handle.write(payload)
            temp_path = Path(handle.name)
        temp_path.replace(path)
    except OSError as exc:
        raise RuntimeError(f"Impossible d'écrire dans {path.parent} : {exc}") from exc


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[ERREUR] Impossible de lire {path} : {exc}", flush=True)
        return None


def _save_latest(kind: str, data: dict[str, Any]) -> bool:
    results_dir = get_results_dir()
    latest = results_dir / f"latest_{kind}.json"
    try:
        _write_atomic(latest, data)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        _write_atomic(results_dir / "history" / f"{kind}_{stamp}.json", data)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        print(f"[ERREUR] Impossible de sauvegarder les résultats {kind} dans {results_dir} : {exc}", flush=True)
        return False
    if kind == "calibration":
        detail = f" (score={data.get('matches', 0)}/{data.get('total', 0)})"
        label = "Calibration"
    else:
        runs = data.get("runs", {})
        last = list(runs.values())[-1] if runs else {}
        detail = f" (config={last.get('config_id', 'inconnue')} | {last.get('model', 'inconnu')})"
        label = "Expérience"
    print(f"[RESULTS] {label} sauvegardée : {latest}{detail}", flush=True)
    return True


def save_calibration(data: dict[str, Any]) -> bool:
    """Persist the latest 5-example calibration result."""
    return _save_latest("calibration", data)


def load_calibration() -> dict[str, Any] | None:
    """Load the latest 5-example calibration result, or None if not run yet."""
    return _read_json(get_results_dir() / "latest_calibration.json")


def save_experiments(data: dict[str, Any]) -> bool:
    """Persist the latest 2x2 experiment matrix results."""
    return _save_latest("experiments", data)


def load_experiments() -> dict[str, Any] | None:
    """Load the latest experiment matrix results, or None if not run yet."""
    return _read_json(get_results_dir() / "latest_experiments.json")
