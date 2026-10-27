"""Full-text search over the chunks of one case, per content language.

Every chunk is searched with the profile of its language (``languages.SEARCH_PROFILE_OF``):

* ``hungarian`` (``hu``) and ``english`` (``en``): PostgreSQL matches
  ``to_tsvector('<config>', chunks.text) @@ websearch_to_tsquery('<config>', :q)`` and ranks with ``ts_rank``;
  ``websearch_to_tsquery`` never raises on syntax. The Python path uses casefolded tokens that keep their
  accents: a query word matches a token exactly, or by a Hungarian-friendly prefix "stem" (``szerződésben``
  matches ``szerződést``).
* ``deva`` (``hi``, ``mr``): ``to_tsvector('simple', translate(chunks.text, FROM, TO)) @@ to_tsquery('simple',
  :dq)``. ``translate`` folds Devanagari digits, the danda, chandrabindu, the nukta and the nukta letters
  (``text.scripts.fold_search``). The tsquery text is built here (:func:`deva_tsquery`): a word is matched
  as the prefix of its light stem (``lexicon.deva_stem``; ``न्यायालय`` matches ``न्यायालयात``), exactly
  when it is short or all digits, and an identifier such as ``14.09.2026`` as one quoted operand, which
  PostgreSQL's parser splits exactly like the stored text. Hindi and Marathi stopwords are skipped.

Every vector expression is written exactly like its migration index (``ix_chunks_fts``, the partial
``ix_chunks_fts_en`` / ``ix_chunks_fts_deva``). The regconfig names, the ``translate`` arguments and the
language predicates are SQL constants from this module, never bound parameters: a parameter would defeat
index-expression matching, could let input reach ``regconfig``, and in a generic plan (psycopg prepares a
statement after 5 executions) the partial-index predicates could no longer be proved. Only the query strings
are bound.

A cheap pre-query gives the languages of the case's ready documents. A case whose ready documents are all
``hu`` runs exactly the statement used before content languages existed. Otherwise there is one ``OR`` branch
per profile, with the language predicate first, so each row computes only its own language's vector.

**SQLite** (development / tests) scans the case's chunks in Python, with each row's profile (the query is
parsed lazily, once per profile). Scoring is simple: per-term ``1 + log(1 + hits)`` (prefix hits weigh 0.6),
mildly normalised by chunk length.

Every profile supports the ``websearch`` syntax subset: ``"exact phrase"``, ``-excluded``, ``a or b``. Words
that contain punctuation (``EM-2026/0147``) are matched as phrases. An exclusion applies to the whole query,
``(a | b) & !c``, in the ``deva`` branch and on SQLite; the ``hungarian`` and ``english`` branches on
PostgreSQL keep ``websearch_to_tsquery``'s precedence, ``a | (b & !c)`` (today's Hungarian behaviour).

Queries are NFC-normalised and stripped of invisible code points first (``text.scripts.normalize_query``),
like the stored text: a decomposed (macOS) or pasted query compares like a typed one. Stored text is never
folded; only search keys are.

Digits are script-neutral (product owner, 2026-10-26): in the ``hungarian`` and ``english`` branches a query
with Devanagari digits runs in both digit forms (:func:`digit_forms`): as typed, which finds Devanagari digits
written in such a passage as before, or with Latin digits (``text.scripts.fold_deva_digits``; ``००४५१२`` also
as ``004512``), which finds the numbers those passages usually write. An excluded word with Devanagari digits
is excluded in both forms. PostgreSQL ORs the two ``websearch_to_tsquery`` values (``||``) and ranks a
passage by the better of the two; SQLite ORs the two parsed queries. This is query-side only: the stored text
and the index expressions stay as they are (no migration, no re-index), and a GIN expression index serves any
``tsquery`` value. A query without Devanagari digits is unchanged, byte for byte, so its statement and its
results are too; the Latin-digit query ``004512`` still finds only ``004512`` there.

Results carry a plain-text snippet (~240 characters around the first hit, line breaks shown as spaces, ``…``
where text was cut) and highlight offsets ``[start, end)`` relative to the snippet. No markup is ever added:
the frontend renders the snippet as text.
"""

from __future__ import annotations

import heapq
import math
import re
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Literal, NamedTuple

from sqlalchemy import (
    BindParameter,
    ColumnElement,
    Row,
    and_,
    bindparam,
    case,
    func,
    literal_column,
    or_,
    select,
)
from sqlalchemy.orm import Session

from verdictum.errors import validation_failed
from verdictum.languages import CONTENT_LANGUAGES, SEARCH_PROFILE_OF, is_content_language
from verdictum.models import Chunk, Document, DocumentPage
from verdictum.text.lexicon import DEVA_STOPWORDS, deva_stem
from verdictum.text.scripts import (
    SEARCH_FOLD_FROM,
    SEARCH_FOLD_TO,
    WORD_RE,
    fold_deva_digits,
    fold_search,
    normalize_query,
    sql_unicode_literal,
)

MAX_QUERY_LENGTH = 200
DEFAULT_LIMIT = 20
MAX_LIMIT = 50
SNIPPET_CHARS = 240
_SNAP_CHARS = 24
_PREFIX_WEIGHT = 0.6

SearchProfile = Literal["hungarian", "english", "deva"]
# Branch order of the PostgreSQL statement.
_PROFILES: Final[tuple[SearchProfile, ...]] = ("hungarian", "english", "deva")
_REGCONFIG: Final[Mapping[SearchProfile, str]] = {
    "hungarian": "'hungarian'::regconfig",
    "english": "'english'::regconfig",
    "deva": "'simple'::regconfig",
}
# translate() arguments of the deva vector, identical to the ix_chunks_fts_deva expression (migration 0002).
_FOLD_FROM_SQL: Final = sql_unicode_literal(SEARCH_FOLD_FROM)
_FOLD_TO_SQL: Final = sql_unicode_literal(SEARCH_FOLD_TO)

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
# Compared with folded query tokens (the lexicon stores plain NFC words).
_DEVA_STOPWORDS: Final[frozenset[str]] = frozenset(fold_search(word.casefold()) for word in DEVA_STOPWORDS)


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
    tokens: tuple[str, ...]  # casefolded (deva: also fold_search-ed); several tokens = phrase
    # deva only: per token the stem prefix it also matches (None: exact match only). None for hu/en terms,
    # which use match_token().
    prefixes: tuple[str | None, ...] | None = None
    # deva only: the to_tsquery operands of the term, one per query word, joined with <->.
    operands: tuple[str, ...] = ()

    @property
    def is_phrase(self) -> bool:
        return len(self.tokens) > 1


@dataclass
class ParsedQuery:
    alternatives: list[list[QueryTerm]] = field(default_factory=list)  # OR of ANDs
    excluded: list[QueryTerm] = field(default_factory=list)
    profile: SearchProfile = "hungarian"

    @property
    def is_empty(self) -> bool:
        return not any(self.alternatives)


def profile_of(language: str) -> SearchProfile:
    """Search profile of a content language; an unknown code gives ``hungarian`` (as before)."""
    return SEARCH_PROFILE_OF[language] if is_content_language(language) else "hungarian"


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
    tokens = tuple(WORD_RE.findall(text.casefold()))
    if not tokens:
        return None
    if len(tokens) == 1 and not phrase and tokens[0] in STOPWORDS:
        return None
    return QueryTerm(tokens)


def _tsquery_lexeme(value: str) -> str:
    """A quoted ``to_tsquery`` operand (``'`` doubled, ``\\`` escaped)."""
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def _deva_prefix(token: str) -> str | None:
    """The stem a deva query token also matches as a prefix; ``None`` (exact) for short or digit tokens."""
    if len(token) < 3 or token.isdigit():
        return None
    return deva_stem(token)


def _deva_term(text: str, *, phrase: bool) -> QueryTerm | None:
    tokens: list[str] = []
    prefixes: list[str | None] = []
    operands: list[str] = []
    for word in text.split():
        key = fold_search(word.casefold())
        found = list(WORD_RE.finditer(key))
        if not found:
            continue
        if len(found) == 1:
            token = found[0].group()
            prefix = _deva_prefix(token)
            operands.append(_tsquery_lexeme(token) if prefix is None else _tsquery_lexeme(prefix) + ":*")
            tokens.append(token)
            prefixes.append(prefix)
        else:
            # An identifier (14.09.2026, EM-2026/0147, रु.4,50,000): PostgreSQL's parser does not split it at
            # every punctuation character (14.09.2026 is one "version" token), so the word is one quoted
            # operand that to_tsquery parses exactly like the stored text. Its tokens match exactly.
            operands.append(_tsquery_lexeme(key[found[0].start() : found[-1].end()]))
            tokens.extend(match.group() for match in found)
            prefixes.extend([None] * len(found))
    if not tokens:
        return None
    if len(tokens) == 1 and not phrase and tokens[0] in _DEVA_STOPWORDS:
        return None
    return QueryTerm(tuple(tokens), tuple(prefixes), tuple(operands))


def _union(first: list[Any], second: list[Any]) -> list[Any]:
    return [*first, *(item for item in second if item not in first)]


def parse_query(query: str, profile: SearchProfile = "hungarian") -> ParsedQuery:
    """Parse the ``websearch`` subset (quoted phrases, ``-exclusion``, ``or``) for a search profile.

    The query is normalised first (:func:`~verdictum.text.scripts.normalize_query`). ``hungarian`` and
    ``english`` share today's tokens and stopwords; ``deva`` folds its tokens and skips Devanagari stopwords.
    A ``hungarian`` or ``english`` query with Devanagari digits matches in both digit forms, as the
    PostgreSQL branches do (:func:`digit_forms`): the alternatives of the query as typed and of the query with
    Latin digits (:func:`~verdictum.text.scripts.fold_deva_digits`), and the excluded terms of both.
    """
    text = normalize_query(query).translate(_QUOTES)
    if profile != "deva":
        latin = fold_deva_digits(text)
        if latin != text:
            typed, folded = _parse(text, profile), _parse(latin, profile)
            return ParsedQuery(
                alternatives=_union(typed.alternatives, folded.alternatives),
                excluded=_union(typed.excluded, folded.excluded),
                profile=profile,
            )
    return _parse(text, profile)


def _parse(text: str, profile: SearchProfile) -> ParsedQuery:
    make_term = _deva_term if profile == "deva" else _term
    parsed = ParsedQuery(alternatives=[[]], profile=profile)
    for match in _QUERY_TOKEN_RE.finditer(text):
        negate_phrase, phrase, word = match.group(1), match.group(2), match.group(3)
        if phrase is not None:
            term = make_term(phrase, phrase=True)
            negated = negate_phrase == "-"
        else:
            if word.casefold() == "or":
                if parsed.alternatives[-1]:
                    parsed.alternatives.append([])
                continue
            negated = word.startswith("-") and len(word) > 1
            term = make_term(word[1:] if negated else word, phrase=False)
        if term is None:
            continue
        if negated:
            parsed.excluded.append(term)
        else:
            parsed.alternatives[-1].append(term)
    parsed.alternatives = [alt for alt in parsed.alternatives if alt]
    return parsed


class DigitForms(NamedTuple):
    """The two ``websearch_to_tsquery`` texts of a query with Devanagari digits (:func:`digit_forms`)."""

    typed: str  # the query as typed
    latin: str  # the query with Latin digits


def digit_forms(query: str) -> DigitForms | None:
    """The query as typed and with Latin digits, for the ``hungarian`` and ``english`` branches on PostgreSQL;
    ``None`` for a query without a Devanagari digit, which is bound as typed (today's statement).

    Each excluded word or phrase with a Devanagari digit is followed by its other digit form in both texts
    (``cheque -००४५१२`` gives ``cheque -००४५१२ -004512`` and ``cheque -004512 -००४५१२``), so the OR of the two
    ``tsquery`` values excludes a passage that has the number in either form, in the same place of
    ``websearch_to_tsquery``'s precedence. An unclosed excluded phrase is closed first. Only ``"`` delimits a
    phrase, as for ``websearch_to_tsquery``; the digits are folded one for one, so offsets agree in both
    texts.
    """
    latin = fold_deva_digits(query)
    if latin == query:
        return None
    typed_parts: list[str] = []
    latin_parts: list[str] = []
    start = 0
    for match in _QUERY_TOKEN_RE.finditer(query):
        negate_phrase, phrase, word = match.group(1), match.group(2), match.group(3)
        if phrase is not None and negate_phrase == "-":
            body, closing = phrase, "" if match.end() - match.start() == len(phrase) + 3 else '"'
            template = ' -"{}"'
        elif word is not None and word.startswith("-") and len(word) > 1:
            body, closing, template = word[1:], "", " -{}"
        else:
            continue
        folded = fold_deva_digits(body)
        if folded == body:
            continue
        typed_parts.append(query[start : match.end()] + closing + template.format(folded))
        latin_parts.append(latin[start : match.end()] + closing + template.format(body))
        start = match.end()
    return DigitForms("".join([*typed_parts, query[start:]]), "".join([*latin_parts, latin[start:]]))


def _grouped(parts: list[str], operator: str) -> str:
    joined = f" {operator} ".join(parts)
    return f"( {joined} )" if len(parts) > 1 else joined


def deva_tsquery(parsed: ParsedQuery) -> str | None:
    """``to_tsquery('simple', …)`` text of a ``deva`` query, or ``None`` when nothing is left to search.

    Terms of an alternative are joined with ``&``, alternatives with ``|`` and the words of a phrase with
    ``<->``; exclusions apply to the whole query: ``( alt1 | alt2 ) & !( excl1 | excl2 )``. The result is a
    bound parameter.
    """
    if parsed.profile != "deva":
        raise ValueError("deva_tsquery() needs a query parsed with the deva profile")
    if parsed.is_empty:
        return None
    alternatives = [[_grouped(list(term.operands), "<->") for term in alt] for alt in parsed.alternatives]
    if len(alternatives) == 1:
        text = "( " + " & ".join(alternatives[0]) + " )"
    else:
        text = "( " + " | ".join(_grouped(terms, "&") for terms in alternatives) + " )"
    if parsed.excluded:
        text += " & !( " + " | ".join(_grouped(list(t.operands), "<->") for t in parsed.excluded) + " )"
    return text


class _ProfileQueries:
    """One query, parsed on first use per search profile."""

    def __init__(self, query: str) -> None:
        self.query = query
        self._parsed: dict[SearchProfile, ParsedQuery] = {}

    def get(self, profile: SearchProfile) -> ParsedQuery:
        parsed = self._parsed.get(profile)
        if parsed is None:
            parsed = self._parsed[profile] = parse_query(self.query, profile)
        return parsed

    def for_language(self, language: str) -> ParsedQuery:
        return self.get(profile_of(language))


# --------------------------------------------------------------------------- matching
def stem(token: str) -> str:
    """Prefix used for inflected Hungarian forms: drop about a quarter of a longer word (at least 4 kept)."""
    if len(token) <= 4:
        return token
    return token[: max(4, len(token) - max(1, len(token) // 4))]


def match_token(query_token: str, token: str) -> float:
    """1.0 for an exact match, :data:`_PREFIX_WEIGHT` for a stem-prefix match, 0 otherwise (hu/en)."""
    if token == query_token:
        return 1.0
    if len(query_token) < 3 or query_token.isdigit():
        return 0.0
    return _PREFIX_WEIGHT if token.startswith(stem(query_token)) else 0.0


def _token_weight(term: QueryTerm, offset: int, token: str) -> float:
    query_token = term.tokens[offset]
    if term.prefixes is None:
        return match_token(query_token, token)
    if token == query_token:
        return 1.0
    prefix = term.prefixes[offset]  # the same rule as the deva tsquery operand ('stem':* or exact)
    return _PREFIX_WEIGHT if prefix is not None and token.startswith(prefix) else 0.0


Token = tuple[str, int, int]  # (casefolded token, start, end) in the original text; deva: folded too


def tokenize(text: str, profile: SearchProfile = "hungarian") -> list[Token]:
    """:data:`~verdictum.text.scripts.WORD_RE` tokens of ``text`` with offsets into the original text.

    ``deva`` tokens are also folded (``fold_search``), so a folded token can be shorter than its span.
    """
    if profile != "deva":
        return [(m.group().casefold(), m.start(), m.end()) for m in WORD_RE.finditer(text)]
    tokens: list[Token] = []
    for m in WORD_RE.finditer(text):
        key = fold_search(m.group().casefold())
        if key:  # a stray nukta folds to nothing
            tokens.append((key, m.start(), m.end()))
    return tokens


def _term_hits(term: QueryTerm, tokens: list[Token]) -> list[tuple[int, int, float]]:
    size = len(term.tokens)
    hits: list[tuple[int, int, float]] = []
    for index in range(len(tokens) - size + 1):
        weight = 1.0
        for offset in range(size):
            token_weight = _token_weight(term, offset, tokens[index + offset][0])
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
    tokens = tokenize(text, parsed.profile)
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
    tokens = tokenize(text, parsed.profile)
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


# --------------------------------------------------------------------------- PostgreSQL statement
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


def _base_query(firm_id: uuid.UUID | None, case_id: uuid.UUID | None) -> Any:
    """Chunks of the case's ready documents with filename and page label (a ``Select``).

    ``None`` leaves that filter out (only for EXPLAIN tests of the index plans; the API always passes both).
    """
    conditions: list[ColumnElement[bool]] = []
    if firm_id is not None:
        conditions.append(Chunk.firm_id == firm_id)
    if case_id is not None:
        conditions.append(Chunk.case_id == case_id)
    if firm_id is not None:
        conditions.append(Document.firm_id == firm_id)
    if case_id is not None:
        conditions.append(Document.case_id == case_id)
    conditions.append(Document.status == "ready")
    return (
        select(*_BASE_COLUMNS)
        .join(Document, Document.id == Chunk.document_id)
        .join(DocumentPage, DocumentPage.id == Chunk.page_id)
        .where(*conditions)
    )


def _language_predicate(profile: SearchProfile) -> ColumnElement[bool]:
    """``chunks.language = 'en'`` / ``chunks.language IN ('hi', 'mr')``: literal SQL, equal to the partial
    index predicates. The codes come from :data:`~verdictum.languages.CONTENT_LANGUAGES`, never from input."""
    codes: list[ColumnElement[str]] = [
        literal_column(f"'{code}'") for code in CONTENT_LANGUAGES if SEARCH_PROFILE_OF[code] == profile
    ]
    return Chunk.language == codes[0] if len(codes) == 1 else Chunk.language.in_(codes)


def _vector(profile: SearchProfile) -> ColumnElement[Any]:
    config: ColumnElement[Any] = literal_column(_REGCONFIG[profile])
    if profile == "deva":
        text: ColumnElement[Any] = func.translate(
            Chunk.text, literal_column(_FOLD_FROM_SQL), literal_column(_FOLD_TO_SQL)
        )
        return func.to_tsvector(config, text)
    return func.to_tsvector(config, Chunk.text)


def _either_digit_form(
    vector: ColumnElement[Any],
    config: ColumnElement[Any],
    typed: BindParameter[str],
    latin: BindParameter[str],
) -> tuple[ColumnElement[bool], ColumnElement[Any]]:
    """Match and rank of a ``hungarian`` or ``english`` branch for a query with Devanagari digits:
    ``vector @@ (websearch_to_tsquery(typed) || websearch_to_tsquery(latin))``, ranked by the better of the
    two ``ts_rank`` values. The ``||`` value is still a constant ``tsquery``, so the GIN expression index
    serves it."""
    typed_query = func.websearch_to_tsquery(config, typed)
    latin_query = func.websearch_to_tsquery(config, latin)
    match = vector.op("@@")(typed_query.op("||")(latin_query).self_group())
    return match, func.greatest(func.ts_rank(vector, typed_query), func.ts_rank(vector, latin_query))


def _digit_params(forms: DigitForms) -> tuple[BindParameter[str], BindParameter[str]]:
    return bindparam("q", forms.typed), bindparam("q_latin", forms.latin)


def _hungarian_statement(
    query: str, *, firm_id: uuid.UUID | None, case_id: uuid.UUID | None, limit: int
) -> Any:
    """The statement used before content languages existed, unchanged (pinned by a golden-string test) for a
    query without Devanagari digits; with them, its match and rank take both digit forms
    (:func:`_either_digit_form`)."""
    config: ColumnElement[Any] = literal_column(
        "'hungarian'::regconfig"
    )  # constant SQL, identical to the index expression
    vector = func.to_tsvector(config, Chunk.text)
    forms = digit_forms(query)
    if forms is None:
        tsquery = func.websearch_to_tsquery(config, query)
        match: ColumnElement[bool] = vector.op("@@")(tsquery)
        rank_expr: ColumnElement[Any] = func.ts_rank(vector, tsquery)
    else:
        match, rank_expr = _either_digit_form(vector, config, *_digit_params(forms))
    rank = rank_expr.label("rank")
    return (
        _base_query(firm_id, case_id)
        .add_columns(rank)
        .where(match)
        .order_by(rank.desc(), Document.created_at, Document.id, Chunk.chunk_index)
        .limit(limit)
    )


def search_statement(
    query: str,
    languages: Iterable[str],
    *,
    firm_id: uuid.UUID | None,
    case_id: uuid.UUID | None,
    limit: int = DEFAULT_LIMIT,
) -> Any | None:
    """The PostgreSQL search statement (a ``Select`` with a ``rank`` column) over chunks in ``languages``.

    ``query`` is the normalised query (:func:`~verdictum.text.scripts.normalize_query`). ``languages`` are
    the content languages of the case's ready documents: exactly ``{"hu"}`` gives today's statement; any other
    set one ``OR`` branch per search profile present. ``None`` when no branch has anything to search (no
    languages, a deva-only case and a stopword-only query, or a query of exclusions only). A query of
    exclusions only (``-memo``) finds nothing in any branch, as on SQLite: ``websearch_to_tsquery`` would turn
    it into "every passage without the word" for Hungarian and English passages only. ``firm_id`` and
    ``case_id`` must be passed; ``None`` is for EXPLAIN tests of the index plans only.

    A query with Devanagari digits runs in both digit forms in the Hungarian and English branches
    (:func:`digit_forms`, :func:`_either_digit_form`; the typed form bound as ``q``, the Latin one as
    ``q_latin``). The deva branch folds the digits on both sides anyway. A query without Devanagari digits
    gets the statement it got before, byte for byte.
    """
    present = set(languages)
    if present == {"hu"}:
        return _hungarian_statement(query, firm_id=firm_id, case_id=case_id, limit=limit)
    profiles = {profile_of(language) for language in present}
    forms = digit_forms(query)
    query_param: BindParameter[str] = bindparam("q", query)
    digit_params = None if forms is None else _digit_params(forms)
    branches: list[tuple[ColumnElement[bool], ColumnElement[bool], ColumnElement[Any]]] = []
    for profile in _PROFILES:
        if profile not in profiles:
            continue
        config: ColumnElement[Any] = literal_column(_REGCONFIG[profile])
        vector = _vector(profile)
        if profile == "deva":
            deva_query = deva_tsquery(parse_query(query, "deva"))
            if deva_query is None:
                continue  # every word is a stopword
            tsquery = func.to_tsquery(config, bindparam("dq", deva_query))
        else:
            parsed = parse_query(query, profile)
            if parsed.is_empty and parsed.excluded:
                continue  # exclusions only (the deva branch and SQLite find nothing for them either)
            if digit_params is not None:
                branches.append(
                    (_language_predicate(profile), *_either_digit_form(vector, config, *digit_params))
                )
                continue
            tsquery = func.websearch_to_tsquery(config, query_param)
        branches.append(
            (_language_predicate(profile), vector.op("@@")(tsquery), func.ts_rank(vector, tsquery))
        )
    if not branches:
        return None
    # ts_rank values of different configurations are only roughly comparable; within a language the order
    # is unchanged. Only the row's own branch is evaluated (CASE, and the predicate first in each AND).
    rank_expr: ColumnElement[Any] = (
        branches[0][2]
        if len(branches) == 1
        else case(*((predicate, rank) for predicate, _, rank in branches[:-1]), else_=branches[-1][2])
    )
    rank = rank_expr.label("rank")
    return (
        _base_query(firm_id, case_id)
        .add_columns(rank)
        .where(or_(*(and_(predicate, match) for predicate, match, _ in branches)))
        .order_by(rank.desc(), Document.created_at, Document.id, Chunk.chunk_index)
        .limit(limit)
    )


# --------------------------------------------------------------------------- backends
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


def _ready_languages(db: Session, firm_id: uuid.UUID, case_id: uuid.UUID) -> set[str]:
    """Content languages of the case's ready documents (a few hundred documents at most per case)."""
    stmt = (
        select(Document.content_language)
        .where(Document.firm_id == firm_id, Document.case_id == case_id, Document.status == "ready")
        .distinct()
    )
    return set(db.scalars(stmt))


def _search_postgres(
    db: Session, firm_id: uuid.UUID, case_id: uuid.UUID, queries: _ProfileQueries, limit: int
) -> list[SearchHit]:
    languages = _ready_languages(db, firm_id, case_id)
    stmt = search_statement(queries.query, languages, firm_id=firm_id, case_id=case_id, limit=limit)
    if stmt is None:
        return []
    return [
        _hit(row, round(float(row.rank), 4), highlight_spans(queries.for_language(row.language), row.text))
        for row in db.execute(stmt)
    ]


def _search_python(
    db: Session, firm_id: uuid.UUID, case_id: uuid.UUID, queries: _ProfileQueries, limit: int
) -> list[SearchHit]:
    stmt = _base_query(firm_id, case_id).order_by(Document.created_at, Document.id, Chunk.chunk_index)
    heap: list[tuple[float, int, int, Row[Any], ChunkMatch]] = []
    for order, row in enumerate(db.execute(stmt.execution_options(yield_per=500))):
        parsed = queries.for_language(row.language)
        if parsed.is_empty:
            continue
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
    query = normalize_query(validate_query(q)).strip()
    limit = max(1, min(int(limit), MAX_LIMIT))
    if not query:  # nothing but invisible characters
        return []
    queries = _ProfileQueries(query)
    if db.get_bind().dialect.name == "postgresql":
        return _search_postgres(db, firm_id, case_id, queries, limit)
    if queries.get("hungarian").is_empty and queries.get("deva").is_empty:
        return []
    return _search_python(db, firm_id, case_id, queries, limit)


__all__ = [
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "MAX_QUERY_LENGTH",
    "SNIPPET_CHARS",
    "DigitForms",
    "ParsedQuery",
    "QueryTerm",
    "SearchHit",
    "SearchProfile",
    "build_snippet",
    "deva_tsquery",
    "digit_forms",
    "highlight_spans",
    "match_text",
    "parse_query",
    "profile_of",
    "search",
    "search_statement",
    "stem",
    "tokenize",
    "validate_query",
]
