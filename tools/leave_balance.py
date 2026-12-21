"""Employee leave balance lookup tool backed by data/soldes.csv."""

from __future__ import annotations

import csv
from pathlib import Path

from config import BALANCES_PATH


def get_leave_balance(employee_id: str, balances_path: Path = BALANCES_PATH) -> int:
    """Return the remaining leave days for `employee_id` from soldes.csv.

    Raises:
        FileNotFoundError: If soldes.csv is missing.
        KeyError: If `employee_id` is not found in the CSV.
    """
    if not balances_path.exists():
        raise FileNotFoundError(f"Leave balances file not found: {balances_path}")
    with balances_path.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            if row["id"].strip() == employee_id:
                return int(row["jours"])
    raise KeyError(f"Employee ID {employee_id!r} not found in {balances_path.name}.")
