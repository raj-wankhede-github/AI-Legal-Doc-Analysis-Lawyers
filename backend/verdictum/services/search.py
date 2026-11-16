"""Full-text search over the chunks of one case, per content language.

Every chunk is searched with the profile of its language (``languages.SEARCH_PROFILE_OF``):

* ``hungarian`` (``hu``) and ``english`` (``en``): the Python path uses casefolded tokens that keep their
  accents: a query word matches a token exactly, or by a Hungarian-friendly prefix "stem" (``szerződésben``
  matches ``szerződést``). PostgreSQL matches ``to_tsvector('<config>', chunks.text) @@
  websearch_to_tsquery('<config>', :q)`` (the Snowball stemmer; ``websearch_to_tsquery`` never raises on
  syntax) OR, since 2026-10-27, the same prefix rule on the ``simple`` vector, ``to_tsvector('simple',
  chunks.text) @@ to_tsquery('simple', :pq)`` (:func:`prefix_tsquery`), and ranks by the better ``ts_rank``.
  The Snowball stemmer alone missed passages: it stems ``kötbért`` to ``kötb`` but ``kötbér`` to
  ``kötbér``, puts a hyphenated word before its parts (``műszaki átadás-átvételi``: ``műsz`` 1,
  ``átadás-átvétel`` 2, ``átadás`` 3, so the phrase ``"műszaki átadás"`` never matched), and stores a later
  group of a hyphenated number with its sign (``01-09-987654``: ``-987654``). The prefix arm finds all of
  these, as SQLite does; highlights also mark the words the Snowball stemmer matched
  (:func:`snowball_lexemes`).
* ``deva`` (``hi``, ``mr``): ``to_tsvector('simple', translate(chunks.text, FROM, TO)) @@ to_tsquery('simple',
  :dq)``. ``translate`` folds Devanagari digits, the danda, chandrabindu, the nukta and the nukta letters
  (``text.scripts.fold_search``). The tsquery text is built here (:func:`deva_tsquery`): a word is matched
  as the prefix of its light stem (``lexicon.deva_stem``; ``न्यायालय`` matches ``न्यायालयात``), exactly
  when it is short or all digits, and an identifier such as ``14.09.2026`` as one quoted operand, which
  PostgreSQL's parser splits exactly like the stored text. Hindi and Marathi stopwords are skipped.

Every vector expression is written exactly like its migration index (``ix_chunks_fts``, the partial
``ix_chunks_fts_en`` / ``ix_chunks_fts_deva``, ``ix_chunks_fts_simple`` for the prefix arm). The regconfig
names, the ``translate`` arguments and the language predicates are SQL constants from this module, never bound
parameters: a parameter would defeat index-expression matching, could let input reach ``regconfig``, and in a
generic plan (psycopg prepares a statement after 5 executions) the partial-index predicates could no longer be
proved. Only the query strings are bound.

A cheap pre-query gives the languages of the case's ready documents. A case whose ready documents are all
``hu`` runs the Hungarian statement without a language predicate (the statement used before content languages
existed, plus the prefix arm). Otherwise there is one ``OR`` branch per profile, with the language predicate
first, so each row computes only its own language's vectors.

**SQLite** (development / tests) scans the case's chunks in Python, with each row's profile (the query is
parsed lazily, once per profile). Scoring is simple: per-term ``1 + log(1 + hits)`` (prefix hits weigh 0.6),
mildly normalised by chunk length.

Every profile supports the ``websearch`` syntax subset: ``"exact phrase"``, ``-excluded``, ``a or b``. Words
that contain punctuation (``EM-2026/0147``) are matched as phrases. An exclusion applies to the whole query,
``(a | b) & !c``, in every branch and on SQLite; in the ``hungarian`` and ``english`` branches on PostgreSQL
an excluded word excludes a passage by either rule (Snowball or prefix; until 2026-10-27 they kept
``websearch_to_tsquery``'s precedence, ``a | (b & !c)``). Stopwords are not searched on their own; the words
skipped are reported (:attr:`SearchResult.ignored_words`), so the interface can say why nothing was found.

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
``tsquery`` value. A query without Devanagari digits gets the same statement as the Latin-digit query; the
Latin-digit query ``004512`` still finds only ``004512`` there.

Results carry a plain-text snippet (~240 characters around the first hit, line breaks shown as spaces, ``…``
where text was cut) and highlight offsets ``[start, end)`` relative to the snippet. No markup is ever added:
the frontend renders the snippet as text.

**Across cases** (:func:`run_search_all`, ``GET /api/search``): the same statements over the chunks of every
case the user is a member of (firm filter and the user's case memberships in the query, RLS underneath), with
the languages of those cases' ready documents, so each chunk keeps the search configuration of its language
and its rank. Only the scope of the base query differs (:func:`_member_base_query`); the per-case statements
stay as they are.
"""

from __future__ import annotations

import heapq
import math
import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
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
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from verdictum.errors import validation_failed
from verdictum.languages import CONTENT_LANGUAGES, SEARCH_PROFILE_OF, is_content_language
from verdictum.models import Case, CaseMember, Chunk, Document, DocumentPage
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
    case_id: uuid.UUID | None = None  # set by the search across cases (run_search_all) only


@dataclass(frozen=True)
class QueryTerm:
    tokens: tuple[str, ...]  # casefolded (deva: also fold_search-ed); several tokens = phrase
    # deva only: per token the stem prefix it also matches (None: exact match only). None for hu/en terms,
    # which use match_token().
    prefixes: tuple[str | None, ...] | None = None
    # The to_tsquery('simple') operands of the term, one per query word, joined with <->: the deva branch's
    # query, and for hu/en terms the prefix arm of the PostgreSQL statement (match_token()'s rule).
    operands: tuple[str, ...] = ()
    # hu/en only: the term as typed (casefolded, single spaces), for the Snowball exclusion on PostgreSQL.
    source: str = ""

    @property
    def is_phrase(self) -> bool:
        return len(self.tokens) > 1


@dataclass
class ParsedQuery:
    alternatives: list[list[QueryTerm]] = field(default_factory=list)  # OR of ANDs
    excluded: list[QueryTerm] = field(default_factory=list)
    profile: SearchProfile = "hungarian"
    # Words of the query that were not searched because they are stopwords (as typed), in query order.
    ignored: list[str] = field(default_factory=list)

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


def _tsquery_lexeme(value: str) -> str:
    """A quoted ``to_tsquery`` operand (``'`` doubled, ``\\`` escaped)."""
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def _prefix_operand(token: str) -> str:
    """The ``to_tsquery('simple', …)`` operand of one hungarian/english query token, by :func:`match_token`'s
    rule: the stem as a prefix (``'kötbé':*`` also finds ``kötbért`` and ``kötbérigény``), exact for tokens
    shorter than 3 characters. A number is exact, and also matches the signed form PostgreSQL's parser stores
    for a number after a hyphen (``01-09-987654`` is ``01``, ``-09``, ``-987654``)."""
    if token.isdigit():
        return f"( {_tsquery_lexeme(token)} | {_tsquery_lexeme('-' + token)} )"
    if len(token) < 3:
        return _tsquery_lexeme(token)
    return _tsquery_lexeme(stem(token)) + ":*"


def _term(text: str, *, phrase: bool) -> QueryTerm | None:
    folded = text.casefold()
    tokens = tuple(WORD_RE.findall(folded))
    if not tokens:
        return None
    if len(tokens) == 1 and not phrase and tokens[0] in STOPWORDS:
        return None
    operands: list[str] = []
    for word in folded.split():
        found = list(WORD_RE.finditer(word))
        if len(found) == 1:
            operands.append(_prefix_operand(found[0].group()))
        elif found:
            # An identifier (EM-2026/0147, 4,50,000): one quoted operand, which PostgreSQL's parser splits
            # exactly like the stored text (as in the deva branch). Its tokens match exactly.
            operands.append(_tsquery_lexeme(word[found[0].start() : found[-1].end()]))
    return QueryTerm(tokens, operands=tuple(operands), source=" ".join(folded.split()))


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
                ignored=_union(typed.ignored, folded.ignored),
            )
    return _parse(text, profile)


def _is_stopword(word: str, profile: SearchProfile) -> bool:
    """``word`` (one unquoted query word) is a single stopword of ``profile``, which :func:`_parse` skips."""
    if profile == "deva":
        tokens = WORD_RE.findall(fold_search(word.casefold()))
        return len(tokens) == 1 and tokens[0] in _DEVA_STOPWORDS
    tokens = WORD_RE.findall(word.casefold())
    return len(tokens) == 1 and tokens[0] in STOPWORDS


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
            if term is None and not negated and _is_stopword(word, profile) and word not in parsed.ignored:
                parsed.ignored.append(word)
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
    text = _included_tsquery(parsed.alternatives)
    if parsed.excluded:
        text += " & !" + _excluded_tsquery(parsed.excluded)
    return text


def _included_tsquery(alternatives: list[list[QueryTerm]]) -> str:
    """``( t1 & t2 )`` or ``( alt1 | alt2 )`` of the terms' operands (a phrase's joined with ``<->``)."""
    texts = [[_grouped(list(term.operands), "<->") for term in alt] for alt in alternatives]
    if len(texts) == 1:
        return "( " + " & ".join(texts[0]) + " )"
    return "( " + " | ".join(_grouped(terms, "&") for terms in texts) + " )"


def _excluded_tsquery(excluded: list[QueryTerm]) -> str:
    """``( excl1 | excl2 )`` of the excluded terms' operands."""
    return "( " + " | ".join(_grouped(list(t.operands), "<->") for t in excluded) + " )"


def prefix_tsquery(parsed: ParsedQuery) -> str | None:
    """``to_tsquery('simple', …)`` text of the prefix arm of the hungarian and english branches on PostgreSQL:
    the included terms with :func:`match_token`'s rule (stem prefix, exact short words and numbers), the
    SQLite matching, which also finds what the Snowball stemmer misses (``kötbér`` -> ``kötbért``) and a
    phrase ending on the first half of a hyphenated word (``"műszaki átadás"`` -> ``műszaki
    átadás-átvételi``). ``None`` when nothing is left to search. Exclusions are separate
    (:func:`prefix_exclusion_tsquery`)."""
    if parsed.profile == "deva":
        raise ValueError("prefix_tsquery() needs a query parsed with the hungarian or english profile")
    return None if parsed.is_empty else _included_tsquery(parsed.alternatives)


def prefix_exclusion_tsquery(parsed: ParsedQuery) -> str | None:
    """``to_tsquery('simple', …)`` text of the excluded terms by :func:`match_token`'s rule, or ``None``."""
    if parsed.profile == "deva":
        raise ValueError(
            "prefix_exclusion_tsquery() needs a query parsed with the hungarian or english profile"
        )
    return _excluded_tsquery(parsed.excluded) if parsed.excluded else None


def snowball_exclusion_query(parsed: ParsedQuery) -> str | None:
    """``websearch_to_tsquery`` text of the excluded terms (``"a" or "b c"``), so the Snowball stems of an
    excluded word exclude a passage in every arm; ``None`` without exclusions."""
    if not parsed.excluded:
        return None
    return " or ".join('"' + term.source.replace('"', " ") + '"' for term in parsed.excluded)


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


def _token_weight(
    term: QueryTerm, offset: int, token: str, lexemes: Mapping[str, str] | None = None
) -> float:
    query_token = term.tokens[offset]
    if term.prefixes is None:
        weight = match_token(query_token, token)
        if weight == 0.0 and lexemes is not None:
            lexeme = lexemes.get(query_token)
            if lexeme is not None and lexemes.get(token) == lexeme:
                return _PREFIX_WEIGHT
        return weight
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


def _term_hits(
    term: QueryTerm, tokens: list[Token], lexemes: Mapping[str, str] | None = None
) -> list[tuple[int, int, float]]:
    size = len(term.tokens)
    hits: list[tuple[int, int, float]] = []
    for index in range(len(tokens) - size + 1):
        weight = 1.0
        for offset in range(size):
            token_weight = _token_weight(term, offset, tokens[index + offset][0], lexemes)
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


def highlight_spans(
    parsed: ParsedQuery, text: str, lexemes: Mapping[str, str] | None = None
) -> list[tuple[int, int]]:
    """Spans of every include-term hit in ``text`` (used for PostgreSQL results). With ``lexemes`` (hungarian
    or english, from :func:`snowball_lexemes`) a word also counts when it has the Snowball lexeme of the
    query word, as in PostgreSQL's match (``napjáig`` and ``napon`` are both ``nap``)."""
    tokens = tokenize(text, parsed.profile)
    spans: list[tuple[int, int]] = []
    for alternative in parsed.alternatives:
        for term in alternative:
            spans.extend((start, end) for start, end, _ in _term_hits(term, tokens, lexemes))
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


def _member_cases(firm_id: uuid.UUID, user_id: uuid.UUID) -> Any:
    """The ids of the cases of ``firm_id`` that ``user_id`` is a member of (any case role): a ``Select``."""
    return select(CaseMember.case_id).where(CaseMember.firm_id == firm_id, CaseMember.user_id == user_id)


def _member_base_query(firm_id: uuid.UUID, user_id: uuid.UUID) -> Any:
    """Chunks of the ready documents of every case ``user_id`` is a member of, with filename, page label and
    the case id (a ``Select``): :func:`_base_query` with the user's memberships instead of one case. A firm
    administrator gets their own cases only, as for every document read."""
    return (
        select(*_BASE_COLUMNS, Chunk.case_id)
        .join(Document, Document.id == Chunk.document_id)
        .join(DocumentPage, DocumentPage.id == Chunk.page_id)
        .where(
            Chunk.firm_id == firm_id,
            Chunk.case_id.in_(_member_cases(firm_id, user_id)),
            Document.firm_id == firm_id,
            Document.case_id.in_(_member_cases(firm_id, user_id)),
            Document.status == "ready",
        )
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


def _prefix_vector() -> ColumnElement[Any]:
    """``to_tsvector('simple', chunks.text)``: the vector of the prefix arm, written exactly like the index
    ``ix_chunks_fts_simple`` (migration 0003)."""
    return func.to_tsvector(literal_column(_REGCONFIG["deva"]), Chunk.text)


@dataclass(frozen=True)
class _PrefixParams:
    """The bound query texts of the prefix arm and the exclusions of the hungarian and english branches; one
    set per statement (both branches parse a query alike, so they share the values)."""

    include: BindParameter[str] | None
    exclude_prefix: BindParameter[str] | None
    exclude_snowball: BindParameter[str] | None

    @classmethod
    def of(cls, parsed: ParsedQuery) -> _PrefixParams:
        include, prefix_out, snowball_out = (
            prefix_tsquery(parsed),
            prefix_exclusion_tsquery(parsed),
            snowball_exclusion_query(parsed),
        )
        return cls(
            None if include is None else bindparam("pq", include),
            None if prefix_out is None else bindparam("px", prefix_out),
            None if snowball_out is None else bindparam("sx", snowball_out),
        )


def _with_prefix_arm(
    snowball: tuple[ColumnElement[bool], ColumnElement[Any]],
    vector: ColumnElement[Any],
    config: ColumnElement[Any],
    params: _PrefixParams,
) -> tuple[ColumnElement[bool], ColumnElement[Any]]:
    """Match and rank of a hungarian or english branch: the Snowball match (``websearch_to_tsquery``) OR the
    prefix arm (:func:`prefix_tsquery` on the ``simple`` vector), ranked by the better of the two; an excluded
    word excludes a passage by either rule (exclusions apply to the whole query, as in the deva branch and on
    SQLite)."""
    match, rank = snowball
    if params.include is None:
        # Nothing to include (a query of exclusions only, or of stopwords only): the Snowball match alone, so
        # a case whose documents are all Hungarian keeps the earlier statement for it.
        return match, rank
    simple: ColumnElement[Any] = literal_column(_REGCONFIG["deva"])
    prefix_vector = _prefix_vector()
    prefix_query = func.to_tsquery(simple, params.include)
    match = or_(match, prefix_vector.op("@@")(prefix_query)).self_group()
    rank = func.greatest(rank, func.ts_rank(prefix_vector, prefix_query))
    if params.exclude_prefix is not None and params.exclude_snowball is not None:
        excluded = or_(
            vector.op("@@")(func.websearch_to_tsquery(config, params.exclude_snowball)),
            prefix_vector.op("@@")(func.to_tsquery(simple, params.exclude_prefix)),
        )
        match = and_(match, ~excluded)
    return match, rank


def _hungarian_statement(query: str, base: Any, limit: int) -> Any:
    """The statement of a case whose ready documents are all Hungarian: the statement used before content
    languages existed (``websearch_to_tsquery`` on the ``hungarian`` vector, without a language predicate),
    OR the prefix arm, minus the exclusions by either rule (:func:`_with_prefix_arm`). With Devanagari digits
    the Snowball match and rank take both digit forms (:func:`_either_digit_form`). ``base`` is the scope
    (:func:`_base_query` or :func:`_member_base_query`)."""
    config: ColumnElement[Any] = literal_column(
        "'hungarian'::regconfig"
    )  # constant SQL, identical to the index expression
    vector = func.to_tsvector(config, Chunk.text)
    forms = digit_forms(query)
    snowball: tuple[ColumnElement[bool], ColumnElement[Any]]
    if forms is None:
        tsquery = func.websearch_to_tsquery(config, query)
        snowball = (vector.op("@@")(tsquery), func.ts_rank(vector, tsquery))
    else:
        snowball = _either_digit_form(vector, config, *_digit_params(forms))
    match, rank_expr = _with_prefix_arm(snowball, vector, config, _PrefixParams.of(parse_query(query)))
    rank = rank_expr.label("rank")
    return (
        base.add_columns(rank)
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
    the content languages of the case's ready documents: exactly ``{"hu"}`` gives the Hungarian statement
    (:func:`_hungarian_statement`, no language predicate); any other set one ``OR`` branch per search profile
    present. ``None`` when no branch has anything to search (no languages, a deva-only case and a
    stopword-only query, or a query of exclusions only). A query of exclusions only (``-memo``) finds nothing
    in any branch, as on SQLite: ``websearch_to_tsquery`` would turn it into "every passage without the word"
    for Hungarian and English passages only. ``firm_id`` and ``case_id`` must be passed; ``None`` is for
    EXPLAIN tests of the index plans only.

    The hungarian and english branches match by the Snowball stemmer OR by the prefix arm (the SQLite rule,
    :func:`prefix_tsquery`, bound as ``pq``), minus the excluded words by either rule (``sx``, ``px``); see
    :func:`_with_prefix_arm`. A query with Devanagari digits runs in both digit forms in their Snowball match
    (:func:`digit_forms`, :func:`_either_digit_form`; the typed form bound as ``q``, the Latin one as
    ``q_latin``); its prefix arm has both forms anyway (:func:`parse_query`). The deva branch folds the
    digits on both sides.
    """
    return _statement(query, languages, _base_query(firm_id, case_id), limit)


def search_all_statement(
    query: str,
    languages: Iterable[str],
    *,
    firm_id: uuid.UUID,
    user_id: uuid.UUID,
    limit: int = DEFAULT_LIMIT,
) -> Any | None:
    """:func:`search_statement` over the chunks of every case ``user_id`` is a member of
    (:func:`_member_base_query`, with a ``case_id`` column); ``languages`` are the content languages of those
    cases' ready documents. ``None`` when nothing is left to search."""
    return _statement(query, languages, _member_base_query(firm_id, user_id), limit)


def _statement(query: str, languages: Iterable[str], base: Any, limit: int) -> Any | None:
    """The search statement of :func:`search_statement` over the chunks of ``base``."""
    present = set(languages)
    if present == {"hu"}:
        return _hungarian_statement(query, base, limit)
    profiles = {profile_of(language) for language in present}
    forms = digit_forms(query)
    query_param: BindParameter[str] = bindparam("q", query)
    digit_params = None if forms is None else _digit_params(forms)
    # hungarian and english parse a query alike: one parse, one set of prefix-arm parameters for both.
    parsed = parse_query(query, "hungarian")
    prefix_params = _PrefixParams.of(parsed)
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
            branches.append(
                (_language_predicate(profile), vector.op("@@")(tsquery), func.ts_rank(vector, tsquery))
            )
            continue
        if parsed.is_empty and parsed.excluded:
            continue  # exclusions only (the deva branch and SQLite find nothing for them either)
        if digit_params is not None:
            snowball = _either_digit_form(vector, config, *digit_params)
        else:
            tsquery = func.websearch_to_tsquery(config, query_param)
            snowball = (vector.op("@@")(tsquery), func.ts_rank(vector, tsquery))
        branches.append(
            (_language_predicate(profile), *_with_prefix_arm(snowball, vector, config, prefix_params))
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
        base.add_columns(rank)
        .where(or_(*(and_(predicate, match) for predicate, match, _ in branches)))
        .order_by(rank.desc(), Document.created_at, Document.id, Chunk.chunk_index)
        .limit(limit)
    )


# --------------------------------------------------------------------------- backends
def _hit(
    row: Row[Any], score: float, spans: list[tuple[int, int]], case_id: uuid.UUID | None = None
) -> SearchHit:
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
        case_id=case_id,
    )


def _ready_languages(db: Session, firm_id: uuid.UUID, case_id: uuid.UUID) -> set[str]:
    """Content languages of the case's ready documents (a few hundred documents at most per case)."""
    stmt = (
        select(Document.content_language)
        .where(Document.firm_id == firm_id, Document.case_id == case_id, Document.status == "ready")
        .distinct()
    )
    return set(db.scalars(stmt))


def _member_ready_languages(db: Session, firm_id: uuid.UUID, user_id: uuid.UUID) -> set[str]:
    """Content languages of the ready documents of every case ``user_id`` is a member of."""
    stmt = (
        select(Document.content_language)
        .where(
            Document.firm_id == firm_id,
            Document.case_id.in_(_member_cases(firm_id, user_id)),
            Document.status == "ready",
        )
        .distinct()
    )
    return set(db.scalars(stmt))


# Snowball dictionaries of the hungarian and english configurations (constant SQL, never input).
_STEMMED_PROFILES: Final[tuple[SearchProfile, ...]] = ("hungarian", "english")
_LEXEMES_SQL: Final = sql_text(
    "SELECT w, ts_lexize('hungarian_stem', w) AS hungarian, ts_lexize('english_stem', w) AS english "
    "FROM unnest(CAST(:words AS text[])) AS w"
)


def snowball_lexemes(db: Session, words: Iterable[str]) -> dict[SearchProfile, dict[str, str]]:
    """Per profile with a Snowball stemmer, the lexeme of each word (casefolded ``WORD_RE`` tokens; numbers
    are left out, they match exactly); a stopword has none. One round trip (``ts_lexize``, no table access),
    PostgreSQL only."""
    distinct = sorted({word for word in words if not word.isdigit()})
    result: dict[SearchProfile, dict[str, str]] = {profile: {} for profile in _STEMMED_PROFILES}
    if not distinct:
        return result
    for row in db.execute(_LEXEMES_SQL, {"words": distinct}):
        for profile in _STEMMED_PROFILES:
            lexemes = getattr(row, profile)
            if lexemes:
                result[profile][row.w] = lexemes[0]
    return result


_Match = tuple[Row[Any], float, list[tuple[int, int]]]  # (row, score, spans in the chunk text)


def _postgres_matches(db: Session, stmt: Any | None, queries: _ProfileQueries) -> list[_Match]:
    """The rows of a search statement with their rank and highlight spans."""
    if stmt is None:
        return []
    rows = list(db.execute(stmt))
    # The Snowball match (napjáig also finds nap and napon) is highlighted by lexeme: the words of the
    # hungarian and english hits and of the query, stemmed once by PostgreSQL itself.
    words: set[str] = set()
    for row in rows:
        profile = profile_of(row.language)
        if profile != "deva":
            words.update(token for token, _, _ in tokenize(row.text))
            words.update(
                token for alt in queries.get(profile).alternatives for term in alt for token in term.tokens
            )
    lexemes = snowball_lexemes(db, words) if words else {}
    return [
        (
            row,
            round(float(row.rank), 4),
            highlight_spans(
                queries.for_language(row.language), row.text, lexemes.get(profile_of(row.language))
            ),
        )
        for row in rows
    ]


def _python_matches(db: Session, base: Any, queries: _ProfileQueries, limit: int) -> list[_Match]:
    """The best ``limit`` chunks of ``base`` scored in Python (SQLite), in the order of the PostgreSQL
    statement (score, then document order)."""
    stmt = base.order_by(Document.created_at, Document.id, Chunk.chunk_index)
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
    return [(row, match.score, match.spans) for _, _, _, row, match in ranked]


@dataclass(frozen=True)
class SearchResult:
    hits: list[SearchHit]
    # Words of the query that were not searched because they are stopwords of a language of the case's ready
    # documents ("mint", "the", "आहे"), so the interface can say so instead of only "no results".
    ignored_words: list[str]


def _prepare(q: str | None, limit: int) -> tuple[_ProfileQueries | None, int]:
    """The query, parsed per profile on use (``None`` for one of invisible characters only), and the clamped
    limit; 422 for an empty or too long query (:func:`validate_query`)."""
    query = normalize_query(validate_query(q)).strip()
    return (_ProfileQueries(query) if query else None), max(1, min(int(limit), MAX_LIMIT))


def _ignored_words(queries: _ProfileQueries, languages: set[str]) -> list[str]:
    """The stopwords of the query in the search profiles of ``languages``, in profile order."""
    profiles = {profile_of(language) for language in languages}
    ignored: list[str] = []
    for profile in _PROFILES:
        if profile in profiles:
            ignored = _union(ignored, queries.get(profile).ignored)
    return ignored


def _nothing_to_search_in_python(queries: _ProfileQueries) -> bool:
    return queries.get("hungarian").is_empty and queries.get("deva").is_empty


def run_search(
    db: Session, firm_id: uuid.UUID, case_id: uuid.UUID, q: str | None, limit: int = DEFAULT_LIMIT
) -> SearchResult:
    """Ranked hits for ``q`` among the ready documents of ``case_id`` (scoped to ``firm_id``), and the words
    of the query that were skipped as stopwords."""
    queries, limit = _prepare(q, limit)
    if queries is None:  # nothing but invisible characters
        return SearchResult([], [])
    languages = _ready_languages(db, firm_id, case_id)
    ignored = _ignored_words(queries, languages)
    if db.get_bind().dialect.name == "postgresql":
        stmt = search_statement(queries.query, languages, firm_id=firm_id, case_id=case_id, limit=limit)
        matches = _postgres_matches(db, stmt, queries)
    elif _nothing_to_search_in_python(queries):
        return SearchResult([], ignored)
    else:
        matches = _python_matches(db, _base_query(firm_id, case_id), queries, limit)
    return SearchResult([_hit(row, score, spans) for row, score, spans in matches], ignored)


def search(
    db: Session, firm_id: uuid.UUID, case_id: uuid.UUID, q: str | None, limit: int = DEFAULT_LIMIT
) -> list[SearchHit]:
    """Ranked hits for ``q`` among the ready documents of ``case_id`` (scoped to ``firm_id``)."""
    return run_search(db, firm_id, case_id, q, limit).hits


def match_ranges(
    db: Session, passages: Sequence[tuple[str, str]], q: str | None
) -> list[list[tuple[int, int]]]:
    """For each ``(text, content language)``, the spans ``[start, end)`` of the words a search for ``q``
    matches in it, with the search's own matching: the include terms of every alternative by the language's
    profile (stem prefixes, accents kept, Devanagari folding, both digit forms) and, on PostgreSQL, also by
    Snowball lexeme, as the hits' highlights (:func:`highlight_spans`). The document viewer marks them
    (``?q=`` of a search hit). 422 for an empty or too long query; a query of invisible characters only marks
    nothing."""
    query = normalize_query(validate_query(q)).strip()
    if not query:
        return [[] for _ in passages]
    queries = _ProfileQueries(query)
    lexemes: dict[SearchProfile, dict[str, str]] = {}
    if db.get_bind().dialect.name == "postgresql":
        words: set[str] = set()
        for text, language in passages:
            profile = profile_of(language)
            if profile != "deva":
                words.update(token for token, _, _ in tokenize(text))
                words.update(
                    token
                    for alt in queries.get(profile).alternatives
                    for term in alt
                    for token in term.tokens
                )
        lexemes = snowball_lexemes(db, words) if words else {}
    return [
        highlight_spans(queries.for_language(language), text, lexemes.get(profile_of(language)))
        for text, language in passages
    ]


@dataclass(frozen=True)
class CaseRef:
    """The case of a hit of the search across cases."""

    id: uuid.UUID
    title: str
    reference_no: str | None
    status: str


@dataclass(frozen=True)
class SearchAllResult:
    hits: list[SearchHit]  # each with its case_id, best first across all cases
    cases: dict[uuid.UUID, CaseRef]  # the cases of the hits
    # As in SearchResult, for the languages of the ready documents of all the user's cases.
    ignored_words: list[str]


def run_search_all(
    db: Session, firm_id: uuid.UUID, user_id: uuid.UUID, q: str | None, limit: int = DEFAULT_LIMIT
) -> SearchAllResult:
    """Ranked hits for ``q`` among the ready documents of every case of ``firm_id`` that ``user_id`` is a
    member of (any case role, any case status; a firm administrator's other cases stay out, as their
    documents do), the best ``limit`` overall, with their cases and the skipped stopwords. Each chunk is
    matched and ranked as in its own case's search."""
    queries, limit = _prepare(q, limit)
    if queries is None:
        return SearchAllResult([], {}, [])
    languages = _member_ready_languages(db, firm_id, user_id)
    ignored = _ignored_words(queries, languages)
    if db.get_bind().dialect.name == "postgresql":
        stmt = search_all_statement(queries.query, languages, firm_id=firm_id, user_id=user_id, limit=limit)
        matches = _postgres_matches(db, stmt, queries)
    elif _nothing_to_search_in_python(queries):
        return SearchAllResult([], {}, ignored)
    else:
        matches = _python_matches(db, _member_base_query(firm_id, user_id), queries, limit)
    cases = _case_refs(db, firm_id, {row.case_id for row, _, _ in matches})
    hits = [_hit(row, score, spans, row.case_id) for row, score, spans in matches if row.case_id in cases]
    return SearchAllResult(hits, cases, ignored)


def _case_refs(db: Session, firm_id: uuid.UUID, case_ids: set[uuid.UUID]) -> dict[uuid.UUID, CaseRef]:
    """Title, reference number and status of ``case_ids`` (cases of ``firm_id`` only)."""
    if not case_ids:
        return {}
    rows = db.execute(
        select(Case.id, Case.title, Case.reference_no, Case.status).where(
            Case.firm_id == firm_id, Case.id.in_(case_ids)
        )
    )
    return {row.id: CaseRef(row.id, row.title, row.reference_no, row.status) for row in rows}


__all__ = [
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "MAX_QUERY_LENGTH",
    "SNIPPET_CHARS",
    "CaseRef",
    "DigitForms",
    "ParsedQuery",
    "QueryTerm",
    "SearchAllResult",
    "SearchHit",
    "SearchProfile",
    "SearchResult",
    "build_snippet",
    "deva_tsquery",
    "digit_forms",
    "highlight_spans",
    "match_ranges",
    "match_text",
    "parse_query",
    "profile_of",
    "run_search",
    "run_search_all",
    "search",
    "search_all_statement",
    "search_statement",
    "stem",
    "tokenize",
    "validate_query",
]
