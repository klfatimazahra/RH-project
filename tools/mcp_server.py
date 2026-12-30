"""Local stdio MCP server for Atelier Lumen."""

from contextlib import closing, contextmanager
from datetime import date, datetime
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from config import DATABASE, DB_EXPORT_DIR
from server.database import connect_db, export_db_snapshot
from tools import hr_requests, work_calendar
from tools.leave_balance import get_leave_balance as read_balance
from tools.policy_retriever import search_policy as retrieve

app = FastMCP("Atelier Lumen")
WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


@contextmanager
def _write_db():
    with closing(connect_db(DATABASE)) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            before = conn.total_changes
            yield conn
        if conn.total_changes != before:
            export_db_snapshot(conn, DB_EXPORT_DIR)


@app.tool()
def search_policy(query: str, top_k: int = 2) -> list[dict]:
    """Recherche les sections pertinentes de la politique RH."""
    return retrieve(query, top_k)


@app.tool()
def get_current_date() -> dict:
    """Renvoie l'heure locale, la date, le jour français et la semaine ISO."""
    now = datetime.now().astimezone()
    return {"date": now.date().isoformat(), "datetime": now.isoformat(),
            "weekday": WEEKDAYS[now.weekday()], "iso_week": now.isocalendar().week,
            "iso_year": now.isocalendar().year}


@app.tool()
def get_leave_balance(emp_id: str) -> dict:
    """Consulte le solde, les congés en attente et le solde disponible."""
    with closing(connect_db(DATABASE)) as conn:
        try:
            return read_balance(conn, emp_id)
        except ValueError as exc:
            return {"error": str(exc)}


@app.tool()
def list_employee_requests(emp_id: str) -> list[dict]:
    """Liste les demandes enregistrées, avec leurs références et statuts."""
    with closing(connect_db(DATABASE)) as conn:
        return hr_requests.list_employee_requests(conn, emp_id)


@app.tool()
def count_working_days(start_date: str, end_date: str) -> dict:
    """Compte les jours ouvrés entre deux dates ISO incluses."""
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if end < start:
            raise ValueError("La date de fin précède celle de début.")
        days = work_calendar.working_days(start, end, work_calendar.load_holidays())
        return {"working_days": len(days)}
    except ValueError as exc:
        return {"error": str(exc)}


@app.tool()
def validate_request_rules(emp_id: str, kind: Annotated[int, Field(strict=True)], start_date: str, end_date: str) -> dict:
    """Vérifie les règles applicables aux congés (1) ou au télétravail (2)."""
    with closing(connect_db(DATABASE)) as conn, conn:
        conn.execute("BEGIN")
        try:
            days = work_calendar.validate_request_rules(
                conn, emp_id, kind, start_date, end_date, work_calendar.load_holidays()
            )
        except ValueError as exc:
            return {"valid": False, "error": str(exc), "working_days": 0}
        return {"valid": True, "error": None, "working_days": days}


@app.tool()
def create_request_draft(emp_id: str, kind: Annotated[int, Field(strict=True)], start_date: str, end_date: str) -> dict:
    """Prépare une demande de congés (1) ou de télétravail (2) à confirmer."""
    with _write_db() as conn:
        return hr_requests.create_request_draft(conn, emp_id, kind, start_date, end_date, work_calendar.load_holidays())


@app.tool()
def resolve_request_draft(emp_id: str, token: str, confirmed: bool) -> dict:
    """Résout un brouillon suite au clic explicite de l'employé."""
    with _write_db() as conn:
        return hr_requests.resolve_request_draft(conn, emp_id, token, confirmed, work_calendar.load_holidays())


@app.tool()
def cancel_request(emp_id: str, request_id: int) -> dict:
    """Annule une demande en attente de l'employé."""
    with _write_db() as conn:
        return hr_requests.cancel_request(conn, emp_id, request_id)


if __name__ == "__main__":
    app.run(transport="stdio")

