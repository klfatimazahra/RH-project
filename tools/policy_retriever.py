"""Section-level TF-IDF retrieval over the Atelier Lumen policy."""

import hashlib
import json
import math
import re
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

from config import POLICY_PATH, RAG_INDEX_PATH

SECTION = re.compile(r"^(\d+)\.\s+(.+)$", re.MULTILINE)


def _chunks(text):
    headings = list(SECTION.finditer(text))
    return [
        {"section_num": int(h[1]), "title": h[2].strip(),
         "content": text[h.end():headings[i + 1].start() if i + 1 < len(headings) else len(text)].strip()}
        for i, h in enumerate(headings)
    ]


def load_policy(path: Path = POLICY_PATH):
    """Return the edition and numbered sections for the portal and evaluator."""
    source = path.read_text(encoding="utf-8-sig")
    sections = [source.splitlines()[0]]
    sections.extend(_section_text(chunk) for chunk in _chunks(source))
    return sections[0], sections


def _section_text(chunk):
    return f"{chunk['section_num']}. {chunk['title']}\n{chunk['content']}"


def _features(text):
    normalized = unicodedata.normalize("NFKD", text.casefold())
    words = re.findall(r"[a-z0-9]+", "".join(c for c in normalized if not unicodedata.combining(c)))
    terms = Counter("w:" + word for word in words)
    for word in words:
        padded = f" {word} "
        for size in (3, 4, 5):
            terms.update("c:" + padded[i:i + size] for i in range(len(padded) - size + 1))
    return terms


def _vector(terms, idf):
    weights = {key: (1 + math.log(count)) * idf[key] for key, count in terms.items() if key in idf}
    norm = math.sqrt(sum(value ** 2 for value in weights.values()))
    return {key: value / norm for key, value in weights.items()} if norm else {}


def _index(path, index_path):
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        cached = json.loads(index_path.read_text(encoding="utf-8"))
        if cached["sha256"] == digest and cached["version"] == 1:
            return cached
    except (OSError, ValueError, KeyError, TypeError):
        pass
    chunks = _chunks(raw.decode("utf-8-sig"))
    bags = [_features(chunk["title"] + "\n" + chunk["content"]) for chunk in chunks]
    frequencies = Counter(term for bag in bags for term in bag)
    idf = {term: 1 + math.log((1 + len(bags)) / (1 + count)) for term, count in frequencies.items()}
    index = {"version": 1, "sha256": digest, "chunks": chunks, "idf": idf,
             "vectors": [_vector(bag, idf) for bag in bags]}
    index_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=index_path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
        temp.replace(index_path)
    finally:
        temp.unlink(missing_ok=True)
    return index


def search_policy(query: str, top_k: int = 2, *, path=POLICY_PATH, index_path=RAG_INDEX_PATH):
    if top_k < 1:
        raise ValueError("top_k doit être positif.")
    index = _index(path, index_path)
    query_vector = _vector(_features(query), index["idf"])
    results = []
    for chunk, vector in zip(index["chunks"], index["vectors"], strict=True):
        score = sum(weight * vector.get(term, 0) for term, weight in query_vector.items())
        if score > 0:
            results.append({**chunk, "score": score})
    return sorted(results, key=lambda item: item["score"], reverse=True)[:top_k]


def retrieve_passages(query, sections=None, top_k=2):
    """Compatibility adapter for evaluation consumers of numbered passages."""
    return [(chunk["section_num"], _section_text(chunk)) for chunk in search_policy(query, top_k)]

