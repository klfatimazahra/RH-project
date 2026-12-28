"""HR policy loader and BM25-style passage retriever (no external vector DB needed)."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from config import POLICY_PATH, RAG_INDEX_PATH

# Synonym expansions improving lexical recall for French HR queries.
_SYNONYMS: tuple[tuple[str, str], ...] = (
    ("delai", "avance avant"),
    ("horaire", "joignable"),
    ("hotel", "hotelier chambre"),
    ("an", "annuel"),
    ("actualise", "actualisent"),
    ("deposer", "depose"),
    ("remboursement", "intervient"),
    ("teletravail", "teletravail"),
    ("justificatif", "depense"),
)

_STOPWORDS: frozenset[str] = frozenset(
    "les le la du des et au aux de par pour dans mon ma mes quels quelles quel quelle "
    "combien que est un une en il se je on".split()
)


def load_policy(path: Path = POLICY_PATH) -> tuple[str, list[str]]:
    """Read the HR policy text file and split it into numbered sections.

    Index 0 contains the document header; indices 1..N contain policy sections.
    """
    if not path.exists():
        raise FileNotFoundError(f"HR policy file not found: {path}")
    text = path.read_text(encoding="utf-8-sig")
    sections = re.split(r"\n(?=\d\. )", text)
    return text, sections


def _tokenize(text: str) -> list[str]:
    """Normalize French text to ASCII tokens, strip stopwords, and expand synonyms."""
    normalized = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    raw_tokens = re.findall(r"[a-z0-9]+", normalized)
    tokens = [t.rstrip("s") for t in raw_tokens if len(t) > 1 and t not in _STOPWORDS]
    for trigger, extra in _SYNONYMS:
        if trigger in tokens:
            tokens.extend(extra.split())
    return tokens


def retrieve_passages(
    query: str,
    sections: list[str],
    top_k: int = 2,
) -> list[tuple[int, str]]:
    """Return cosine-ranked section chunks using a pure-Python TF-IDF index."""
    text = "\n".join(sections)
    chunks = re.split(r"(?m)(?=^\d\.\s)", text)
    docs = [(i, c.strip()) for i, c in enumerate(chunks) if re.match(r"^\d\.\s", c.strip())]
    q = Counter(_tokenize(query)); scored = []
    for num, content in docs:
        d = Counter(_tokenize(content)); dot = sum(q[t] * d[t] for t in q)
        denom = math.sqrt(sum(v*v for v in q.values()) * sum(v*v for v in d.values())) or 1
        score = dot / denom
        if score > 0: scored.append((score, (num, content)))
    return [item for _, item in sorted(scored, reverse=True)[:top_k]]


def section_sentences(sections: list[str], section_num: int) -> list[tuple[int, str]]:
    """Return all sentences belonging to a single policy section."""
    if not 0 < section_num < len(sections):
        return []
    body = sections[section_num].strip().split("\n", 1)
    if len(body) < 2:
        return []
    return [
        (section_num, sentence)
        for sentence in re.split(r"(?<=\.)\s+", body[1])
        if sentence.strip()
    ]


# Persisted minimalist TF-IDF API used by the MCP server.  Defined last to keep
# legacy evaluation imports loadable while making the live retrieval contract structured.
def retrieve_policy(query: str, top_k: int = 2) -> list[dict[str, object]]:
    text = POLICY_PATH.read_text(encoding="utf-8-sig")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    chunks = []
    for match in re.finditer(r"(?ms)^(\d)\.\s+([^\n]+)\n(.*?)(?=^\d\.\s|\Z)", text):
        chunks.append({"section_num": int(match.group(1)), "title": match.group(2).strip(), "content": match.group(3).strip()})
    bags = [Counter(_tokenize(c["title"] + " " + c["content"])) for c in chunks]
    cached = {}
    try:
        cached = json.loads(RAG_INDEX_PATH.read_text(encoding="utf-8"))
        if cached.get("sha256") == digest and cached.get("chunks") == chunks:
            bags = [Counter({str(k): int(v) for k, v in item.items()}) for item in cached.get("bags", [])]
    except (FileNotFoundError, OSError, json.JSONDecodeError, TypeError, ValueError):
        pass
    if not RAG_INDEX_PATH.exists() or not bags or cached.get("sha256") != digest:
        RAG_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = RAG_INDEX_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps({"sha256": digest, "chunks": chunks, "bags": [dict(b) for b in bags]}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(RAG_INDEX_PATH)
    q = Counter(_tokenize(query)); qn = math.sqrt(sum(v*v for v in q.values())) or 1
    scored = []
    for chunk, bag in zip(chunks, bags):
        score = sum(q[t] * bag[t] for t in q) / (qn * (math.sqrt(sum(v*v for v in bag.values())) or 1))
        scored.append({**chunk, "score": round(score, 6)})
    return sorted(scored, key=lambda x: x["score"], reverse=True)[:top_k]
