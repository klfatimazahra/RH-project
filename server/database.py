"""SQLite connection helper, schema initialization, and initial demo seed data."""

from __future__ import annotations

import sqlite3
import csv
import json
import os
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from config import DB_EXPORT_DIR


def connect_db(db_path: str) -> sqlite3.Connection:
    """Open a SQLite connection configured with row dict access and safe timeout."""
    target = Path(db_path)
    if target.parent and str(target.parent) != ".":
        target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def export_db_snapshot(conn: sqlite3.Connection, export_dir: str | Path = DB_EXPORT_DIR) -> None:
    """Atomically export the runtime tables for volume-level inspection."""
    target = Path(export_dir); target.mkdir(parents=True, exist_ok=True)
    for table in ("employees", "req", "drafts", "chat"):
        rows = conn.execute(f"SELECT * FROM {table}").fetchall()
        columns = [d[0] for d in conn.execute(f"SELECT * FROM {table} LIMIT 0").description or []]
        tmp = target / f"{table}.csv.tmp"
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh); writer.writerow(columns); writer.writerows([tuple(row) for row in rows])
        tmp.replace(target / f"{table}.csv")


def fetch_chat_history(conn: sqlite3.Connection, emp: str, thread: str) -> list[dict[str, str]]:
    history = []
    for row in conn.execute("SELECT question,reply FROM chat WHERE emp=? AND thread=? ORDER BY id ASC", (emp, thread)):
        history.append({"role": "user", "content": row[0]})
        try: reply = json.loads(row[1]); text = reply.get("reponse", row[1]) if isinstance(reply, dict) else row[1]
        except (TypeError, json.JSONDecodeError): text = row[1]
        history.append({"role": "assistant", "content": str(text)})
    return history


def init_db(db_path: str, get_balance: Callable[[str], int]) -> None:
    """Create tables if missing and seed initial employees and demo requests once."""
    with closing(connect_db(db_path)) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS employees(
                id TEXT PRIMARY KEY,
                name TEXT,
                role TEXT,
                balance INTEGER,
                active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS req(
                id INTEGER PRIMARY KEY,
                emp TEXT,
                kind INTEGER,
                start TEXT,
                end TEXT,
                status TEXT,
                days INTEGER
            );
            CREATE TABLE IF NOT EXISTS chat(
                id INTEGER PRIMARY KEY,
                emp TEXT,
                thread TEXT,
                question TEXT,
                reply TEXT
            );
            CREATE TABLE IF NOT EXISTS drafts(
                token TEXT PRIMARY KEY,
                emp TEXT,
                expires REAL,
                kind INTEGER,
                start TEXT,
                end TEXT
            );
            """
        )
        if not conn.execute("SELECT 1 FROM employees").fetchone():
            seed_employees = [
                ("E01", "Lina Amrani", "Designer produit"),
                ("E02", "Yanis Idrissi", "Développeur"),
                ("E03", "Salma Alaoui", "Analyste"),
            ]
            for emp_id, name, role in seed_employees:
                conn.execute(
                    "INSERT INTO employees VALUES(?,?,?,?,1)",
                    (emp_id, name, role, get_balance(emp_id)),
                )

            monday = date.today() - timedelta(days=date.today().weekday())
            seed_requests = [
                ("E01", 1, -19, 2, "Acceptée"),
                ("E01", 2, -12, 1, "Refusée"),
                ("E01", 2, -7, 1, "Acceptée"),
                ("E01", 1, 16, 2, "En attente"),
                ("E02", 2, 10, 1, "En attente"),
            ]
            for emp_id, kind, offset, length, status in seed_requests:
                start = monday + timedelta(days=offset)
                end = start + timedelta(days=length - 1)
                conn.execute(
                    "INSERT INTO req VALUES(NULL,?,?,?,?,?,?)",
                    (emp_id, kind, str(start), str(end), status, length),
                )
        export_db_snapshot(conn, DB_EXPORT_DIR)


def fetch_rows(conn: sqlite3.Connection, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """Execute a SELECT query and return rows as plain dicts with normalized `kind` ints."""
    return [
        {key: (int(val) if key == "kind" else val) for key, val in dict(row).items()}
        for row in conn.execute(sql, args)
    ]
