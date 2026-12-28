"""Simple, centralized Groq API client supporting model overrides and reasoning controls."""

from __future__ import annotations

import json
import re
import time
import logging
from typing import Any

from config import Settings, load_settings, require_groq_key


class GroqAPIError(RuntimeError):
    """Raised when a Groq API call fails or returns invalid JSON."""


class MissingAPIKeyError(GroqAPIError):
    """Raised when GROQ_API_KEY is missing or still set to the example placeholder."""


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from Groq output, stripping optional markdown code fences."""
    cleaned = re.sub(r"<think>.*?</think>", "", str(raw_text or ""), flags=re.IGNORECASE | re.DOTALL).strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        decoder = json.JSONDecoder()
        start = cleaned.find("{")
        parsed, _ = decoder.raw_decode(cleaned[start:]) if start >= 0 else (None, 0)
        if not isinstance(parsed, dict): raise json.JSONDecodeError("object expected", cleaned, 0)
    except json.JSONDecodeError as exc:
        raise GroqAPIError(f"Groq returned invalid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise GroqAPIError(f"Expected a JSON object from Groq, got {type(parsed).__name__}.")
    return parsed


def _validated_json_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, dict): raise GroqAPIError("Each Groq message must be an object.")
        role = message.get("role")
        if role not in {"system", "user", "assistant", "tool"}: raise GroqAPIError(f"Invalid Groq message role: {role!r}")
        allowed = {"role", "content"} | ({"tool_calls"} if role == "assistant" else set()) | ({"tool_call_id", "name"} if role == "tool" else set())
        item = {key: value for key, value in message.items() if key in allowed}
        if role != "assistant" or not item.get("tool_calls"):
            item["content"] = str(item.get("content", ""))
        cleaned.append(item)
    for index, message in enumerate(cleaned):
        if message["role"] == "tool" and not any(
            previous.get("role") == "assistant" and any(call.get("id") == message.get("tool_call_id") for call in previous.get("tool_calls", []))
            for previous in cleaned[:index]
        ):
            raise GroqAPIError("Orphan tool message without a matching tool call.")
    return cleaned


def _is_rate_limit_error(exc: Exception) -> bool:
    """Return True for HTTP 429 / rate-limit errors."""
    if getattr(exc, "status_code", None) == 429:
        return True
    text = f"{type(exc).__name__} {exc}".lower()
    return "ratelimit" in text or "rate limit" in text or "429" in text


def _model_extra_kwargs(model: str) -> dict[str, Any]:
    """Return safe, low-token reasoning parameters per Groq model family."""
    lowered = model.lower()
    if "gpt-oss" in lowered:
        return {"reasoning_effort": "low", "reasoning_format": "hidden"}
    if "qwen" in lowered:
        return {"reasoning_effort": "none"}
    return {}


class GroqClient:
    """Minimal wrapper around the official Groq SDK for JSON and multiple-choice calls."""

    def __init__(
        self,
        api_key: str,
        model: str,
        temperature: float = 0.0,
        max_tokens: int = 800,
        timeout: int = 45,
        max_retries: int = 3,
    ) -> None:
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.max_retries = max_retries
        self.last_usage: dict[str, int] = {}
        try:
            from groq import Groq
        except ImportError as exc:
            raise GroqAPIError(
                "The 'groq' package is not installed. Run: pip install -r requirements.txt"
            ) from exc
        self._client = Groq(api_key=api_key, timeout=timeout)

    def _call_json(self, system_prompt: str, user_prompt: str, history: list[dict[str, Any]] | None = None) -> str:
        messages = _validated_json_messages([{"role": "system", "content": system_prompt}, *(history or []), {"role": "user", "content": user_prompt}])
        if "json" not in " ".join(str(message.get("content", "")) for message in messages).lower():
            messages[0]["content"] += "\nRéponds uniquement avec un objet JSON valide."
        kwargs: dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
            "messages": messages,
            **_model_extra_kwargs(self.model),
        }
        response = self._client.chat.completions.create(**kwargs)
        usage = getattr(response, "usage", None)
        if usage is not None:
            self.last_usage = {
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
            }
        content = response.choices[0].message.content
        if not str(content or "").strip() or getattr(response.choices[0], "finish_reason", None) == "length":
            kwargs["max_tokens"] = max(self.max_tokens * 2, 1536)
            response = self._client.chat.completions.create(**kwargs)
            content = response.choices[0].message.content
        if not content:
            raise GroqAPIError("Groq returned an empty response.")
        return content

    def generate_json(self, system_prompt: str, user_prompt: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Request a JSON object from Groq, retrying transient 429 rate limits."""
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return _parse_json_object(self._call_json(system_prompt, user_prompt, history))
            except Exception as exc:
                last_error = exc
                body = getattr(exc, "body", None)
                if isinstance(body, dict): body = body.get("error", body)
                if isinstance(body, dict) and body.get("code") == "json_validate_failed":
                    failed = body.get("failed_generation", "")
                    try: return _parse_json_object(failed)
                    except GroqAPIError:
                        messages = _validated_json_messages([{"role": "system", "content": system_prompt + "\nJSON"}, *(history or []), {"role": "user", "content": user_prompt}])
                        response = self._client.chat.completions.create(model=self.model, messages=messages, temperature=self.temperature, max_tokens=max(self.max_tokens, 1024), **_model_extra_kwargs(self.model))
                        return _parse_json_object(response.choices[0].message.content or "")
                if _is_rate_limit_error(exc) and attempt < self.max_retries:
                    time.sleep(min(60, 2 ** (attempt + 1)))
                    continue
                raise GroqAPIError(f"Groq API call failed (model={self.model}): {exc}") from exc
        raise GroqAPIError(f"Groq API call exhausted retries: {last_error}")

    def run_agent_with_tools(self, messages: list[dict[str, Any]], mcp_tools: list[dict[str, Any]], call_tool_fn, max_steps: int = 6) -> dict[str, Any]:
        """Run MCP tool calls, then convert the final plain-text answer once to JSON."""
        from nodes.response_schema import normalize_response
        logger = logging.getLogger(__name__)
        tools = [{"type": "function", "function": {"name": t.get("name"), "description": t.get("description", ""), "parameters": t.get("inputSchema", t.get("parameters", {"type": "object", "properties": {}}))}} for t in mcp_tools]
        allowed = {item.get("name") for item in mcp_tools}
        current = list(messages)
        tool_sections: list[int] = []
        pending_draft: dict[str, Any] | None = None
        draft_resolved = False

        def with_draft(result: dict[str, Any]) -> dict[str, Any]:
            if pending_draft and not draft_resolved:
                result["draft"] = pending_draft
            return result

        def plain_answer_to_json(answer: str) -> dict[str, Any]:
            try:
                raw = _parse_json_object(answer)
                if any(key in raw for key in ("reponse", "response", "answer", "message")):
                    return with_draft(normalize_response(raw))
            except GroqAPIError:
                pass
            repair_prompt = (
                "Transforme la réponse suivante en JSON strict. Réponds uniquement avec les clés "
                "reponse (texte non vide), section_citee (entier 0 à 4) et confiance (nombre 0 à 1). "
                "La section doit être un entier de la politique, sans sous-section.\n"
                f"Question et contexte : {current[-1].get('content', '')}\n"
                f"Réponse de l'agent : {answer}\nSections récupérées : {tool_sections}"
            )
            try:
                repaired = self.generate_json(
                    "Tu convertis une réponse RH française en JSON structuré, sans ajouter d'information.",
                    repair_prompt,
                )
                return with_draft(normalize_response(repaired, fallback_section=tool_sections[-1] if tool_sections else 0))
            except Exception:
                return with_draft({"reponse": str(answer).strip() or "Réponse indisponible.", "section_citee": tool_sections[-1] if tool_sections else 0, "confiance": 0.8, "mode": "Groq"})

        def pseudo_tool_payload(error: Exception) -> dict[str, Any] | None:
            body = getattr(error, "body", None)
            if isinstance(body, dict): failed = body.get("failed_generation", "")
            else: failed = str(body or error)
            if isinstance(failed, dict): payload = failed
            else:
                try: payload = json.loads(str(failed))
                except (TypeError, json.JSONDecodeError):
                    match = re.search(r"\{.*\}", str(failed), re.DOTALL)
                    try: payload = json.loads(match.group(0)) if match else {}
                    except json.JSONDecodeError: payload = {}
            name = payload.get("name") if isinstance(payload, dict) else ""
            args = payload.get("arguments", payload) if isinstance(payload, dict) else {}
            if isinstance(args, str):
                try: args = json.loads(args)
                except json.JSONDecodeError: args = {}
            if name == "json" or any(key in args for key in ("reponse", "response", "answer", "message")):
                return args if isinstance(args, dict) else None
            return None

        for _ in range(max_steps):
            try:
                response = self._client.chat.completions.create(
                    model=self.model, messages=current, tools=tools, tool_choice="auto",
                    temperature=self.temperature, max_tokens=self.max_tokens, **_model_extra_kwargs(self.model)
                )
            except Exception as exc:
                payload = pseudo_tool_payload(exc)
                if payload is not None:
                    return with_draft(normalize_response(payload))
                if getattr(exc, "body", None) and "tool_use_failed" in str(getattr(exc, "body", "")):
                    current.append({"role": "user", "content": "Aucun outil nommé par erreur n'existe. Réponds maintenant en texte clair, sans appel d'outil."})
                    response = self._client.chat.completions.create(model=self.model, messages=current, temperature=self.temperature, max_tokens=self.max_tokens, **_model_extra_kwargs(self.model))
                    return plain_answer_to_json(response.choices[0].message.content or "")
                raise
            msg = response.choices[0].message
            calls = getattr(msg, "tool_calls", None) or []
            current.append({"role": "assistant", "content": msg.content or "", "tool_calls": [{"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}} for c in calls]})
            if not calls:
                return plain_answer_to_json(msg.content or "")
            for call in calls:
                name = call.function.name
                if name not in allowed:
                    current.append({"role": "user", "content": f"Outil inconnu {name!r}. Réponds en texte clair sans outil."})
                    response = self._client.chat.completions.create(model=self.model, messages=current, temperature=self.temperature, max_tokens=self.max_tokens, **_model_extra_kwargs(self.model))
                    return plain_answer_to_json(response.choices[0].message.content or "")
                try:
                    try: args = json.loads(call.function.arguments or "{}")
                    except (TypeError, json.JSONDecodeError): args = {"_parse_error": "arguments JSON invalide"}
                    result = call_tool_fn(name, args if isinstance(args, dict) else {})
                except Exception as exc: result = {"error": f"{type(exc).__name__}: {exc}"}
                if name == "create_request_draft" and isinstance(result, dict) and result.get("token") and not result.get("error") and result.get("valid", True) is not False:
                    pending_draft = dict(result)
                    draft_resolved = False
                elif name == "resolve_request_draft" and isinstance(result, dict) and not result.get("error") and result.get("confirmed") in {True, False}:
                    pending_draft = None
                    draft_resolved = True
                if isinstance(result, dict):
                    section = result.get("section_num", result.get("section_citee"))
                    if isinstance(section, int) and 0 <= section <= 4: tool_sections.append(section)
                logger.info("MCP tool=%s result=%s", name, json.dumps(result, ensure_ascii=False, default=str)[:500])
                current.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result, ensure_ascii=False, default=str)})
        raise GroqAPIError("Groq agent reached the maximum number of tool-calling steps.")

    def choose_option(self, prompt: str, options: list[str]) -> str:
        """Ask Groq to pick one option from `options` under JSON key `choix`."""
        system = (
            "You are a strict classifier. Return ONLY a JSON object with a single key "
            f'"choix" whose value is one of: {", ".join(options)}.'
        )
        choice = str(self.generate_json(system, prompt).get("choix", "")).strip()
        if choice not in options:
            raise GroqAPIError(f"Invalid choice {choice!r}; expected one of {options}.")
        return choice


def create_groq_client(
    settings: Settings | None = None,
    model_override: str | None = None,
) -> GroqClient:
    """Create a configured GroqClient, optionally overriding the model ID."""
    cfg = settings or load_settings()
    try:
        api_key = require_groq_key(cfg)
    except RuntimeError as exc:
        raise MissingAPIKeyError(str(exc)) from exc
    return GroqClient(
        api_key=api_key,
        model=model_override or cfg.groq_model,
        temperature=cfg.groq_temperature,
        max_tokens=cfg.groq_max_tokens,
        timeout=cfg.groq_timeout,
    )
