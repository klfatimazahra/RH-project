"""Full Lumen HR web portal (SQLite persistence, auth/sessions, static UI, Groq API)."""

from __future__ import annotations

import csv
import json
import mimetypes
import re
import secrets
import time
from contextlib import closing
from datetime import date
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from typing import Any

from config import MESURES_DIR, RESULTATS_DIR, STATIC_DIR, Settings, load_settings
from graph.hr_workflow import build_hr_workflow
from llm.llm_provider import GroqAPIError, MissingAPIKeyError
from nodes.response_schema import format_answer
from server.api_server import APIHandler
from server.database import connect_db, fetch_rows, init_db
from tools.tool_registry import ToolBundle, create_all_tools

settings: Settings = load_settings()
tools: ToolBundle = create_all_tools()
workflow = build_hr_workflow(tools=tools, settings=settings)

db_path: str = settings.database_path
employee_password: str = settings.rh_employee_password
admin_password: str = settings.rh_admin_password
api_key: str = settings.rh_api_key

_sessions: dict[str, tuple[str, float]] = {}
_sessions_lock = Lock()

_STATIC_FILES: dict[str, str] = {
    "/": "index.html",
    "/ui.js": "ui.js",
    "/ui.css": "ui.css",
    "/admin.js": "admin.js",
    "/lina.png": "lina.png",
}


def init_portal_db() -> None:
    """Initialize SQLite schema and demo seed rows."""
    init_db(db_path, tools.get_leave_balance)


def _require(condition: Any, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _count_working_days(start_str: str, end_str: str) -> int:
    start_date, end_date = date.fromisoformat(start_str), date.fromisoformat(end_str)
    _require(0 <= (end_date - start_date).days < 366, "Vérifiez les dates et la durée de la demande.")
    count = len(tools.working_days(start_date, end_date))
    _require(count > 0, "Choisissez au moins un jour ouvré.")
    return count


def _read_csv_safe(path: Path) -> list[dict[str, str]]:
    """Read a semicolon-delimited CSV file, returning [] when missing or unreadable."""
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8-sig") as handle:
            return list(csv.DictReader(handle, delimiter=";"))
    except OSError:
        return []


def dispatch(route: str, payload: dict[str, Any], is_admin: bool = False) -> dict[str, Any]:
    """Handle authenticated portal actions against SQLite and the HR workflow."""
    employee_id = "E01"
    with closing(connect_db(db_path)) as conn, conn:
        def current_employee():
            return conn.execute("SELECT * FROM employees WHERE id=?", (employee_id,)).fetchone()

        if route == "/state":
            if is_admin:
                return {
                    "role": "admin",
                    "user": {"name": "Service RH", "role": "Administration"},
                    "bench": _read_csv_safe(MESURES_DIR / "comparatif.csv"),
                    "scores": _read_csv_safe(RESULTATS_DIR / "comparatif.csv"),
                }
            return {
                "feries": {str(day): name for day, name in tools.holidays.items()},
                "role": "employee",
                "user": dict(current_employee()),
                "requests": fetch_rows(conn, "SELECT * FROM req WHERE emp=? ORDER BY id DESC", (employee_id,)),
                "history": fetch_rows(conn, "SELECT * FROM chat WHERE emp=? ORDER BY id", (employee_id,)),
                "policy": tools.policy_sections[1:],
                "groq_configured": settings.groq_configured,
                "groq_model": settings.groq_model,
            }

        if route == "/admin":
            if not is_admin:
                raise PermissionError()
            conn.execute("BEGIN IMMEDIATE")
            if "employee" in payload:
                emp = payload["employee"]
                ident = emp.get("id") or "E%02d" % (
                    1 + conn.execute("SELECT count(*) FROM employees").fetchone()[0]
                )
                _require(
                    re.fullmatch(r"E[0-9]{2,5}", ident)
                    and 0 <= int(emp["balance"]) <= 365
                    and str(emp["name"]).strip()
                    and str(emp["role"]).strip(),
                    "Profil incomplet ou solde invalide.",
                )
                conn.execute(
                    "INSERT OR REPLACE INTO employees VALUES(?,?,?,?,?)",
                    (
                        ident,
                        str(emp["name"])[:50],
                        str(emp["role"])[:45],
                        int(emp["balance"]),
                        1 if ident == "E01" else int(bool(emp.get("active"))),
                    ),
                )
            if "decision" in payload:
                req = conn.execute(
                    "SELECT * FROM req WHERE id=? AND status='En attente'",
                    (payload["id"],),
                ).fetchone()
                _require(
                    req and payload["decision"] in ("Acceptée", "Refusée"),
                    "Demande déjà traitée.",
                )
                if payload["decision"] == "Acceptée" and int(req["kind"]) == 1:
                    updated = conn.execute(
                        "UPDATE employees SET balance=balance-? WHERE id=? AND balance>=?",
                        (req["days"], req["emp"], req["days"]),
                    ).rowcount
                    _require(updated, "Solde insuffisant.")
                conn.execute("UPDATE req SET status=? WHERE id=?", (payload["decision"], req["id"]))
            return {
                "employees": fetch_rows(conn, "SELECT * FROM employees ORDER BY id"),
                "requests": fetch_rows(
                    conn,
                    "SELECT req.*, name FROM req JOIN employees ON emp=employees.id ORDER BY req.id DESC",
                ),
            }

        if route == "/cancel":
            updated = conn.execute(
                "UPDATE req SET status='Annulée' WHERE id=? AND emp=? AND status='En attente'",
                (payload["id"], employee_id),
            ).rowcount
            _require(updated, "Annulation impossible.")
            return {"ok": True}

        _require(route == "/question", "Route inconnue.")
        thread = str(payload.get("thread", ""))[:60]

        if "token" in payload:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM drafts WHERE token=? AND emp=?",
                (payload["token"], employee_id),
            ).fetchone()
            _require(row and time.time() < row["expires"], "Confirmation expirée ou déjà utilisée.")
            conn.execute("DELETE FROM drafts WHERE token=?", (payload["token"],))

            logged_question = "Annuler"
            message = "Demande annulée."
            if payload.get("confirmer") is True:
                logged_question = "Confirmer"
                start_str, end_str, kind = row["start"], row["end"], int(row["kind"])
                days_count = _count_working_days(start_str, end_str)
                tools.validate_request_rules(conn, employee_id, kind, start_str, end_str)
                _require(start_str >= date.today().isoformat(), "Choisissez une période à venir.")
                overlap = conn.execute(
                    "SELECT 1 FROM req WHERE emp=? AND status IN ('Acceptée','En attente') "
                    "AND start<=? AND end>=?",
                    (employee_id, end_str, start_str),
                ).fetchone()
                _require(not overlap, "Cette période chevauche une demande existante.")
                _require(kind == 2 or days_count <= current_employee()["balance"], "Solde insuffisant.")
                req_id = conn.execute(
                    "INSERT INTO req VALUES(NULL,?,?,?,?,'En attente',?)",
                    (employee_id, kind, start_str, end_str, days_count),
                ).lastrowid
                message = f"Demande RH-{req_id:03d} enregistrée. Elle attend la validation du service RH."
            result = format_answer({"route": "action"}, message, 4, 1.0)
        else:
            logged_question = str(payload.get("question", "")).strip()
            _require(0 < len(logged_question) <= 600, "Saisissez une question courte.")

            use_llm = bool(payload.get("use_llm", False))
            version = int(payload.get("version", settings.prompt_version))
            _require(version in (1, 2), "Version de prompt invalide (1 ou 2).")
            use_rag = payload.get("rag") is True

            result = workflow.invoke(
                {
                    "q": logged_question,
                    "use_llm": use_llm,
                    "version": version,
                    "rag": use_rag,
                    "balance": current_employee()["balance"],
                }
            )
            if "token" in result:
                tok = result["token"]
                draft = tools.request_store.pop_draft(tok)
                if draft is not None:
                    expiry, _, start_str, end_str = draft
                    kind = result["section_citee"]
                    days_count = _count_working_days(start_str, end_str)
                    conn.execute("DELETE FROM drafts WHERE expires<?", (time.time(),))
                    conn.execute(
                        "INSERT INTO drafts VALUES(?,?,?,?,?,?)",
                        (tok, employee_id, expiry, kind, start_str, end_str),
                    )
                    result["reponse"] += f" ({days_count} j ouvrés)"

            if use_llm and result["intention"] == "question" and not result["reponse"].startswith("Votre solde"):
                result["mode"] = f"Groq · {settings.groq_model} · V{version}"
            else:
                result["mode"] = "Règles et outils"

        if thread:
            safe_reply = {k: v for k, v in result.items() if k != "token"}
            conn.execute(
                "INSERT INTO chat VALUES(NULL,?,?,?,?)",
                (employee_id, thread, logged_question, json.dumps(safe_reply, ensure_ascii=False)),
            )
        return result


class PortalHandler(APIHandler):
    """HTTP handler serving the Lumen web UI, session auth, and JSON API routes."""

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        if hasattr(self, "cookie_out"):
            self.send_header("Set-Cookie", self.cookie_out)
        super().end_headers()

    def _get_session_role(self) -> str | None:
        jar = SimpleCookie(self.headers.get("Cookie", ""))
        self._session_id = jar["lumen"].value if "lumen" in jar else ""
        now = time.monotonic()
        with _sessions_lock:
            for sid in [k for k, (_, exp) in _sessions.items() if exp <= now]:
                _sessions.pop(sid, None)
            return _sessions.get(self._session_id, (None, 0.0))[0]

    def _set_session_role(self, role: str | None = None) -> None:
        new_sid = secrets.token_urlsafe(32) if role else ""
        with _sessions_lock:
            _sessions.pop(getattr(self, "_session_id", ""), None)
            if role:
                _sessions[new_sid] = (role, time.monotonic() + 3600)
        max_age = 3600 if role else 0
        self.cookie_out = f"lumen={new_sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"

    def do_GET(self) -> None:
        if self.path == "/admin.js" and self._get_session_role() != "admin":
            self.send_json(403, {"error": "Accès interdit."})
            return
        filename = _STATIC_FILES.get(self.path)
        if not filename:
            self.send_json(404, {"error": "Page introuvable."})
            return
        asset_path = STATIC_DIR / filename
        if not asset_path.exists():
            self.send_json(404, {"error": f"Ressource introuvable : {filename}"})
            return
        body = asset_path.read_bytes()
        mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", mime_type)
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        try:
            is_api_call = secrets.compare_digest(
                self.headers.get("X-API-Key", "").encode(),
                api_key.encode(),
            )
            host_header = self.headers.get("Host", "")
            is_local_ui = (
                self.headers.get("Origin") == f"http://{host_header}"
                and host_header.split(":")[0] in ("127.0.0.1", "localhost")
                and self.headers.get("X-Lumen") == "demo"
            )
            if not is_api_call and not is_local_ui:
                raise PermissionError()

            content_length = int(self.headers.get("Content-Length", "0"))
            _require(0 < content_length < 8192, "Taille invalide.")
            payload = json.loads(self.rfile.read(content_length))
            role = self._get_session_role()

            if self.path == "/login":
                username = str(payload.get("login", "")).strip().upper()
                credentials = {
                    "ADMIN": ("admin", admin_password),
                    "E01": ("employee", employee_password),
                }
                record = credentials.get(username)
                if not record or not secrets.compare_digest(
                    str(payload.get("password", "")).encode(),
                    record[1].encode(),
                ):
                    self.send_json(401, {"error": "Identifiant ou mot de passe incorrect."})
                    return
                self._set_session_role(record[0])
                self.send_json(200, {"role": record[0]})
                return

            if self.path == "/logout":
                self._set_session_role(None)
                self.send_json(200, {})
                return

            if is_api_call:
                is_admin_key = secrets.compare_digest(
                    self.headers.get("X-Admin", "").encode(),
                    admin_password.encode(),
                )
                role = "admin" if is_admin_key else "employee"

            if not role:
                self.send_json(401, {"error": "Veuillez vous connecter."})
                return

            allowed = {"employee": ("/state", "/question", "/cancel"), "admin": ("/admin", "/state")}
            if self.path not in allowed[role]:
                raise PermissionError()

            self.send_json(200, dispatch(self.path, payload, role == "admin"))
        except PermissionError:
            self.send_json(403, {"error": "Accès interdit."})
        except MissingAPIKeyError as exc:
            self.send_json(503, {"error": str(exc)})
        except GroqAPIError as exc:
            self.send_json(503, {"error": f"Groq indisponible : {exc}"})
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)[:180]})
        except Exception:
            self.send_json(400, {"error": "Impossible de traiter la demande."})


def run_portal() -> None:
    """Initialize SQLite and launch the threaded web portal server."""
    init_portal_db()
    print(f"Code E01 : {employee_password}", flush=True)
    print(f"Code RH : {admin_password}", flush=True)
    print(f"Clé API : {api_key}", flush=True)
    print(
        f"Groq model: {settings.groq_model} | "
        f"GROQ_API_KEY: {'configured' if settings.groq_configured else 'MISSING (rules-only mode until .env is set)'}",
        flush=True,
    )
    print(f"Portal listening on http://{settings.bind_host}:{settings.port}", flush=True)
    ThreadingHTTPServer((settings.bind_host, settings.port), PortalHandler).serve_forever()


if __name__ == "__main__":
    run_portal()
