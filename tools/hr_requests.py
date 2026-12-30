"""Transactional operations for requests and confirmation drafts."""

import secrets
import time
from datetime import datetime, timezone

from tools.work_calendar import validate_request_rules

LABELS = {1: "Congés payés", 2: "Télétravail"}
DRAFT_TTL = 600


def list_employee_requests(conn, emp_id):
    rows = conn.execute("SELECT * FROM req WHERE emp=? ORDER BY id DESC", (emp_id,))
    return [{**dict(row), "reference": f"RH-{row['id']:03d}", "type": LABELS.get(row["kind"])}
            for row in rows]


def create_request_draft(conn, emp_id, kind, start_date, end_date, holidays):
    try:
        days = validate_request_rules(conn, emp_id, kind, start_date, end_date, holidays)
    except ValueError as exc:
        return {"valid": False, "error": str(exc)}
    token = secrets.token_urlsafe(24)
    expires = time.time() + DRAFT_TTL
    conn.execute("DELETE FROM drafts WHERE expires<=?", (time.time(),))
    conn.execute("INSERT INTO drafts(token,emp,expires,kind,start,end) VALUES(?,?,?,?,?,?)", (token, emp_id, expires, kind, start_date, end_date))
    return {"token": token, "kind": kind, "label": LABELS[kind], "start_date": start_date,
            "end_date": end_date, "working_days": days,
            "expires_at": datetime.fromtimestamp(expires, timezone.utc).isoformat()}


def resolve_request_draft(conn, emp_id, token, confirmed, holidays):
    draft = conn.execute(
        "SELECT * FROM drafts WHERE token=? AND emp=? AND expires>?", (token, emp_id, time.time())
    ).fetchone()
    if draft is None:
        return {"error": "Confirmation expirée ou déjà utilisée."}
    conn.execute("DELETE FROM drafts WHERE token=? AND emp=?", (token, emp_id))
    if not confirmed:
        return {"confirmed": False, "reference": None}
    kind, start, end = draft["kind"], draft["start"], draft["end"]
    try:
        days = validate_request_rules(conn, emp_id, kind, start, end, holidays)
    except ValueError as exc:
        return {"confirmed": False, "reference": None, "error": str(exc)}
    request_id = conn.execute(
        "INSERT INTO req VALUES(NULL,?,?,?,?,'En attente',?)", (emp_id, kind, start, end, days)
    ).lastrowid
    return {"confirmed": True, "reference": f"RH-{request_id:03d}", "status": "En attente",
            "kind": kind, "start_date": start, "end_date": end, "working_days": days}


def cancel_request(conn, emp_id, request_id):
    changed = conn.execute(
        "UPDATE req SET status='Annulée' WHERE id=? AND emp=? AND status='En attente'",
        (request_id, emp_id),
    ).rowcount
    if not changed:
        return {"error": "Aucune demande en attente ne correspond à cette référence."}
    return {"id": request_id, "reference": f"RH-{request_id:03d}", "status": "Annulée"}

