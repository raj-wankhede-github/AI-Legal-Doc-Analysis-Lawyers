"""Full-text search over the chunks of one case.

* **PostgreSQL** matches
  ``to_tsvector('hungarian', chunks.text) @@ websearch_to_tsquery('hungarian', :q)`` and ranks with
  ``ts_rank``. The expression is written exactly like the migration's GIN expression index, so the
  index is used. The query string is always a bound parameter, and ``websearch_to_tsquery`` never raises on
  syntax.
* **SQLite** (development / tests) scans the case's chunks in Python. Tokens are casefolded but keep their
  accents. A query word matches a token exactly, or by a Hungarian-friendly prefix "stem" (``szerződésben``
  matches ``szerződést``). Scoring is simple: per-term ``1 + log(1 + hits)`` (prefix hits weigh 0.6), mildly
  normalised by chunk length.

Both backends support the ``websearch`` syntax subset: ``"exact phrase"``, ``-excluded``, ``a or b``.
Words that contain punctuation (``EM-2026/0147``) are matched as phrases.

Results carry a plain-text snippet (~240 characters around the first hit, line breaks shown as spaces, ``…``
where text was cut) and highlight offsets ``[start, end)`` relative to the snippet. No markup is ever added:
the frontend renders the snippet as text.
"""

from __future__ import annotations

import heapq
import math
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import ColumnElement, Row, func, literal_column, select
from sqlalchemy.orm import Session

from verdictum.errors import validation_failed
from verdictum.models import Chunk, Document, DocumentPage

MAX_QUERY_LENGTH = 200
DEFAULT_LIMIT = 20
MAX_LIMIT = 50
SNIPPET_CHARS = 240
_SNAP_CHARS = 24
_PREFIX_WEIGHT = 0.6

_WORD_RE = re.compile(r"\w+")
_QUERY_TOKEN_RE = re.compile(r'(-?)"([^"]*)"?|(\S+)')
_QUOTES = str.maketrans({"„": '"', "“": '"', "”": '"', "«": '"', "»": '"'})
_SNIPPET_SPACES = str.maketrans({"\n": " ", "\t": " ", "\r": " "})
STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "az", "egy", "és", "is", "hogy", "nem", "de", "meg", "vagy", "mint", "ha", "ez", "azt", "ezt",
        "van", "volt", "el", "fel", "le", "be", "ki", "már", "még", "csak", "sem", "pedig", "aki", "ami",
        "amely", "mely", "s", "the", "an", "and", "of", "to", "in", "on", "for", "are", "by",
        "with", "at", "as", "it",
    }
)  # fmt: skip


@dataclass(frozen=True)
class SearchHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_no: int
    label: str
    snippet: str
    highlights: list[tuple[int, int]]
    score: float
    language: str  # content language of the chunk (frontend: the snippet's lang attribute)


@dataclass(frozen=True)
class QueryTerm:
    tokens: tuple[str, ...]  # casefolded; several tokens = phrase

    @property
    def is_phrase(self) -> bool:
        return len(self.tokens) > 1


@dataclass
class ParsedQuery:
    alternatives: list[list[QueryTerm]] = field(default_factory=list)  # OR of ANDs
    excluded: list[QueryTerm] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not any(self.alternatives)


# --------------------------------------------------------------------------- query parsing
def validate_query(q: str | None) -> str:
    """Trimmed query; 422 ``validation_error`` when empty or longer than 200 characters."""
    query = (q or "").strip()
    if not query:
        raise validation_failed({"q": ["The search query must not be empty"]})
    if len(query) > MAX_QUERY_LENGTH:
        raise validation_failed({"q": [f"The search query must be at most {MAX_QUERY_LENGTH} characters"]})
    return query


def _term(text: str, *, phrase: bool) -> QueryTerm | None:
    tokens = tuple(_WORD_RE.findall(text.casefold()))
    if not tokens:
        return None
    if len(tokens) == 1 and not phrase and tokens[0] in STOPWORDS:
        return None
    return QueryTerm(tokens)


def parse_query(query: str) -> ParsedQuery:
    """Parse the ``websearch`` subset: quoted phrases, ``-exclusion``, ``or``."""
    parsed = ParsedQuery(alternatives=[[]])
    for match in _QUERY_TOKEN_RE.finditer(query.translate(_QUOTES)):
        negate_phrase, phrase, word = match.group(1), match.group(2), match.group(3)
        if phrase is not None:
            term = _term(phrase, phrase=True)
            negated = negate_phrase == "-"
        else:
            if word.casefold() == "or":
                if parsed.alternatives[-1]:
                    parsed.alternatives.append([])
                continue
            negated = word.startswith("-") and len(word) > 1
            term = _term(word[1:] if negated else word, phrase=False)
        if term is None:
            continue
        if negated:
            parsed.excluded.append(term)
        else:
            parsed.alternatives[-1].append(term)
    parsed.alternatives = [alt for alt in parsed.alternatives if alt]
    return parsed


# --------------------------------------------------------------------------- matching
def stem(token: str) -> str:
    """Prefix used for inflected Hungarian forms: drop about a quarter of a longer word (at least 4 kept)."""
    if len(token) <= 4:
        return token
    return token[: max(4, len(token) - max(1, len(token) // 4))]


def match_token(query_token: str, token: str) -> float:
    """1.0 for an exact match, :data:`_PREFIX_WEIGHT` for a stem-prefix match, 0 otherwise."""
    if token == query_token:
        return 1.0
    if len(query_token) < 3 or query_token.isdigit():
        return 0.0
    return _PREFIX_WEIGHT if token.startswith(stem(query_token)) else 0.0


Token = tuple[str, int, int]  # (casefolded token, start, end) in the original text


def tokenize(text: str) -> list[Token]:
    return [(m.group().casefold(), m.start(), m.end()) for m in _WORD_RE.finditer(text)]


def _term_hits(term: QueryTerm, tokens: list[Token]) -> list[tuple[int, int, float]]:
    size = len(term.tokens)
    hits: list[tuple[int, int, float]] = []
    for index in range(len(tokens) - size + 1):
        weight = 1.0
        for offset, query_token in enumerate(term.tokens):
            token_weight = match_token(query_token, tokens[index + offset][0])
            if token_weight == 0.0:
                weight = 0.0
                break
            weight = min(weight, token_weight)
        if weight > 0.0:
            hits.append((tokens[index][1], tokens[index + size - 1][2], weight))
    return hits


@dataclass(frozen=True)
class ChunkMatch:
    score: float
    spans: list[tuple[int, int]]  # merged, sorted spans in the chunk text


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def match_text(parsed: ParsedQuery, text: str) -> ChunkMatch | None:
    """Score ``text`` against the query (SQLite backend), or ``None`` if it does not match."""
    tokens = tokenize(text)
    if not tokens:
        return None
    if any(_term_hits(term, tokens) for term in parsed.excluded):
        return None
    best: ChunkMatch | None = None
    length_norm = 1.0 + len(tokens) / 400.0
    for alternative in parsed.alternatives:
        score = 0.0
        spans: list[tuple[int, int]] = []
        for term in alternative:
            hits = _term_hits(term, tokens)
            if not hits:
                break
            weighted = sum(weight for _, _, weight in hits)
            score += 1.0 + math.log1p(weighted)
            spans.extend((start, end) for start, end, _ in hits)
        else:
            candidate = ChunkMatch(score=round(score / length_norm, 4), spans=_merge(spans))
            if best is None or candidate.score > best.score:
                best = candidate
    return best


def highlight_spans(parsed: ParsedQuery, text: str) -> list[tuple[int, int]]:
    """Spans of every include-term hit in ``text`` (used for PostgreSQL results)."""
    tokens = tokenize(text)
    spans: list[tuple[int, int]] = []
    for alternative in parsed.alternatives:
        for term in alternative:
            spans.extend((start, end) for start, end, _ in _term_hits(term, tokens))
    return _merge(spans)


# --------------------------------------------------------------------------- snippets
def build_snippet(
    text: str, spans: list[tuple[int, int]], *, length: int = SNIPPET_CHARS
) -> tuple[str, list[tuple[int, int]]]:
    """Plain-text window of ~``length`` characters around the first span + highlights relative to it."""
    if len(text) <= length:
        start, end = 0, len(text)
    else:
        anchor_start, anchor_end = spans[0] if spans else (0, 0)
        start = max(0, anchor_start - length // 4)
        end = min(len(text), start + length)
        start = max(0, end - length)
        if start > 0:
            boundary = next(
                (i for i in range(start, min(anchor_start, start + _SNAP_CHARS)) if text[i].isspace()), None
            )
            if boundary is not None:
                start = boundary + 1
        if end < len(text):
            boundary = next(
                (i for i in range(end, max(anchor_end, end - _SNAP_CHARS), -1) if text[i].isspace()), None
            )
            if boundary is not None:
                end = boundary
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    snippet = prefix + text[start:end].translate(_SNIPPET_SPACES) + suffix
    shift = len(prefix) - start
    highlights = [
        (max(s, start) + shift, min(e, end) + shift) for s, e in spans if max(s, start) < min(e, end)
    ]
    return snippet, highlights


# --------------------------------------------------------------------------- backends
_BASE_COLUMNS = (
    Chunk.id,
    Chunk.document_id,
    Chunk.page_no,
    Chunk.chunk_index,
    Chunk.text,
    Chunk.language,
    Document.filename,
    Document.created_at,
    DocumentPage.label,
)


def _base_query(firm_id: uuid.UUID, case_id: uuid.UUID) -> Any:
    """Chunks of the case's ready documents with filename and page label (a ``Select``)."""
    return (
        select(*_BASE_COLUMNS)
        .join(Document, Document.id == Chunk.document_id)
        .join(DocumentPage, DocumentPage.id == Chunk.page_id)
        .where(
            Chunk.firm_id == firm_id,
            Chunk.case_id == case_id,
            Document.firm_id == firm_id,
            Document.case_id == case_id,
            Document.status == "ready",
        )
    )


def _hit(row: Row[Any], score: float, spans: list[tuple[int, int]]) -> SearchHit:
    snippet, highlights = build_snippet(row.text, spans)
    return SearchHit(
        chunk_id=row.id,
        document_id=row.document_id,
        filename=row.filename,
        page_no=row.page_no,
        label=row.label,
        snippet=snippet,
        highlights=highlights,
        score=score,
        language=row.language,
    )


def _search_postgres(
    db: Session, firm_id: uuid.UUID, case_id: uuid.UUID, query: str, parsed: ParsedQuery, limit: int
) -> list[SearchHit]:
    config: ColumnElement[Any] = literal_column(
        "'hungarian'::regconfig"
    )  # constant SQL, identical to the index expression
    vector = func.to_tsvector(config, Chunk.text)
    tsquery = func.websearch_to_tsquery(config, query)
    rank = func.ts_rank(vector, tsquery).label("rank")
    stmt = (
        _base_query(firm_id, case_id)
        .add_columns(rank)
        .where(vector.op("@@")(tsquery))
        .order_by(rank.desc(), Document.created_at, Document.id, Chunk.chunk_index)
        .limit(limit)
    )
    return [
        _hit(row, round(float(row.rank), 4), highlight_spans(parsed, row.text)) for row in db.execute(stmt)
    ]


def _search_python(
    db: Session, firm_id: uuid.UUID, case_id: uuid.UUID, parsed: ParsedQuery, limit: int
) -> list[SearchHit]:
    stmt = _base_query(firm_id, case_id).order_by(Document.created_at, Document.id, Chunk.chunk_index)
    heap: list[tuple[float, int, int, Row[Any], ChunkMatch]] = []
    for order, row in enumerate(db.execute(stmt.execution_options(yield_per=500))):
        match = match_text(parsed, row.text)
        if match is None:
            continue
        entry = (match.score, -order, order, row, match)
        if len(heap) < limit:
            heapq.heappush(heap, entry)
        elif entry[:2] > heap[0][:2]:
            heapq.heapreplace(heap, entry)
    ranked = sorted(heap, key=lambda item: (-item[0], item[2]))
    return [_hit(row, match.score, match.spans) for _, _, _, row, match in ranked]


def search(
    db: Session, firm_id: uuid.UUID, case_id: uuid.UUID, q: str | None, limit: int = DEFAULT_LIMIT
) -> list[SearchHit]:
    """Ranked hits for ``q`` among the ready documents of ``case_id`` (scoped to ``firm_id``)."""
    query = validate_query(q)
    limit = max(1, min(int(limit), MAX_LIMIT))
    parsed = parse_query(query)
    if db.get_bind().dialect.name == "postgresql":
        return _search_postgres(db, firm_id, case_id, query, parsed, limit)
    if parsed.is_empty:
        return []
    return _search_python(db, firm_id, case_id, parsed, limit)


__all__ = [
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "MAX_QUERY_LENGTH",
    "SNIPPET_CHARS",
    "ParsedQuery",
    "QueryTerm",
    "SearchHit",
    "build_snippet",
    "highlight_spans",
    "match_text",
    "parse_query",
    "search",
    "stem",
    "validate_query",
]
