"""Lightweight HTTP API server exposing the HR assistant LangGraph workflow."""

from __future__ import annotations

import json
import secrets
from functools import lru_cache
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Lock
from typing import Any

from config import STATIC_DIR, Settings, load_settings
from graph.hr_workflow import build_hr_workflow
from llm.llm_provider import GroqAPIError, GroqQuotaError, MissingAPIKeyError, create_groq_client
from nodes.response_schema import format_answer, parse_content
from prompts.prompt_templates import OUTCOME_PROMPT
from server.database import connect_db, export_db_snapshot, fetch_conversation_history, init_db
from tools.mcp_client import MCPClient
from tools.tool_registry import ToolBundle, create_all_tools

settings: Settings = load_settings()
tools: ToolBundle = create_all_tools()
workflow = build_hr_workflow(tools=tools, settings=settings)


_thread_locks = tuple(Lock() for _ in range(64))


@lru_cache(maxsize=8)
def _services(database):
    bundle = tools if database == settings.database_path else ToolBundle(MCPClient(database))
    return bundle, workflow if bundle is tools else build_hr_workflow(tools=bundle, settings=settings)


def _outcome_reply(client, history, question, outcome):
    if outcome.get("error"):
        instruction = "L'opération a échoué. Explique l'erreur fournie."
    elif outcome.get("confirmed") is False:
        instruction = (
            "L'opération a réussi : le brouillon a été annulé et aucune demande n'a été créée. "
            "L'absence de référence est normale."
        )
    elif outcome.get("confirmed") is True:
        instruction = (
            "Le brouillon est devenu une demande enregistrée, en attente de validation RH. "
            f"Dans reponse, rédige une phrase complète qui annonce l'enregistrement, précise "
            f"le statut en attente de validation RH et inclut la référence exacte {outcome['reference']}."
        )
    else:
        instruction = f"La demande {outcome['reference']} a été annulée."
    prompt = "\n".join((OUTCOME_PROMPT, instruction, json.dumps(outcome, ensure_ascii=False)))
    content = parse_content(client.generate_json(prompt, question, history=history))
    if outcome.get("confirmed") is True and (
        outcome["reference"] not in content.reponse or "attente" not in content.reponse.casefold()
    ):
        prompt += "\nIndique le statut en attente de validation RH et la référence exacte dans une phrase complète."
        content = parse_content(client.generate_json(prompt, question, history=history))
    return format_answer({"route": "action"}, content.reponse, None, content.confiance,
                         mode=f"Groq · {client.model}")


def handle_api_payload(data: dict[str, Any], *, database=None, emp=None, cancel=False) -> dict[str, Any]:
    """Process and persist a portal or authenticated API turn."""
    database = database or settings.database_path
    emp = emp if emp is not None else data.get("emp", "E01")
    if not isinstance(emp, str) or not emp or len(emp) > 60:
        raise ValueError("Identifiant employé invalide.")
    has_token = "token" in data
    thread = str(data.get("thread", ""))[:60]
    if cancel:
        request_id = int(data["id"])
        question = f"Annuler la demande RH-{request_id:03d}"
    elif has_token:
        if type(data.get("confirmer")) is not bool:
            raise ValueError("Indiquez si vous confirmez le brouillon.")
        question = "Confirmer" if data["confirmer"] else "Annuler"
    else:
        question = str(data.get("question", "")).strip()
        if not 0 < len(question) <= 600:
            raise ValueError("Saisissez une question de 1 à 600 caractères.")

    bundle, graph = _services(database)
    with _thread_locks[hash((database, emp, thread)) % len(_thread_locks)]:
        with closing(connect_db(database)) as conn:
            employee = conn.execute("SELECT active FROM employees WHERE id=?", (emp,)).fetchone()
            if employee is None or not employee["active"]:
                raise ValueError("Employé inconnu ou inactif.")
            history = fetch_conversation_history(conn, emp, thread)
            if cancel or has_token:
                client = create_groq_client(settings)
                if cancel:
                    outcome = bundle.mcp.call_tool("cancel_request", {"emp_id": emp, "request_id": request_id})
                else:
                    outcome = bundle.mcp.call_tool("resolve_request_draft", {
                        "emp_id": emp, "token": str(data["token"]), "confirmed": data["confirmer"],
                    })
                result = _outcome_reply(client, history, question, outcome)
                result["resolved"] = outcome
                if cancel:
                    result["ok"] = "error" not in outcome
            else:
                version = int(data.get("version", settings.prompt_version))
                if version not in (1, 2):
                    raise ValueError("Version de prompt invalide (1 ou 2).")
                result = graph.invoke({"q": question, "history": history, "emp": emp, "thread": thread,
                                       "version": version})
            public_reply = {k: v for k, v in result.items() if k not in {"token", "draft", "resolved"}}
            resolved = result.get("resolved") or {}
            if resolved.get("reference") and resolved.get("status"):
                public_reply["resolution"] = {key: resolved[key] for key in ("reference", "status")}
            with conn:
                if result.get("token"):
                    conn.execute("UPDATE drafts SET thread=? WHERE token=? AND emp=?",
                                 (thread, result["token"], emp))
                conn.execute(
                    "INSERT INTO chat VALUES(NULL,?,?,?,?)",
                    (emp, thread, question, json.dumps(public_reply, ensure_ascii=False)),
                )
            export_db_snapshot(conn)
            return result


class APIHandler(BaseHTTPRequestHandler):
    """Minimal JSON HTTP handler secured by the X-API-Key header."""

    api_key: str = settings.rh_api_key

    def send_json(self, status: int, body: Any, mime: str = "application/json") -> None:
        payload = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.end_headers()
        self.wfile.write(payload.encode("utf-8"))

    def do_GET(self) -> None:
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            self.send_json(404, {"error": "index.html not found."})
            return
        self.send_json(200, index_path.read_text(encoding="utf-8-sig"), "text/html")

    def _drain_body(self) -> None:
        """Read and discard a small unread request body so Windows sockets close cleanly."""
        length = int(self.headers.get("Content-Length", "0") or 0)
        if 0 < length <= 8192:
            self.rfile.read(length)

    def do_POST(self) -> None:
        if self.path != "/question":
            self._drain_body()
            self.send_json(404, {"error": "Route not found."})
            return
        if not secrets.compare_digest(self.headers.get("X-API-Key", ""), self.api_key):
            self._drain_body()
            self.send_json(401, {"error": "Invalid or missing API key."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError("Invalid request body length.")
            result = handle_api_payload(json.loads(self.rfile.read(length)))
        except MissingAPIKeyError as exc:
            self.send_json(503, {"reponse": str(exc)})
            return
        except GroqQuotaError as exc:
            self.send_json(429, {"reponse": str(exc)})
            return
        except GroqAPIError as exc:
            self.send_json(502, {"reponse": f"Groq indisponible : {exc}"})
            return
        except (ValueError, TypeError, KeyError) as exc:
            self.send_json(400, {"reponse": str(exc)})
            return
        except Exception:
            self.send_json(500, {"reponse": "Erreur interne du service RH."})
            return
        self.send_json(200, result)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def run_api_server() -> None:
    """Start the standalone API server."""
    init_db(settings.database_path)
    print(f"Lumen API: http://{settings.bind_host}:{settings.port}", flush=True)
    print(f"Groq model: {settings.groq_model} | Key configured: {settings.groq_configured}", flush=True)
    print(f"API Key (X-API-Key): {settings.rh_api_key}", flush=True)
    HTTPServer((settings.bind_host, settings.port), APIHandler).serve_forever()


if __name__ == "__main__":
    run_api_server()
