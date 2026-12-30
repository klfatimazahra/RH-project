"""SQLite connection helper, schema initialization, and initial demo seed data."""

from __future__ import annotations

import csv
import json
import sqlite3
import tempfile
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from config import BALANCES_PATH, DB_EXPORT_DIR


def connect_db(db_path: str) -> sqlite3.Connection:
    """Open a SQLite connection configured with row dict access and safe timeout."""
    target = Path(db_path)
    if target.parent and str(target.parent) != ".":
        target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str, *, export_dir: Path = DB_EXPORT_DIR) -> None:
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
        conn.execute("BEGIN IMMEDIATE")
        draft_columns = {row["name"] for row in conn.execute("PRAGMA table_info(drafts)")}
        if "thread" not in draft_columns:
            conn.execute("ALTER TABLE drafts ADD COLUMN thread TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS chat_emp_thread ON chat(emp, thread, id)")
        if not conn.execute("SELECT 1 FROM employees").fetchone():
            with BALANCES_PATH.open(encoding="utf-8-sig") as handle:
                balances = {row["id"].strip(): int(row["jours"]) for row in csv.DictReader(handle)}
            seed_employees = [
                ("E01", "Lina Amrani", "Designer produit"),
                ("E02", "Yanis Idrissi", "Développeur"),
                ("E03", "Salma Alaoui", "Analyste"),
            ]
            for emp_id, name, role in seed_employees:
                conn.execute(
                    "INSERT INTO employees VALUES(?,?,?,?,1)",
                    (emp_id, name, role, balances[emp_id]),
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

        conn.commit()
        export_db_snapshot(conn, export_dir)


def export_db_snapshot(conn: sqlite3.Connection, export_dir: Path = DB_EXPORT_DIR) -> None:
    """Export one committed view of SQLite, serializing concurrent publishers."""
    export_dir = Path(export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        for table in ("employees", "req", "drafts", "chat"):
            rows = conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                             dir=export_dir, delete=False) as handle:
                temp = Path(handle.name)
                try:
                    writer = csv.writer(handle)
                    writer.writerow(column[0] for column in rows.description)
                    writer.writerows(rows)
                except BaseException:
                    handle.close()
                    temp.unlink(missing_ok=True)
                    raise
            try:
                temp.replace(export_dir / f"{table}.csv")
            finally:
                temp.unlink(missing_ok=True)


def fetch_conversation_history(conn, emp, thread):
    messages = []
    for row in conn.execute("SELECT question, reply FROM chat WHERE emp=? AND thread=? ORDER BY id ASC",
                            (emp, thread)):
        messages.append({"role": "user", "content": row["question"]})
        try:
            text = json.loads(row["reply"])["reponse"]
        except (ValueError, TypeError, KeyError):
            text = None
        if isinstance(text, str):
            messages.append({"role": "assistant", "content": text})
    return messages


def fetch_rows(conn: sqlite3.Connection, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """Execute a SELECT query and return rows as plain dicts with normalized `kind` ints."""
    return [
        {key: (int(val) if key == "kind" else val) for key, val in dict(row).items()}
        for row in conn.execute(sql, args)
    ]
