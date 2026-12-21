"""Flexible French date & HR request-type extractor with Groq + deterministic fallback."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Callable, Literal

from pydantic import BaseModel

from llm.llm_provider import GroqClient
from prompts.prompt_templates import build_date_extraction_prompt

_MONTHS_FR: dict[str, int] = {
    "janvier": 1, "janv": 1, "jan": 1,
    "fevrier": 2, "fev": 2,
    "mars": 3, "mar": 3,
    "avril": 4, "avr": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7, "juil": 7,
    "aout": 8,
    "septembre": 9, "sept": 9, "sep": 9,
    "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11,
    "decembre": 12, "dec": 12,
}

_MONTH_NAMES_DISPLAY: tuple[str, ...] = (
    "", "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)

_WEEKDAYS_FR: dict[str, int] = {
    "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3,
    "vendredi": 4, "samedi": 5, "dimanche": 6,
}

_MONTH_PATTERN = "|".join(sorted(_MONTHS_FR.keys(), key=len, reverse=True))


class ExtractedRequest(BaseModel):
    """Structured extraction result for an HR action message."""

    type: Literal["conge", "teletravail", "frais", "suivi"] = "conge"
    date_debut: str | None = None
    date_fin: str | None = None
    erreur: Literal["missing", "invalid", "reversed"] | None = None


def format_french_date(iso_str: str) -> str:
    """Format YYYY-MM-DD as human-readable French (e.g. '12 février 2027')."""
    d = date.fromisoformat(iso_str)
    return f"{d.day} {_MONTH_NAMES_DISPLAY[d.month]} {d.year}"


def normalize_request_type(text: str, section_num: int = 1) -> Literal["conge", "teletravail", "frais", "suivi"]:
    """Map informal French request wording to canonical HR request types."""
    norm = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    if any(k in norm for k in ("teletravail", "distanciel")):
        return "teletravail"
    if any(k in norm for k in ("frais", "repas", "hotel", "train", "rembours")):
        return "frais"
    if section_num == 2:
        return "teletravail"
    if section_num == 3:
        return "frais"
    if section_num == 4:
        return "suivi"
    return "conge"


def _resolve_year(day: int, month: int, year: int | None, today: date) -> date:
    """Build a calendar date, rolling omitted years forward if already past."""
    if year is not None:
        full_year = 2000 + year if year < 100 else year
        return date(full_year, month, day)
    candidate = date(today.year, month, day)
    if candidate < today:
        return date(today.year + 1, month, day)
    return candidate


def _try_deterministic_extract(text: str, today: date, section_num: int) -> ExtractedRequest | None:
    """Parse common ISO, numeric, written French, and relative date expressions."""
    norm = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    req_type = normalize_request_type(norm, section_num)

    # 1. Explicit ISO dates (YYYY-MM-DD)
    iso_matches = re.findall(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", norm)
    if iso_matches:
        try:
            dates = [date(int(y), int(m), int(d)) for y, m, d in iso_matches[:2]]
        except ValueError:
            return ExtractedRequest(type=req_type, erreur="invalid")
        start = dates[0]
        end = dates[1] if len(dates) == 2 else dates[0]
        if end < start:
            return ExtractedRequest(type=req_type, erreur="reversed")
        return ExtractedRequest(type=req_type, date_debut=start.isoformat(), date_fin=end.isoformat())

    # 2. Compact French range with shared month: "du 12 au 16/02(/2027)" or "du 12 au 16 fevrier( 2027)"
    shared_num = re.search(r"\b(\d{1,2})\s+(?:au|a)\s+(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?\b", norm)
    if shared_num:
        d1, d2, m, y = int(shared_num.group(1)), int(shared_num.group(2)), int(shared_num.group(3)), shared_num.group(4)
        yr = int(y) if y else None
        try:
            start = _resolve_year(d1, m, yr, today)
            end = _resolve_year(d2, m, yr if yr is not None else start.year, today)
            if end < start:
                return ExtractedRequest(type=req_type, erreur="reversed")
            return ExtractedRequest(type=req_type, date_debut=start.isoformat(), date_fin=end.isoformat())
        except ValueError:
            return ExtractedRequest(type=req_type, erreur="invalid")

    shared_written = re.search(
        rf"\b(\d{{1,2}})(?:er)?\s+(?:au|a)\s+(\d{{1,2}})(?:er)?\s+({_MONTH_PATTERN})\.?(?:\s+(\d{{4}}))?\b",
        norm,
    )
    if shared_written:
        d1, d2 = int(shared_written.group(1)), int(shared_written.group(2))
        m = _MONTHS_FR[shared_written.group(3)]
        yr = int(shared_written.group(4)) if shared_written.group(4) else None
        try:
            start = _resolve_year(d1, m, yr, today)
            end = _resolve_year(d2, m, yr if yr is not None else start.year, today)
            if end < start:
                return ExtractedRequest(type=req_type, erreur="reversed")
            return ExtractedRequest(type=req_type, date_debut=start.isoformat(), date_fin=end.isoformat())
        except ValueError:
            return ExtractedRequest(type=req_type, erreur="invalid")

    # 3. Numeric dates (DD/MM/YYYY, DD-MM-YYYY, DD.MM.YY, DD/MM)
    num_matches = re.findall(r"\b(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?\b", norm)
    if num_matches:
        parsed: list[tuple[date, bool]] = []
        for d_s, m_s, y_s in num_matches[:2]:
            yr = int(y_s) if y_s else None
            try:
                parsed.append((_resolve_year(int(d_s), int(m_s), yr, today), yr is not None))
            except ValueError:
                return ExtractedRequest(type=req_type, erreur="invalid")
        start, _ = parsed[0]
        if len(parsed) == 1:
            return ExtractedRequest(type=req_type, date_debut=start.isoformat(), date_fin=start.isoformat())
        end, has_year = parsed[1]
        if not has_year and end < start:
            end = date(start.year + 1, end.month, end.day)
        elif end < start:
            return ExtractedRequest(type=req_type, erreur="reversed")
        return ExtractedRequest(type=req_type, date_debut=start.isoformat(), date_fin=end.isoformat())

    # 4. Written French dates ("12 fevrier", "1er avril 2027", "de 12 fevrier a 16 fevrier")
    written_matches = re.findall(
        rf"\b(\d{{1,2}})(?:er)?\s+({_MONTH_PATTERN})\.?(?:\s+(\d{{4}}))?\b",
        norm,
    )
    if written_matches:
        parsed_w: list[tuple[date, bool]] = []
        for d_s, m_name, y_s in written_matches[:2]:
            yr = int(y_s) if y_s else None
            try:
                parsed_w.append((_resolve_year(int(d_s), _MONTHS_FR[m_name], yr, today), yr is not None))
            except ValueError:
                return ExtractedRequest(type=req_type, erreur="invalid")
        start, _ = parsed_w[0]
        if len(parsed_w) == 1:
            return ExtractedRequest(type=req_type, date_debut=start.isoformat(), date_fin=start.isoformat())
        end, has_year = parsed_w[1]
        if not has_year and end < start:
            end = date(start.year + 1, end.month, end.day)
        elif end < start:
            return ExtractedRequest(type=req_type, erreur="reversed")
        return ExtractedRequest(type=req_type, date_debut=start.isoformat(), date_fin=end.isoformat())

    # 5. Relative dates ("demain", "apres-demain", "lundi prochain")
    if "apres-demain" in norm or "apres demain" in norm:
        target = today + timedelta(days=2)
        return ExtractedRequest(type=req_type, date_debut=target.isoformat(), date_fin=target.isoformat())
    if "demain" in norm:
        target = today + timedelta(days=1)
        return ExtractedRequest(type=req_type, date_debut=target.isoformat(), date_fin=target.isoformat())
    for day_name, weekday_idx in _WEEKDAYS_FR.items():
        if day_name in norm:
            delta = (weekday_idx - today.weekday()) % 7
            if delta == 0 or "prochain" in norm:
                delta = delta or 7
            target = today + timedelta(days=delta)
            return ExtractedRequest(type=req_type, date_debut=target.isoformat(), date_fin=target.isoformat())

    return None


def extract_hr_request(
    message: str,
    *,
    section_num: int = 1,
    today: date | None = None,
    use_llm: bool = False,
    get_groq_client: Callable[[], GroqClient] | None = None,
) -> ExtractedRequest:
    """Extract and validate HR request type and ISO dates from any French phrasing."""
    ref_today = today or date.today()
    fast = _try_deterministic_extract(message, ref_today, section_num)
    if fast is not None:
        return fast

    if use_llm and get_groq_client is not None:
        client = get_groq_client()
        raw: dict[str, Any] = client.generate_json(
            build_date_extraction_prompt(ref_today.isoformat()),
            message,
        )
        extracted = ExtractedRequest(**raw)
        if extracted.erreur:
            return extracted
        if not extracted.date_debut:
            return ExtractedRequest(type=extracted.type, erreur="missing")
        try:
            start = date.fromisoformat(extracted.date_debut)
            end = date.fromisoformat(extracted.date_fin or extracted.date_debut)
        except ValueError:
            return ExtractedRequest(type=extracted.type, erreur="invalid")
        if end < start:
            return ExtractedRequest(type=extracted.type, erreur="reversed")
        return ExtractedRequest(
            type=extracted.type,
            date_debut=start.isoformat(),
            date_fin=end.isoformat(),
        )

    return ExtractedRequest(
        type=normalize_request_type(message, section_num),
        erreur="missing",
    )
