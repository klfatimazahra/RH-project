"""Simple, centralized Groq API client supporting model overrides and reasoning controls."""

from __future__ import annotations

import json
import re
import time
from typing import Any

from config import Settings, load_settings, require_groq_key


class GroqAPIError(RuntimeError):
    """Raised when a Groq API call fails or returns invalid JSON."""


class MissingAPIKeyError(GroqAPIError):
    """Raised when GROQ_API_KEY is missing or still set to the example placeholder."""


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from Groq output, stripping optional markdown code fences."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise GroqAPIError(f"Groq returned invalid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise GroqAPIError(f"Expected a JSON object from Groq, got {type(parsed).__name__}.")
    return parsed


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

    def _call_json(self, system_prompt: str, user_prompt: str) -> str:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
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
        if not content:
            raise GroqAPIError("Groq returned an empty response.")
        return content

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Request a JSON object from Groq, retrying transient 429 rate limits."""
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return _parse_json_object(self._call_json(system_prompt, user_prompt))
            except Exception as exc:
                last_error = exc
                if _is_rate_limit_error(exc) and attempt < self.max_retries:
                    time.sleep(min(60, 2 ** (attempt + 1)))
                    continue
                raise GroqAPIError(f"Groq API call failed (model={self.model}): {exc}") from exc
        raise GroqAPIError(f"Groq API call exhausted retries: {last_error}")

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
