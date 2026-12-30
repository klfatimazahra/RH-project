"""Working-day calculation, public holidays, and HR notice/quota validation rules."""

from __future__ import annotations

import csv
import sqlite3
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path

from config import HOLIDAYS_PATH


def load_holidays(path: Path = HOLIDAYS_PATH) -> dict[date, str]:
    """Load company public holidays from jours_feries.csv."""
    if not path.exists():
        raise FileNotFoundError(f"Holidays file not found: {path}")
    with path.open(encoding="utf-8-sig") as handle:
        return {date.fromisoformat(row["date"]): row["nom"] for row in csv.DictReader(handle)}


def working_days(start: date, end: date, holidays: dict[date, str]) -> list[date]:
    """Return all Monday-Friday dates between `start` and `end` excluding public holidays."""
    total_days = (end - start).days + 1
    if total_days <= 0:
        return []
    return [
        day
        for i in range(total_days)
        if (day := start + timedelta(days=i)).weekday() < 5 and day not in holidays
    ]


def validate_request_rules(
    conn: sqlite3.Connection,
    employee_id: str,
    kind: int,
    start_str: str,
    end_str: str,
    holidays: dict[date, str],
    now: datetime | None = None,
) -> int:
    """Validate HR policy rules for leave (kind=1) or remote work (kind=2).

    Raises:
        ValueError: With a French user-facing explanation when any rule is violated.
    """
    if type(kind) is not int or kind not in (1, 2):
        raise ValueError("Type de demande invalide.")
    employee = conn.execute("SELECT balance, active FROM employees WHERE id=?", (employee_id,)).fetchone()
    if employee is None or not employee["active"]:
        raise ValueError("Employé inconnu ou inactif.")
    current_time = now or datetime.now()
    first_date = date.fromisoformat(start_str)
    last_date = date.fromisoformat(end_str)
    if not 0 <= (last_date - first_date).days < 366 or first_date < current_time.date():
        raise ValueError("Choisissez une période à venir de moins d’un an.")
    overlap = conn.execute(
        "SELECT 1 FROM req WHERE emp=? AND status IN ('Acceptée','En attente') AND start<=? AND end>=?",
        (employee_id, last_date.isoformat(), first_date.isoformat()),
    ).fetchone()
    if overlap:
        raise ValueError("Cette période chevauche une demande existante.")
    days = working_days(first_date, last_date, holidays)
    if not days:
        raise ValueError("Aucun jour ouvré sur cette période.")

    if kind == 1:
        # Policy §1: 10 working days notice and sufficient available balance.
        notice_days = working_days(current_time.date(), days[0] - timedelta(days=1), holidays)
        if len(notice_days) < 10:
            raise ValueError("Prévoyez 10 jours ouvrés de préavis pour les congés (§ 1).")
        reserved = conn.execute(
            "SELECT coalesce(sum(days), 0) FROM req WHERE emp=? AND kind=1 AND status='En attente'",
            (employee_id,),
        ).fetchone()[0]
        if reserved + len(days) > employee["balance"]:
            raise ValueError("Solde insuffisant après prise en compte des congés en attente.")
    else:
        # Policy §2: 48-hour notice and max 2 remote-work days per ISO week.
        if datetime.combine(days[0], time(9)) < current_time + timedelta(hours=48):
            raise ValueError("Prévenez les RH 48 heures avant le début du télétravail (§ 2).")
        week_counts: Counter[tuple[int, int]] = Counter(d.isocalendar()[:2] for d in days)
        existing = conn.execute(
            "SELECT start, end FROM req WHERE emp=? AND kind=2 AND status IN ('Acceptée','En attente')",
            (employee_id,),
        )
        for existing_start, existing_end in existing:
            for d in working_days(
                date.fromisoformat(existing_start),
                date.fromisoformat(existing_end),
                holidays,
            ):
                iso_week = d.isocalendar()[:2]
                if iso_week in week_counts:
                    week_counts[iso_week] += 1
        if max(week_counts.values()) > 2:
            raise ValueError(
                "Deux jours de télétravail maximum par semaine (§ 2), demandes en attente incluses."
            )
    return len(days)
