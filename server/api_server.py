"""Lightweight HTTP API server exposing the HR assistant LangGraph workflow."""

from __future__ import annotations

import json
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from config import STATIC_DIR, Settings, load_settings
from graph.hr_workflow import build_hr_workflow
from llm.llm_provider import GroqAPIError, MissingAPIKeyError, create_groq_client
from nodes.response_schema import format_answer, normalize_response
from tools.tool_registry import ToolBundle, create_all_tools
from server.database import connect_db, fetch_chat_history, export_db_snapshot
from console_logger import unwrap_exception_group

settings: Settings = load_settings()
tools: ToolBundle = create_all_tools()
workflow = build_hr_workflow(tools=tools, settings=settings)


def handle_api_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Handle a `/question` request payload (confirmation token or new question)."""
    if "token" in data:
        emp, thread = str(data.get("emp", "E01")), str(data.get("thread", "default"))
        outcome = tools.mcp_client.call_tool("resolve_request_draft", {"emp_id": emp, "token": str(data["token"]), "confirmed": data.get("confirmer") is True})
        raw = create_groq_client(settings=settings).generate_json(
            "Réponds en français à partir de ce résultat RH. Ne mentionne jamais le token interne et n'utilise pas de Markdown. Retourne reponse, section_citee et confiance.",
            json.dumps(outcome, ensure_ascii=False),
        )
        return {**normalize_response({**raw, "intention": "action", "section_citee": 4}, fallback_intention="action", fallback_section=4), "draft": None, "thread": thread, "resolved": outcome}

    question_text = str(data.get("question", "")).strip()
    if not question_text:
        raise ValueError("Question must not be empty.")

    emp, thread = str(data.get("emp", "E01")), str(data.get("thread", "default"))
    with connect_db(settings.database_path) as conn:
        history = fetch_chat_history(conn, emp, thread)
    result = workflow.invoke({
            "q": question_text,
            "emp": emp, "thread": thread, "history": history,
        })
    result.setdefault("draft", result.get("pending_draft")); result["thread"] = thread
    with connect_db(settings.database_path) as conn:
        conn.execute("INSERT INTO chat VALUES(NULL,?,?,?,?)", (emp, thread, question_text, json.dumps(result, ensure_ascii=False))); export_db_snapshot(conn)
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
        except GroqAPIError as exc:
            self.send_json(502, {"reponse": f"Groq indisponible : {exc}"})
            return
        except Exception as exc:
            leaves = unwrap_exception_group(exc)
            detail = "; ".join(f"{item['type']}: {item['message']}" for item in leaves)
            self.send_json(500, {"reponse": detail or "Entrée invalide ou confirmation expirée."})
            return
        self.send_json(200, result)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def run_api_server() -> None:
    """Start the standalone API server."""
    print(f"Lumen API: http://{settings.bind_host}:{settings.port}", flush=True)
    print(f"Groq model: {settings.groq_model} | Key configured: {settings.groq_configured}", flush=True)
    print(f"API Key (X-API-Key): {settings.rh_api_key}", flush=True)
    HTTPServer((settings.bind_host, settings.port), APIHandler).serve_forever()


if __name__ == "__main__":
    run_api_server()
