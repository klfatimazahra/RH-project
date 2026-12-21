"""HR policy loader and BM25-style passage retriever (no external vector DB needed)."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from config import POLICY_PATH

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
    """Return the top_k (section_number, sentence) passages scored with BM25."""
    docs: list[tuple[int, str]] = [
        (section_idx, sentence)
        for section_idx, content in enumerate(sections)
        if section_idx > 0
        for sentence in re.split(r"(?<=\.)\s+", content.strip().split("\n", 1)[1])
        if sentence.strip()
    ]
    if not docs:
        return []

    term_bags = [Counter(_tokenize(text)) for _, text in docs]
    avg_len = sum(sum(bag.values()) for bag in term_bags) / len(term_bags)
    doc_freq = Counter(word for bag in term_bags for word in bag)
    query_tokens = _tokenize(query)

    def bm25_score(bag: Counter[str]) -> float:
        doc_len = sum(bag.values())
        return sum(
            math.log(1 + (len(term_bags) - doc_freq[w] + 0.5) / (doc_freq[w] + 0.5))
            * bag[w]
            * 2.2
            / (bag[w] + 1.2 * (0.25 + 0.75 * doc_len / (avg_len or 1.0)))
            for w in query_tokens
        )

    scored = sorted(zip(map(bm25_score, term_bags), docs), key=lambda item: -item[0])
    return [doc for score, doc in scored[:top_k] if score > 0]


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
