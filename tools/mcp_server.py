"""Local stdio MCP server exposing SQLite-backed HR tools."""
from __future__ import annotations
import json, os, sqlite3, secrets
from functools import wraps
from datetime import datetime
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from config import DB_EXPORT_DIR, HOLIDAYS_PATH, POLICY_PATH, RAG_INDEX_PATH
from server.database import connect_db, export_db_snapshot
from tools.policy_retriever import retrieve_policy
from tools.work_calendar import working_days, validate_request_rules as _validate_rules, load_holidays

mcp = FastMCP("lumen-rh")
DB = os.getenv("DATABASE") or str(Path(__file__).resolve().parents[1] / "lumen.db")

def _ensure_schema():
    with connect_db(DB) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS employees(id TEXT PRIMARY KEY, name TEXT, role TEXT, balance INTEGER, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS req(id INTEGER PRIMARY KEY, emp TEXT, kind INTEGER, start TEXT, end TEXT, status TEXT, days INTEGER);
        CREATE TABLE IF NOT EXISTS drafts(token TEXT PRIMARY KEY, emp TEXT, expires REAL, kind INTEGER, start TEXT, end TEXT);
        CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY, emp TEXT, thread TEXT, question TEXT, reply TEXT);
        """)

_ensure_schema()

def safe_tool(function):
    """Convert tool exceptions to JSON data so one bad call cannot kill stdio."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            result = function(*args, **kwargs)
            json.dumps(result, ensure_ascii=False, default=str)
            return result
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}
    wrapped.__name__ = function.__name__
    wrapped.__doc__ = function.__doc__
    return mcp.tool()(wrapped)

@safe_tool
def search_policy(query: str, top_k: int = 2): return retrieve_policy(str(query or ""), top_k=max(1, int(top_k or 2)))

@safe_tool
def get_current_date():
    now = datetime.now().astimezone(); return {"date": now.date().isoformat(), "time": now.isoformat(), "weekday": now.strftime("%A"), "iso_week": now.isocalendar().week}

@safe_tool
def get_leave_balance(emp_id: str):
    emp_id = str(emp_id or "").strip()
    with connect_db(DB) as c:
        e = c.execute("SELECT id,name,balance,active FROM employees WHERE id=?", (emp_id,)).fetchone()
        if not e: return {"error": "Employé introuvable"}
        r = c.execute("SELECT COUNT(*) count, COALESCE(SUM(days),0) days FROM req WHERE emp=? AND status='En attente'", (emp_id,)).fetchone()
        return {**dict(e), "pending_requests": int(r[0]), "pending_days": int(r[1])}

@safe_tool
def list_employee_requests(emp_id: str):
    emp_id = str(emp_id or "").strip()
    with connect_db(DB) as c:
        return [{**dict(r), "reference": f"RH-{int(r['id']):03d}"} for r in c.execute("SELECT id,kind,start,end,status,days FROM req WHERE emp=? ORDER BY id ASC", (emp_id,))]

def _days(start_date, end_date):
    from datetime import date
    return working_days(date.fromisoformat(start_date), date.fromisoformat(end_date), load_holidays(Path(os.getenv("HOLIDAYS_PATH", str(HOLIDAYS_PATH)))))

@safe_tool
def count_working_days(start_date: str, end_date: str): return {"working_days": len(_days(start_date, end_date))}

@safe_tool
def validate_request_rules(emp_id: str, kind: int, start_date: str, end_date: str):
    emp_id = str(emp_id or "").strip()
    kind = int(kind)
    if kind not in (1, 2): return {"valid": False, "error": "Le type doit être 1 ou 2.", "working_days": 0}
    try:
        days = _days(start_date, end_date)
        with connect_db(DB) as conn:
            _validate_rules(conn, emp_id, kind, start_date, end_date, load_holidays(Path(os.getenv("HOLIDAYS_PATH", str(HOLIDAYS_PATH)))))
        return {"valid": True, "error": None, "working_days": len(days)}
    except (ValueError, TypeError) as exc: return {"valid": False, "error": str(exc), "working_days": 0}

@safe_tool
def create_request_draft(emp_id: str, kind: int, start_date: str, end_date: str):
    emp_id = str(emp_id or "").strip()
    kind = int(kind)
    result = validate_request_rules(emp_id, kind, start_date, end_date)
    if not result["valid"]: return result
    token = secrets.token_urlsafe(18); expires_in_minutes = 10; expires = datetime.now().timestamp() + expires_in_minutes * 60
    with connect_db(DB) as c:
        c.execute("INSERT INTO drafts VALUES(?,?,?,?,?,?)", (token, emp_id, expires, kind, start_date, end_date)); export_db_snapshot(c, DB_EXPORT_DIR)
    return {"token": token, "kind": kind, "label": "Congés payés" if kind == 1 else "Télétravail", "start_date": start_date, "end_date": end_date, "working_days": result["working_days"], "expires_in_minutes": expires_in_minutes, "expires_at": datetime.fromtimestamp(expires).strftime("%d/%m/%Y à %H:%M")}

@safe_tool
def resolve_request_draft(emp_id: str, token: str, confirmed: bool):
    emp_id = str(emp_id or "").strip(); token = str(token or "").strip()
    confirmed = confirmed is True or str(confirmed).lower() in {"true", "1", "yes", "oui"}
    with connect_db(DB) as c:
        d = c.execute("SELECT * FROM drafts WHERE token=? AND emp=?", (token, emp_id)).fetchone()
        if not d or float(d[2]) < datetime.now().timestamp(): return {"confirmed": False, "error": "Brouillon expiré ou introuvable."}
        c.execute("DELETE FROM drafts WHERE token=?", (token,))
        if not confirmed: export_db_snapshot(c, DB_EXPORT_DIR); return {"confirmed": False, "reference": None}
        days = len(_days(d[4], d[5]))
        cur = c.execute("INSERT INTO req VALUES(NULL,?,?,?,?,?,?)", (emp_id, d[3], d[4], d[5], "En attente", days)); export_db_snapshot(c, DB_EXPORT_DIR)
        return {"confirmed": True, "reference": f"RH-{cur.lastrowid:03d}", "start_date": d[4], "end_date": d[5], "working_days": days}

@safe_tool
def cancel_request(emp_id: str, request_id: int):
    emp_id = str(emp_id or "").strip()
    request_id = int(request_id)
    with connect_db(DB) as c:
        cur = c.execute("UPDATE req SET status='Annulée' WHERE id=? AND emp=? AND status='En attente'", (request_id, emp_id)); export_db_snapshot(c, DB_EXPORT_DIR)
        return {"updated": cur.rowcount > 0, "status": "Annulée" if cur.rowcount else "Inchangée"}

if __name__ == "__main__": mcp.run(transport="stdio")
