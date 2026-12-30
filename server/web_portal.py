"""Full Lumen HR web portal (SQLite persistence, auth/sessions, static UI, Groq API)."""

from __future__ import annotations

import csv
import json
import os
import mimetypes
import re
import secrets
import time
from contextlib import closing
from datetime import datetime, timezone
from urllib.parse import urlsplit
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from typing import Any

from config import EVAL_MODELS, MESURES_DIR, RESULTATS_DIR, STATIC_DIR, Settings, load_settings
from console_logger import log_event
from evaluation.judge import CALIBRATION_FILE, run_calibration
from evaluation.langsmith_sync import get_configured_project_url, get_langsmith_status, sync_datasets, sync_results
from evaluation.runner import run_matrix
from evaluation.store import check_results_writable, get_results_dir, list_history, load_calibration, load_experiments
from llm.llm_provider import GroqAPIError, GroqQuotaError, MissingAPIKeyError
from server.api_server import APIHandler, handle_api_payload
from server.database import connect_db, export_db_snapshot, fetch_rows, init_db
from tools.hr_requests import LABELS
from tools.leave_balance import get_leave_balance
from tools.tool_registry import ToolBundle, create_all_tools

settings: Settings = load_settings()
tools: ToolBundle = create_all_tools()

db_path: str = settings.database_path
employee_password: str = settings.rh_employee_password
admin_password: str = settings.rh_admin_password
api_key: str = settings.rh_api_key

_sessions: dict[str, tuple[str, float]] = {}
_sessions_lock = Lock()
_eval_lock = Lock()
_eval_running: bool = False
_eval_error: str | None = None
_eval_kind: str | None = None
_eval_results: dict[str, Any] = {"calibration": None, "experiments": None}

_STATIC_FILES: dict[str, str] = {
    "/": "index.html",
    "/ui.js": "ui.js",
    "/ui.css": "ui.css",
    "/admin.js": "admin.js",
    "/lina.png": "lina.png",
}


class AuthForbiddenError(Exception):
    """Raised when an authenticated or unauthenticated caller lacks RBAC permission."""


def init_portal_db() -> None:
    """Initialize SQLite schema and demo seed rows."""
    init_db(db_path)


def _require(condition: Any, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _read_csv_safe(path: Path) -> list[dict[str, str]]:
    """Read a semicolon-delimited CSV file, returning [] when missing or unreadable."""
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8-sig") as handle:
            return list(csv.DictReader(handle, delimiter=";"))
    except OSError:
        return []


def dispatch(route: str, payload: dict[str, Any], is_admin: bool = False, *, is_api: bool = False) -> dict[str, Any]:
    """Handle authenticated portal actions against SQLite and the HR workflow."""
    employee_id = payload.get("emp", "E01") if is_api else "E01"
    if route in ("/question", "/cancel"):
        return handle_api_payload(payload, database=db_path, emp=employee_id, cancel=route == "/cancel")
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
            drafts = [
                {"thread": row["thread"], "token": row["token"], "label": LABELS.get(row["kind"]),
                 "start_date": row["start"], "end_date": row["end"],
                 "expires_at": datetime.fromtimestamp(row["expires"], timezone.utc).isoformat()}
                for row in conn.execute(
                    "SELECT * FROM drafts WHERE emp=? AND thread IS NOT NULL AND expires>? ORDER BY rowid",
                    (employee_id, time.time()),
                )
            ]
            balance = get_leave_balance(conn, employee_id)
            return {
                "drafts": drafts,
                "leave": {key: balance[key] for key in ("balance", "pending_days", "available_days")},
                "feries": {str(day): name for day, name in tools.holidays.items()},
                "role": "employee",
                "user": dict(current_employee()),
                "requests": fetch_rows(conn, "SELECT * FROM req WHERE emp=? ORDER BY id DESC", (employee_id,)),
                "history": fetch_rows(conn, "SELECT * FROM chat WHERE emp=? AND thread<>'' ORDER BY id", (employee_id,)),
                "policy": tools.policy_sections[1:],
                "groq_configured": settings.groq_configured,
                "groq_model": settings.groq_model,
            }

        if route == "/admin":
            if not is_admin:
                raise AuthForbiddenError()
            conn.execute("BEGIN IMMEDIATE")
            before = conn.total_changes
            if "employee" in payload:
                emp = payload["employee"]
                ident = emp.get("id")
                if not ident:
                    existing = [int(row["id"][1:]) for row in conn.execute("SELECT id FROM employees")
                                if re.fullmatch(r"E[0-9]{2,5}", row["id"])]
                    ident = f"E{max(existing, default=0) + 1:02d}"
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
            conn.commit()
            if conn.total_changes != before:
                export_db_snapshot(conn)
            return {
                "employees": fetch_rows(conn, "SELECT * FROM employees ORDER BY id"),
                "requests": fetch_rows(
                    conn,
                    "SELECT req.*, name FROM req JOIN employees ON emp=employees.id ORDER BY req.id DESC",
                ),
            }

        raise ValueError("Route inconnue.")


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
        request_path = urlsplit(self.path).path
        if request_path == "/langsmith/status":
            if self._get_session_role() != "admin":
                self.send_json(403, {"error": "Accès interdit."})
                return
            try:
                self.send_json(200, get_langsmith_status())
            except Exception as exc:
                log_event("ERREUR", f"[LANGSMITH] Statut : {exc}")
                self.send_json(200, {"status": "error", "error": str(exc)})
            return
        if request_path == "/admin.js" and self._get_session_role() != "admin":
            self.send_json(403, {"error": "Accès interdit."})
            return
        filename = _STATIC_FILES.get(request_path)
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
        global _eval_running, _eval_error, _eval_kind, _eval_results
        try:
            is_api_call = secrets.compare_digest(
                self.headers.get("X-API-Key", "").encode(),
                api_key.encode(),
            )
            host_header = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            public_domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "")
            same_origin = (
                origin == f"http://{host_header}"
                and host_header.split(":")[0] in ("127.0.0.1", "localhost")
            ) or (
                bool(public_domain)
                and host_header == public_domain
                and origin == f"https://{public_domain}"
            )
            is_local_ui = same_origin and self.headers.get("X-Lumen") == "demo"
            if not is_api_call and not is_local_ui:
                raise AuthForbiddenError()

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
                    log_event("AUTH", f"Échec de connexion : identifiant={username or '?'} | raison=identifiants invalides")
                    self.send_json(401, {"error": "Identifiant ou mot de passe incorrect."})
                    return
                self._set_session_role(record[0])
                log_event("AUTH", f"Connexion réussie : utilisateur={username} | rôle={'RH_ADMIN' if record[0]=='admin' else 'RH_EMPLOYEE'}")
                self.send_json(200, {"role": record[0]})
                return

            if self.path == "/logout":
                self._set_session_role(None)
                log_event("AUTH", f"Déconnexion : rôle={role or 'anonyme'}")
                self.send_json(200, {})
                return

            if is_api_call:
                is_admin_key = secrets.compare_digest(
                    self.headers.get("X-Admin", "").encode(),
                    admin_password.encode(),
                )
                role = "admin" if is_admin_key else "employee"

            if not role:
                log_event("AUTH", f"Accès refusé (401) sur POST {self.path} | raison=non authentifié")
                self.send_json(401, {"error": "Veuillez vous connecter."})
                return

            allowed = {
                "employee": ("/state", "/question", "/cancel"),
                "admin": ("/admin", "/state", "/eval/state", "/eval/calibrate", "/eval/run", "/langsmith/sync-datasets", "/langsmith/sync-results"),
            }
            if self.path not in allowed[role]:
                log_event("AUTH", f"Accès refusé (403) sur POST {self.path} | rôle={role} | raison=route non autorisée")
                raise AuthForbiddenError()

            if self.path == "/eval/state":
                cal_cases = json.loads(CALIBRATION_FILE.read_text(encoding="utf-8")) if CALIBRATION_FILE.exists() else []
                with _eval_lock:
                    calibration = _eval_results["calibration"]
                    experiments = _eval_results["experiments"]
                    eval_running = _eval_running
                    eval_kind = _eval_kind
                    eval_error = _eval_error
                self.send_json(
                    200,
                    {
                        "langsmith_configured": settings.langsmith_configured,
                        "langsmith_project": settings.langsmith_project,
                        "judge_model": settings.judge_model,
                        "eval_models": list(EVAL_MODELS),
                        "calibration_cases": cal_cases,
                        "calibration": calibration,
                        "experiments": experiments,
                        "eval_running": eval_running,
                        "eval_kind": eval_kind,
                        "eval_error": eval_error,
                        "history": list_history(),
                    },
                )
                return

            if self.path == "/eval/calibrate":
                with _eval_lock:
                    if _eval_running:
                        self.send_json(409, {"error": "Une évaluation est déjà en cours."})
                        return
                    _eval_running = True
                    _eval_kind = "calibration"
                    _eval_error = None

                def _bg_calibration() -> None:
                    global _eval_running, _eval_error, _eval_kind, _eval_results
                    try:
                        result = run_calibration(judge_model=payload.get("judge_model"))
                        with _eval_lock:
                            _eval_results["calibration"] = result
                    except Exception as exc:
                        _eval_error = str(exc)
                        log_event("ERREUR", f"Calibration : {exc}")
                    finally:
                        with _eval_lock:
                            _eval_running = False
                            _eval_kind = None

                import threading
                threading.Thread(target=_bg_calibration, daemon=True).start()
                self.send_json(202, {"started": True})
                return

            if self.path == "/eval/run":
                with _eval_lock:
                    if _eval_running:
                        self.send_json(409, {"error": "Une évaluation est déjà en cours."})
                        return
                    _eval_running = True
                    _eval_kind = "evaluation"
                    _eval_error = None

                config_id = payload.get("config_id") or None
                limit = int(payload["limit"]) if payload.get("limit") else None

                def _bg_eval() -> None:
                    global _eval_running, _eval_error, _eval_kind, _eval_results
                    try:
                        with _eval_lock:
                            initial_results = _eval_results.get("experiments")

                        def _on_progress(result: dict[str, Any]) -> None:
                            with _eval_lock:
                                _eval_results["experiments"] = result

                        result = run_matrix(
                            config_id=config_id,
                            limit=limit,
                            initial_results=initial_results,
                            progress_callback=_on_progress,
                        )
                        with _eval_lock:
                            _eval_results["experiments"] = result
                    except Exception as exc:
                        _eval_error = str(exc)
                        log_event("ERREUR", f"Évaluation : {exc}")
                    finally:
                        with _eval_lock:
                            _eval_running = False
                            _eval_kind = None

                import threading
                threading.Thread(target=_bg_eval, daemon=True).start()
                self.send_json(202, {"started": True})
                return

            if self.path == "/langsmith/sync-datasets":
                try:
                    self.send_json(200, sync_datasets())
                except Exception as exc:
                    log_event("ERREUR", f"[LANGSMITH] Synchronisation datasets : {exc}")
                    self.send_json(503, {"error": str(exc)})
                return

            if self.path == "/langsmith/sync-results":
                try:
                    self.send_json(200, sync_results())
                except Exception as exc:
                    log_event("ERREUR", f"[LANGSMITH] Synchronisation résultats : {exc}")
                    self.send_json(503, {"error": str(exc)})
                return

            self.send_json(200, dispatch(self.path, payload, role == "admin", is_api=is_api_call))
        except AuthForbiddenError:
            self.send_json(403, {"error": "Accès interdit."})
        except MissingAPIKeyError as exc:
            log_event("ERREUR", f"POST {self.path} | {exc}")
            self.send_json(503, {"error": str(exc)})
        except GroqQuotaError as exc:
            self.send_json(429, {"error": str(exc)})
        except GroqAPIError as exc:
            log_event("ERREUR", f"POST {self.path} | Groq: {exc}")
            self.send_json(503, {"error": f"Groq indisponible : {exc}"})
        except (OSError, RuntimeError) as exc:
            log_event("ERREUR", f"POST {self.path} | {exc}")
            self.send_json(500, {"error": str(exc)[:200]})
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)[:180]})
        except Exception as exc:
            log_event("ERREUR", f"POST {self.path} | {type(exc).__name__}: {exc}")
            self.send_json(400, {"error": "Impossible de traiter la demande."})


def run_portal() -> None:
    """Initialize SQLite and launch the threaded web portal server."""
    init_portal_db()
    writable, results_info = check_results_writable()
    global _eval_results
    _eval_results = {
        "calibration": load_calibration(),
        "experiments": load_experiments(),
    }
    saved_count = sum(value is not None for value in _eval_results.values())
    results_status = (
        f"chargés depuis {get_results_dir()}"
        if saved_count
        else "aucun résultat sauvegardé pour l'instant (normal au premier lancement)"
    )
    print(f"Code E01 : {employee_password}", flush=True)
    print(f"Code RH : {admin_password}", flush=True)
    print(f"Clé API : {api_key}", flush=True)
    log_event(
        "STARTUP",
        f"Prêt sur http://{settings.bind_host}:{settings.port} | "
        f"GROQ_MODEL={settings.groq_model} | JUDGE_MODEL={settings.judge_model} | "
        f"LangSmith={'actif (' + settings.langsmith_project + ')' if settings.langsmith_configured else 'désactivé'} | "
        f"results_dir={'OK (' + results_info + ')' if writable else 'ERREUR: ' + results_info} | "
        f"résultats={results_status}",
    )
    if settings.langsmith_configured:
        log_event("LANGSMITH", f"URL configurée : {get_configured_project_url()}")
    ThreadingHTTPServer((settings.bind_host, settings.port), PortalHandler).serve_forever()


if __name__ == "__main__":
    run_portal()
