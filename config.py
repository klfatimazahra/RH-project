"""Centralized application configuration, paths, and Groq environment validation."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Base project directory (Lumen/), independent of the caller's working directory.
BASE_DIR: Path = Path(__file__).resolve().parent

DATA_DIR: Path = BASE_DIR / "data"
STATIC_DIR: Path = BASE_DIR / "static"
DOCS_DIR: Path = BASE_DIR / "docs"
MESURES_DIR: Path = BASE_DIR / "mesures"
RESULTATS_DIR: Path = BASE_DIR / "resultats"

DATABASE: Path = Path(os.getenv("DATABASE", str(BASE_DIR / "lumen.db")))
POLICY_PATH: Path = Path(os.getenv("POLICY_PATH", str(DATA_DIR / "politique.txt")))
BALANCES_PATH: Path = Path(os.getenv("BALANCES_PATH", str(DATA_DIR / "soldes.csv")))
HOLIDAYS_PATH: Path = Path(os.getenv("HOLIDAYS_PATH", str(DATA_DIR / "jours_feries.csv")))
CASES_PATH: Path = DATA_DIR / "cas.csv"

_DEFAULT_DATABASE_PATH = Path(os.getenv("DATABASE", "").strip() or (BASE_DIR / "lumen.db"))
RAG_INDEX_PATH: Path = Path(
    os.getenv("RAG_INDEX_PATH", str(_DEFAULT_DATABASE_PATH.parent / "rag_index.json"))
)
DB_EXPORT_DIR: Path = Path(
    os.getenv("DB_EXPORT_DIR", str(_DEFAULT_DATABASE_PATH.parent / "exports"))
)

DEFAULT_GROQ_MODEL: str = "openai/gpt-oss-20b"
DEFAULT_JUDGE_MODEL: str = "openai/gpt-oss-120b"
EVAL_MODELS: tuple[str, ...] = ("openai/gpt-oss-20b", "qwen/qwen3.8-27b")
_PLACEHOLDER_PREFIXES: tuple[str, ...] = ("your_", "replace_", "changeme")

# Load Lumen/.env without overriding variables already set by Docker/OS.
load_dotenv(dotenv_path=BASE_DIR / ".env", override=False)


def _is_real_key(value: str | None) -> bool:
    """Return True if `value` is a non-empty key and not an .env.example placeholder."""
    if not value:
        return False
    cleaned = value.strip()
    return bool(cleaned) and not cleaned.lower().startswith(_PLACEHOLDER_PREFIXES)


def _parse_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}.") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}.")
    return value


def _parse_float(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}.") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}.")
    return value


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings loaded from environment variables / .env."""

    groq_api_key: str | None
    groq_model: str
    judge_model: str
    groq_temperature: float
    groq_max_tokens: int
    groq_timeout: int
    prompt_version: int
    langsmith_api_key: str | None
    langsmith_project: str
    database_path: str
    bind_host: str
    port: int
    rh_employee_password: str
    rh_admin_password: str
    rh_api_key: str

    @property
    def groq_configured(self) -> bool:
        """True when a real (non-placeholder) GROQ_API_KEY is available."""
        return _is_real_key(self.groq_api_key)

    @property
    def langsmith_configured(self) -> bool:
        """True when a non-empty LANGSMITH_API_KEY is configured."""
        return _is_real_key(self.langsmith_api_key)


def load_settings() -> Settings:
    """Load and validate configuration from environment variables."""
    db_env = os.getenv("DATABASE", "").strip()
    return Settings(
        groq_api_key=os.getenv("GROQ_API_KEY") or None,
        groq_model=os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL,
        judge_model=os.getenv("JUDGE_MODEL", DEFAULT_JUDGE_MODEL).strip() or DEFAULT_JUDGE_MODEL,
        groq_temperature=_parse_float("GROQ_TEMPERATURE", 0.0, minimum=0.0, maximum=2.0),
        groq_max_tokens=_parse_int("GROQ_MAX_TOKENS", 1024, minimum=1, maximum=8192),
        groq_timeout=_parse_int("GROQ_TIMEOUT", 45, minimum=5, maximum=300),
        prompt_version=_parse_int("PROMPT_VERSION", 2, minimum=1, maximum=2),
        langsmith_api_key=os.getenv("LANGSMITH_API_KEY") or None,
        langsmith_project=os.getenv("LANGSMITH_PROJECT", "assistant-rh-sujet9").strip()
        or "assistant-rh-sujet9",
        database_path=db_env if db_env else str(BASE_DIR / "lumen.db"),
        bind_host=os.getenv("BIND", "127.0.0.1").strip() or "127.0.0.1",
        port=_parse_int("PORT", 8080, minimum=1, maximum=65535),
        rh_employee_password=os.getenv("RH_EMPLOYEE") or secrets.token_urlsafe(12),
        rh_admin_password=os.getenv("RH_ADMIN") or secrets.token_urlsafe(14),
        rh_api_key=os.getenv("RH_KEY") or secrets.token_urlsafe(24),
    )


def require_groq_key(settings: Settings) -> str:
    """Return the validated GROQ_API_KEY or raise a clear setup error."""
    if not settings.groq_configured or not settings.groq_api_key:
        raise RuntimeError(
            "Missing GROQ_API_KEY. Copy '.env.example' to '.env' in Lumen/ "
            "and paste your Groq API key from https://console.groq.com/keys."
        )
    return settings.groq_api_key.strip()
