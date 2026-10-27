"""Search: ranking, Hungarian matching, query syntax, plain-text snippets with highlight offsets, scope.

The Hindi, Marathi and English sections exercise the per-language profiles (D11) with real Indian legal text
and the ``samples/in`` documents. Tests without a marker run on SQLite and, with
``VERDICTUM_TEST_DATABASE_URL``, on PostgreSQL; where the two backends differ by design, the expectation
depends on the dialect.
"""

from __future__ import annotations

import json
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import docx
import pytest
from sqlalchemy import event
from sqlalchemy.dialects.postgresql import psycopg
from sqlalchemy.orm import Session

from tests.factories import login, make_case, make_document, make_firm, make_user
from tests.fixtures.ingestion.builders import make_world
from verdictum.errors import AppError
from verdictum.models import Case, Firm
from verdictum.services.search import (
    ParsedQuery,
    build_snippet,
    deva_tsquery,
    digit_forms,
    highlight_spans,
    parse_query,
    prefix_exclusion_tsquery,
    prefix_tsquery,
    profile_of,
    run_search,
    search,
    search_statement,
    snowball_exclusion_query,
    snowball_lexemes,
    stem,
    tokenize,
)
from verdictum.text.scripts import (
    DEVA_DIGITS,
    SEARCH_FOLD_FROM,
    SEARCH_FOLD_TO,
    fold_deva_digits,
    normalize_query,
    sql_unicode_literal,
)

SAMPLES_IN = Path(__file__).resolve().parents[2] / "samples" / "in"

PENALTY_PAGE = (
    "A kötbér összege napi 242 500 Ft.\n\n"
    "A kötbér mértékét a szerződés 8. pontja rögzíti; a kötbér felső határa 4 850 000 Ft, "
    "a kötbérigény a teljesítési határidő lejártával nyílik meg."
)
CONTRACT_PAGE = (
    "VÁLLALKOZÁSI SZERZŐDÉS\n\n"
    "Az Építő-Mester Kft. a szerződést 2026. február 10. napján írta alá. "
    "Számlaszám: EM-2026/0147, esedékes 2026. augusztus 14.\n\n"
    "A felmondás a felek közös megegyezésével lehetséges."
)


def _world_with_documents(db):
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=[CONTRACT_PAGE, PENALTY_PAGE], filename="szerzodes.pdf")
    return world


def _texts(hits):
    return [hit.snippet for hit in hits]


def _highlighted(hit) -> list[str]:
    return [hit.snippet[start:end] for start, end in hit.highlights]


# --------------------------------------------------------------------------- matching and ranking
def test_more_relevant_chunks_rank_first(db):
    world = _world_with_documents(db)
    hits = search(db, world.firm.id, world.case.id, "kötbér")
    assert len(hits) == 2
    assert hits[0].score > hits[1].score
    assert "felső határa" in hits[0].snippet  # three mentions beat one
    assert (hits[0].filename, hits[0].page_no, hits[0].label) == ("szerzodes.pdf", 2, "2. oldal")
    for hit in hits:
        assert all(text.casefold().startswith("kötbé") for text in _highlighted(hit))


def test_hungarian_inflections_match_by_stem(db):
    world = _world_with_documents(db)
    hits = search(db, world.firm.id, world.case.id, "szerződésben")
    assert hits  # "szerződést" / "szerződés" share the stem
    assert {t.casefold()[:9] for hit in hits for t in _highlighted(hit)} == {"szerződés"}
    if db.get_bind().dialect.name != "postgresql":  # PostgreSQL uses the Snowball stemmer instead
        assert search(db, world.firm.id, world.case.id, "kötbért")


def test_case_insensitive_but_accent_preserving(db):
    world = _world_with_documents(db)
    hits = search(db, world.firm.id, world.case.id, "SZERZŐDÉS")
    assert any("VÁLLALKOZÁSI SZERZŐDÉS" in hit.snippet for hit in hits)
    assert search(db, world.firm.id, world.case.id, "szerzodes") == []


def test_identifier_is_matched_as_phrase(db):
    world = _world_with_documents(db)
    hits = search(db, world.firm.id, world.case.id, "EM-2026/0147")
    assert len(hits) == 1
    assert _highlighted(hits[0]) == ["EM-2026/0147"]
    assert search(db, world.firm.id, world.case.id, "EM-2026/9999") == []


def test_query_syntax_phrase_exclusion_or_and(db):
    world = _world_with_documents(db)
    assert len(search(db, world.firm.id, world.case.id, '"napi 242 500"')) == 1
    assert len(search(db, world.firm.id, world.case.id, "„közös megegyezésével”")) == 1
    excluded = search(db, world.firm.id, world.case.id, "kötbér -napi")
    assert len(excluded) == 1
    assert "napi" not in excluded[0].snippet
    either = search(db, world.firm.id, world.case.id, "felmondás or kötbér")
    assert len(either) == 3
    both = search(db, world.firm.id, world.case.id, "kötbér felső")
    assert len(both) == 1


def test_stopword_only_query_finds_nothing(db):
    world = _world_with_documents(db)
    assert search(db, world.firm.id, world.case.id, "a az és") == []


def test_limit(db):
    world = make_world(db)
    make_document(
        db, world.case, world.owner, pages=["\n\n".join(f"{i}. kötbér bekezdés." for i in range(30))]
    )
    assert len(search(db, world.firm.id, world.case.id, "kötbér", limit=5)) == 5
    assert len(search(db, world.firm.id, world.case.id, "kötbér", limit=500)) == 30  # capped at 50


# --------------------------------------------------------------------------- snippets
def test_snippet_window_offsets_and_ellipses(db):
    world = make_world(db)
    long_text = (
        ("Előzmény szöveg a szerződés hátteréről. " * 25)
        + "Itt a kötbér\nmegállapítása. "
        + ("Utána még sok szöveg következik. " * 10)
    )
    make_document(db, world.case, world.owner, pages=[long_text.strip()])
    hit = search(db, world.firm.id, world.case.id, "kötbér")[0]
    assert hit.snippet.startswith("…") and hit.snippet.endswith("…")
    assert len(hit.snippet) <= 242
    assert "\n" not in hit.snippet
    assert _highlighted(hit) == ["kötbér"]
    assert "kötbér megállapítása" in hit.snippet


def test_snippet_contains_no_markup_and_html_is_literal(db):
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=['<b>kötbér</b> <script>alert("x")</script> &amp;'])
    hit = search(db, world.firm.id, world.case.id, "kötbér")[0]
    assert hit.snippet == '<b>kötbér</b> <script>alert("x")</script> &amp;'  # verbatim text, nothing added
    assert _highlighted(hit) == ["kötbér"]


def test_build_snippet_short_text_and_clipping():
    snippet, highlights = build_snippet("rövid kötbér szöveg", [(6, 12)])
    assert (snippet, highlights) == ("rövid kötbér szöveg", [(6, 12)])
    text = "x " * 200 + "kötbér" + " y" * 200
    start = text.index("kötbér")
    snippet, highlights = build_snippet(text, [(start, start + 6)], length=60)
    assert [snippet[s:e] for s, e in highlights] == ["kötbér"]
    assert len(snippet) <= 62


def test_parse_query_and_stem():
    parsed = parse_query('kötbér "napi összeg" -kamat or EM-2026/0147 a')
    assert [[t.tokens for t in alt] for alt in parsed.alternatives] == [
        [("kötbér",), ("napi", "összeg")],
        [("em", "2026", "0147")],
    ]
    assert [t.tokens for t in parsed.excluded] == [("kamat",)]
    assert stem("szerződésben") == "szerződés"
    assert stem("díj") == "díj"


# --------------------------------------------------------------------------- scope and validation
def test_search_is_scoped_to_case_firm_and_ready_documents(db):
    world = _world_with_documents(db)
    other_case = make_case(db, world.firm, world.owner, title="Másik ügy")
    make_document(db, other_case, world.owner, pages=["kötbér a másik ügyben"])
    foreign_case = make_case(db, world.other_firm, world.outsider)
    make_document(db, foreign_case, world.outsider, pages=["kötbér egy másik irodánál"])
    make_document(db, world.case, world.owner, pages=["kötbér feldolgozás alatt"], status="processing")
    hits = search(db, world.firm.id, world.case.id, "kötbér")
    assert all("másik" not in hit.snippet and "feldolgozás" not in hit.snippet for hit in hits)
    assert search(db, world.other_firm.id, world.case.id, "kötbér") == []  # firm filter is enforced too


@pytest.mark.parametrize("query", ["", "   ", None, "x" * 201])
def test_invalid_queries(db, query):
    world = make_world(db)
    with pytest.raises(AppError) as info:
        search(db, world.firm.id, world.case.id, query)
    assert (info.value.code, info.value.status_code) == ("validation_error", 422)
    assert "q" in info.value.details["fields"]


# --------------------------------------------------------------------------- API
def test_search_endpoint(db, client):
    world = _world_with_documents(db)
    login(client, world.viewer)
    response = client.get(f"/api/cases/{world.case.id}/search", params={"q": "kötbér", "limit": 1})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert set(item) == {
        "chunk_id",
        "document_id",
        "filename",
        "page_no",
        "label",
        "snippet",
        "highlights",
        "score",
        "language",
    }
    assert item["language"] == "hu"
    assert all(isinstance(pair, list) and len(pair) == 2 for pair in item["highlights"])
    start, end = item["highlights"][0]
    assert item["snippet"][start:end] == "kötbér"
    chunk = client.get(f"/api/chunks/{item['chunk_id']}").json()
    assert "kötbér" in chunk["text"]


@pytest.mark.parametrize(
    "params",
    [{"q": ""}, {"q": "  "}, {}, {"q": "x" * 201}, {"q": "kötbér", "limit": 0}, {"q": "kötbér", "limit": 51}],
)
def test_search_endpoint_validation(db, client, params):
    world = make_world(db)
    login(client, world.viewer)
    response = client.get(f"/api/cases/{world.case.id}/search", params=params)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")


@pytest.mark.postgres
def test_postgres_full_text_search(db):
    world = _world_with_documents(db)
    hits = search(db, world.firm.id, world.case.id, "kötbér")
    assert len(hits) >= 1
    assert "felső határa" in hits[0].snippet
    assert all(hits[i].score >= hits[i + 1].score for i in range(len(hits) - 1))
    assert hits[0].highlights
    assert search(db, world.firm.id, world.case.id, "felmondás -közös") == []
    assert len(search(db, world.firm.id, world.case.id, '"napi 242 500"')) == 1


# --------------------------------------------------------------------------- languages: helpers
def _is_postgres(db: Session) -> bool:
    return db.get_bind().dialect.name == "postgresql"


def _case_with(
    db: Session, *documents: tuple[str, list[str], str], legal_profile: str = "in"
) -> tuple[Firm, Case]:
    """A firm and case with one ready document per ``(content_language, pages, filename)``."""
    firm = make_firm(db, legal_profile=legal_profile)
    owner = make_user(db, firm)
    case = make_case(db, firm, owner)
    for language, pages, filename in documents:
        make_document(db, case, owner, pages=pages, filename=filename, content_language=language)
    return firm, case


def _snippets(db: Session, firm: Firm, case: Case, query: str) -> set[str]:
    return {hit.snippet for hit in search(db, firm.id, case.id, query)}


@contextmanager
def _statements(db: Session) -> Iterator[list[tuple[str, Any]]]:
    """Every SQL statement (and its parameters) the session sends while the block runs."""
    engine = db.get_bind()
    captured: list[tuple[str, Any]] = []

    def before(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
    ) -> None:
        captured.append((statement, parameters))

    event.listen(engine, "before_cursor_execute", before)
    try:
        yield captured
    finally:
        event.remove(engine, "before_cursor_execute", before)


def _search_sql(statements: list[tuple[str, Any]]) -> tuple[str, Any]:
    """The search statement among the captured ones (the languages query runs first, the lexemes last)."""
    return next(item for item in statements if "ORDER BY rank DESC" in item[0])


def _pg_sql(statement: Any) -> tuple[str, dict[str, Any]]:
    compiled = statement.compile(dialect=psycopg.dialect())
    return str(compiled), dict(compiled.params)


def _docx_paragraphs(name: str) -> list[str]:
    """Paragraph and table-row texts of a ``samples/in`` DOCX (NFC, as ingestion stores them)."""
    document = docx.Document(str(SAMPLES_IN / name))
    texts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        texts.extend(" | ".join(cell.text for cell in row.cells) for row in table.rows)
    return [unicodedata.normalize("NFC", text.strip()) for text in texts if text.strip()]


MR_MEMO = "धनादेश क्रमांक ००४५१२ दिनांक १४.०९.२०२६ रोजी अपुऱ्या निधीमुळे परत आला."
MR_COURT = "हे प्रकरण पुणे येथील न्यायालयात प्रलंबित आहे."
HI_REPLY = "प्रतिवादी ने क़ानूनी नोटिस की प्राप्ति स्वीकार की।"
HI_COMPLAINTS = "शिकायतकर्ता की सभी शिकायतें निराधार हैं।\n\nएक और शिकायत दर्ज की गई।"
EN_NOTICE = "The cheque No. 004512 dated 14.09.2026 for Rs. 4,50,000 was returned unpaid."

# The HU statement before the prefix arm (and before content languages): a case whose ready documents are all
# hu still runs it for a query with nothing to include (exclusions or stopwords only).
SNOWBALL_HU_SQL = (
    "SELECT chunks.id, chunks.document_id, chunks.page_no, chunks.chunk_index, chunks.text, "
    "chunks.language, documents.filename, documents.created_at, document_pages.label, "
    "ts_rank(to_tsvector('hungarian'::regconfig, chunks.text), "
    "websearch_to_tsquery('hungarian'::regconfig, %(websearch_to_tsquery_1)s::VARCHAR)) AS rank \n"
    "FROM chunks JOIN documents ON documents.id = chunks.document_id "
    "JOIN document_pages ON document_pages.id = chunks.page_id \n"
    "WHERE chunks.firm_id = %(firm_id_1)s::UUID AND chunks.case_id = %(case_id_1)s::UUID "
    "AND documents.firm_id = %(firm_id_2)s::UUID AND documents.case_id = %(case_id_2)s::UUID "
    "AND documents.status = %(status_1)s::VARCHAR "
    "AND (to_tsvector('hungarian'::regconfig, chunks.text) @@ "
    "websearch_to_tsquery('hungarian'::regconfig, %(websearch_to_tsquery_1)s::VARCHAR)) "
    "ORDER BY rank DESC, documents.created_at, documents.id, chunks.chunk_index \n"
    " LIMIT %(param_1)s::INTEGER"
)
# The HU statement since 2026-10-27: the Snowball match OR the prefix arm on the simple vector (the SQLite
# rule), ranked by the better of the two. Still no language predicate in a case whose documents are all hu.
GOLDEN_HU_SQL = (
    "SELECT chunks.id, chunks.document_id, chunks.page_no, chunks.chunk_index, chunks.text, "
    "chunks.language, documents.filename, documents.created_at, document_pages.label, "
    "greatest(ts_rank(to_tsvector('hungarian'::regconfig, chunks.text), "
    "websearch_to_tsquery('hungarian'::regconfig, %(websearch_to_tsquery_1)s::VARCHAR)), "
    "ts_rank(to_tsvector('simple'::regconfig, chunks.text), "
    "to_tsquery('simple'::regconfig, %(pq)s::VARCHAR))) AS rank \n"
    "FROM chunks JOIN documents ON documents.id = chunks.document_id "
    "JOIN document_pages ON document_pages.id = chunks.page_id \n"
    "WHERE chunks.firm_id = %(firm_id_1)s::UUID AND chunks.case_id = %(case_id_1)s::UUID "
    "AND documents.firm_id = %(firm_id_2)s::UUID AND documents.case_id = %(case_id_2)s::UUID "
    "AND documents.status = %(status_1)s::VARCHAR "
    "AND ((to_tsvector('hungarian'::regconfig, chunks.text) @@ "
    "websearch_to_tsquery('hungarian'::regconfig, %(websearch_to_tsquery_1)s::VARCHAR)) "
    "OR (to_tsvector('simple'::regconfig, chunks.text) @@ to_tsquery('simple'::regconfig, %(pq)s::VARCHAR))) "
    "ORDER BY rank DESC, documents.created_at, documents.id, chunks.chunk_index \n"
    " LIMIT %(param_1)s::INTEGER"
)


# --------------------------------------------------------------------------- languages: query building
def test_profiles_per_content_language() -> None:
    assert [profile_of(code) for code in ("hu", "en", "hi", "mr")] == ["hungarian", "english", "deva", "deva"]
    assert profile_of("xx") == "hungarian"


def test_deva_query_tokens_are_normalised_and_folded() -> None:
    # Precomposed QA (U+0958), Devanagari digits, a ZWJ inside a word and chandrabindu, as typed or pasted.
    precomposed_qa, nukta_and_chandrabindu = (
        "\u0958\u093e\u0928\u0942\u0928\u0940",
        "\u0932\u0921\u093c\u0915\u093f\u092f\u093e\u0901",
    )
    query = f"{precomposed_qa} ००४५१२ न्याया\u200dलयात {nukta_and_chandrabindu}"
    parsed = parse_query(query, "deva")
    assert [t.tokens for t in parsed.alternatives[0]] == [
        ("कानूनी",),
        ("004512",),
        ("न्यायालयात",),
        ("लडकियां",),
    ]
    # The folded plural ending "ियां" (from "ियाँ") is stemmed, so the query also finds the singular लड़की.
    assert [t.prefixes for t in parsed.alternatives[0]] == [("कानून",), (None,), ("न्यायालय",), ("लडक",)]
    assert parse_query("आहे है और", "deva").is_empty  # Marathi and Hindi stopwords
    assert [t.tokens for t in parse_query('"आहे"', "deva").alternatives[0]] == [("आहे",)]  # quoted: kept


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("न्यायालयात धारा १३८ नहीं।", "( 'न्यायालय':* & 'धारा':* & '138' & 'नहीं':* )"),
        (
            '"धनादेश क्रमांक" or 14.09.2026 -मेमो',
            "( ( 'धनादेश':* <-> 'क्रमांक':* ) | '14.09.2026' ) & !( 'मेमो':* )",
        ),
        ("धनादेश or नोटीस -मेमो", "( 'धनादेश':* | 'नोटीस':* ) & !( 'मेमो':* )"),  # exclusion is global
        ("रु.4,50,000/-", "( 'रु.4,50,000' )"),  # an identifier is one operand, parsed like the stored text
        ("शिकायतों", "( 'शिकायत':* )"),  # Hindi plural -> stem prefix
        ("it's", "( 'it''s' )"),
        ("x\\y", "( 'x\\\\y' )"),
        ("धनादेश आहे", "( 'धनादेश':* )"),
        ("आहे", None),
        ("-मेमो", None),
    ],
)
def test_deva_tsquery_text(query: str, expected: str | None) -> None:
    assert deva_tsquery(parse_query(query, "deva")) == expected


def test_deva_tsquery_needs_a_deva_parse() -> None:
    with pytest.raises(ValueError, match="deva"):
        deva_tsquery(parse_query("kötbér"))


def test_deva_tokenize_keeps_offsets_into_the_original_text() -> None:
    text = "ने क़ानूनी नोटिस क्र. ००४५१२।"
    assert [(token, text[start:end]) for token, start, end in tokenize(text, "deva")] == [
        ("ने", "ने"),
        ("कानूनी", "क़ानूनी"),
        ("नोटिस", "नोटिस"),
        ("क्र", "क्र"),
        ("004512", "००४५१२"),
    ]
    assert tokenize("A kötbér összege", "hungarian") == tokenize("A kötbér összege")


def test_nfd_query_parses_like_the_nfc_query() -> None:
    nfc = "szerződés kötbér"
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfd != nfc
    assert parse_query(nfd) == parse_query(nfc)
    assert parse_query("szerző\u200bdés") == parse_query("szerződés")  # zero-width space removed


# --------------------------------------------------------------------------- languages: the statement
def test_hu_only_case_compiles_to_the_hungarian_statement() -> None:
    firm_id, case_id = uuid.uuid4(), uuid.uuid4()
    sql, params = _pg_sql(search_statement("kötbér", {"hu"}, firm_id=firm_id, case_id=case_id, limit=20))
    assert sql == GOLDEN_HU_SQL
    assert params["websearch_to_tsquery_1"] == "kötbér"
    assert params["pq"] == "( 'kötbé':* )"  # the stem prefix also finds kötbért and kötbérigény


def test_mixed_statement_uses_literal_configs_folds_and_language_predicates() -> None:
    firm_id, case_id = uuid.uuid4(), uuid.uuid4()
    statement = search_statement(
        "धनादेश or cheque -memo", {"en", "mr", "hi", "hu"}, firm_id=firm_id, case_id=case_id, limit=20
    )
    sql, params = _pg_sql(statement)
    fold_from, fold_to = sql_unicode_literal(SEARCH_FOLD_FROM), sql_unicode_literal(SEARCH_FOLD_TO)
    fold = f"translate(chunks.text, {fold_from}, {fold_to})"
    where = sql.split("WHERE", 1)[1]
    hu_arm = "chunks.language = 'hu' AND ((to_tsvector('hungarian'::regconfig, chunks.text) @@ "
    en_arm = "chunks.language = 'en' AND ((to_tsvector('english'::regconfig, chunks.text) @@ "
    deva_arm = f"chunks.language IN ('hi', 'mr') AND (to_tsvector('simple'::regconfig, {fold}) @@ "
    assert where.index(hu_arm) < where.index(en_arm) < where.index(deva_arm)  # language predicate first
    assert "to_tsquery('simple'::regconfig, %(dq)s::VARCHAR)" in sql
    assert "CASE WHEN (chunks.language = 'hu') THEN" in sql and "WHEN (chunks.language = 'en') THEN" in sql
    # Only the query strings, the scope and the limit are bound: no regconfig, fold table or language code.
    assert set(params) == {
        "q",
        "dq",
        "pq",
        "px",
        "sx",
        "firm_id_1",
        "case_id_1",
        "firm_id_2",
        "case_id_2",
        "status_1",
        "param_1",
    }
    assert params["q"] == "धनादेश or cheque -memo"
    assert params["dq"] == "( 'धनादेश':* | 'cheque':* ) & !( 'memo':* )"
    # The prefix arm of the hu and en branches (one value for both) and the exclusions by either rule.
    assert params["pq"] == "( 'धनादे':* | 'chequ':* )"
    assert (params["px"], params["sx"]) == ("( 'memo':* )", '"memo"')
    assert (
        sql.count("to_tsvector('simple'::regconfig, chunks.text) @@ to_tsquery('simple'::regconfig, %(pq)s")
        == 2
    )
    assert where.count("AND NOT (") == 2  # an excluded word excludes a hu or en passage by either rule


def test_statement_has_one_branch_per_profile_present() -> None:
    firm_id, case_id = uuid.uuid4(), uuid.uuid4()
    en_sql, _ = _pg_sql(search_statement("notice", {"en"}, firm_id=firm_id, case_id=case_id))
    assert "chunks.language = 'en' AND" in en_sql and "CASE" not in en_sql and "'hungarian'" not in en_sql
    hi_sql, hi_params = _pg_sql(search_statement("धनादेश", {"hi"}, firm_id=firm_id, case_id=case_id))
    assert "chunks.language IN ('hi', 'mr')" in hi_sql and "websearch_to_tsquery" not in hi_sql
    assert set(hi_params) == {"dq", "firm_id_1", "case_id_1", "firm_id_2", "case_id_2", "status_1", "param_1"}
    hu_en_sql, _ = _pg_sql(search_statement("kötbér", {"hu", "en"}, firm_id=firm_id, case_id=case_id))
    assert "chunks.language = 'hu' AND" in hu_en_sql and "translate(" not in hu_en_sql  # no deva branch
    # Stopwords only: nothing to search in a deva-only case, but the English branch of a mixed case runs.
    assert search_statement("आहे", {"mr"}, firm_id=firm_id, case_id=case_id) is None
    assert search_statement("आहे", {"mr", "en"}, firm_id=firm_id, case_id=case_id) is not None
    assert search_statement("kötbér", set(), firm_id=firm_id, case_id=case_id) is None  # no ready documents


def test_statement_without_scope_is_for_index_plans_only() -> None:
    sql, params = _pg_sql(search_statement("notice", {"en"}, firm_id=None, case_id=None))
    assert "firm_id" not in sql and "case_id" not in sql
    assert set(params) == {"q", "pq", "status_1", "param_1"}


# --------------------------------------------------------------------------- languages: matching
def test_marathi_inflection_matches(db: Session) -> None:
    firm, case = _case_with(db, ("mr", [MR_COURT], "court_mr.docx"))
    assert _snippets(db, firm, case, "न्यायालय") == {MR_COURT}  # न्यायालय -> न्यायालयात
    assert _snippets(db, firm, case, "न्यायालयाने") == {MR_COURT}  # stem न्यायालय
    assert _snippets(db, firm, case, "प्रकरणाची") == {MR_COURT}  # प्रकरणाची -> प्रकरण
    assert _snippets(db, firm, case, "न्यायाधीश") == set()


def test_hindi_plural_matches(db: Session) -> None:
    firm, case = _case_with(db, ("hi", [HI_COMPLAINTS], "reply_hi.docx"))
    both = {"शिकायतकर्ता की सभी शिकायतें निराधार हैं।", "एक और शिकायत दर्ज की गई।"}
    assert _snippets(db, firm, case, "शिकायतों") == both  # plural query: stem शिकायत
    assert _snippets(db, firm, case, "शिकायत") == both


@pytest.mark.parametrize("query", ["004512", "००४५१२", "०04५१2"])
def test_devanagari_and_ascii_digits_match(db: Session, query: str) -> None:
    """Digits are script-neutral (2026-10-26): Devanagari digits in a query also find the Latin digits of an
    English passage (before, only Hindi and Marathi passages)."""
    firm, case = _case_with(db, ("mr", [MR_MEMO], "memo_mr.pdf"), ("en", [EN_NOTICE], "notice_en.pdf"))
    hits = search(db, firm.id, case.id, query)
    assert {hit.language for hit in hits} == {"mr", "en"}
    highlighted = {hit.language: [hit.snippet[start:end] for start, end in hit.highlights] for hit in hits}
    assert highlighted == {"mr": ["००४५१२"], "en": ["004512"]}


@pytest.mark.parametrize(
    "query",
    [
        "कानूनी",  # no nukta
        "\u0915\u093c\u093e\u0928\u0942\u0928\u0940",  # KA + nukta
        "\u0958\u093e\u0928\u0942\u0928\u0940",  # precomposed QA (U+0958)
    ],
)
def test_nukta_variants_match_and_highlight_the_original(db: Session, query: str) -> None:
    firm, case = _case_with(db, ("hi", [unicodedata.normalize("NFC", HI_REPLY)], "reply_hi.docx"))
    (hit,) = search(db, firm.id, case.id, query)
    highlighted = [hit.snippet[start:end] for start, end in hit.highlights]
    assert highlighted == ["\u0915\u093c\u093e\u0928\u0942\u0928\u0940"]  # KA + nukta, as stored


@pytest.mark.parametrize(
    "query",
    [
        "अपुर्या",  # RA + virama + YA
        "\u0905\u092a\u0941\u0931\u094d\u092f\u093e",  # RRA (eyelash ra, U+0931)
        "अपुर्\u200dया",  # the ZWJ eyelash spelling, pasted
    ],
)
def test_eyelash_ra_spellings_match_each_other(db: Session, query: str) -> None:
    firm, case = _case_with(db, ("mr", [MR_MEMO], "memo_mr.pdf"))
    (hit,) = search(db, firm.id, case.id, query)
    highlighted = [hit.snippet[start:end] for start, end in hit.highlights]
    assert highlighted == ["\u0905\u092a\u0941\u0931\u094d\u092f\u093e"]  # RRA, as stored


@pytest.mark.parametrize("joiner", ["\u200d", "\u200c"])
def test_zero_width_joiner_inside_a_query_word_still_matches(db: Session, joiner: str) -> None:
    firm, case = _case_with(db, ("mr", [MR_MEMO], "memo_mr.pdf"))
    assert _snippets(db, firm, case, f"धना{joiner}देश") == {MR_MEMO}


def test_chandrabindu_and_anusvara_spellings_match(db: Session) -> None:
    text = unicodedata.normalize("NFC", "सभी लड़कियाँ गवाह के रूप में उपस्थित थीं।")
    firm, case = _case_with(db, ("hi", [text], "witnesses_hi.docx"))
    assert _snippets(db, firm, case, "लडकियां") == {text}
    assert _snippets(db, firm, case, "लड़कियाँ") == {text}


def test_devanagari_stopwords_are_skipped(db: Session) -> None:
    firm, case = _case_with(db, ("mr", ["\n\n".join((MR_MEMO, MR_COURT))], "mr.pdf"))
    assert search(db, firm.id, case.id, "आहे") == []
    assert _snippets(db, firm, case, "आहे न्यायालय") == {MR_COURT}


def test_devanagari_phrase_and_exclusion(db: Session) -> None:
    other = "धनादेश मिळाला; क्रमांक नंतर कळवला जाईल."
    firm, case = _case_with(db, ("mr", ["\n\n".join((MR_MEMO, other))], "mr.pdf"))
    assert _snippets(db, firm, case, "धनादेश क्रमांक") == {MR_MEMO, other}
    assert _snippets(db, firm, case, '"धनादेश क्रमांक"') == {MR_MEMO}
    assert _snippets(db, firm, case, "धनादेश -अपुऱ्या") == {other}
    assert _snippets(db, firm, case, "14.09.2026") == {MR_MEMO}  # an identifier written in Devanagari digits


# "a or b -c": chunks (a + c), (b + c), (a), (b) per branch.
OR_EXCLUSION_CASES = {
    "hu": (
        "felmondás or kötbér -kamat",
        [
            "A felmondás és a kamat kérdése.",
            "A kötbér és a kamat kérdése.",
            "A felmondás kérdése.",
            "A kötbér.",
        ],
    ),
    "en": (
        "dishonour or notice -memo",
        [
            "The dishonour memo arrived.",
            "The notice memo arrived.",
            "The dishonour was recorded.",
            "A notice.",
        ],
    ),
    "mr": (
        "धनादेश or नोटीस -मेमो",
        ["धनादेश आणि मेमो आला.", "नोटीस आणि मेमो आली.", "धनादेश परत आला.", "नोटीस मिळाली."],
    ),
}


@pytest.mark.parametrize("language", sorted(OR_EXCLUSION_CASES))
def test_or_with_exclusion_semantics_per_branch(db: Session, language: str) -> None:
    query, chunks = OR_EXCLUSION_CASES[language]
    _a_c, _b_c, a_only, b_only = chunks
    profile = "hu" if language == "hu" else "in"
    firm, case = _case_with(db, (language, ["\n\n".join(chunks)], "doc.pdf"), legal_profile=profile)
    found = _snippets(db, firm, case, query)
    # (a | b) & !c in every branch and on both backends. Until 2026-10-27 the hungarian and english branches
    # on PostgreSQL kept websearch_to_tsquery's precedence, a | (b & !c); the exclusion now also has to remove
    # what the prefix arm finds, so it applies to the whole query there too.
    assert found == {a_only, b_only}


def test_mixed_language_case_returns_hits_from_every_language(db: Session) -> None:
    firm, case = _case_with(
        db,
        ("hu", ["A 004512 számú csekket a bank fedezethiány miatt visszaküldte."], "csekk_hu.pdf"),
        ("en", [EN_NOTICE], "notice_en.pdf"),
        ("hi", ["चेक संख्या ००४५१२ केवल सुरक्षा के रूप में दिया गया था।"], "reply_hi.docx"),
        ("mr", [MR_MEMO], "memo_mr.pdf"),
        legal_profile="hu",
    )
    hits = search(db, firm.id, case.id, "004512")
    assert sorted(hit.language for hit in hits) == ["en", "hi", "hu", "mr"]
    for hit in hits:
        assert [hit.snippet[start:end] for start, end in hit.highlights] in (["004512"], ["००४५१२"])
    # Each branch keeps its own matching: Hungarian stems on hu chunks, English on en, folding on hi/mr.
    assert {hit.language for hit in search(db, firm.id, case.id, "csekket or cheque or चेक")} == {
        "hu",
        "en",
        "hi",
    }


def test_a_query_of_exclusions_only_finds_nothing_in_a_case_with_other_languages(db: Session) -> None:
    """``-memo`` finds nothing in every branch and on both backends (``websearch_to_tsquery`` alone would
    return every English passage without the word, and nothing for Hindi or Marathi). A case whose ready
    documents are all Hungarian keeps today's statement."""
    firm_id, case_id = uuid.uuid4(), uuid.uuid4()
    for query, languages in (("-मेमो", {"mr", "en"}), ("-memo", {"en"}), ('-"memo arrived"', {"hu", "en"})):
        assert search_statement(query, languages, firm_id=firm_id, case_id=case_id) is None
    mixed_sql, _ = _pg_sql(search_statement("cheque -memo", {"mr", "en"}, firm_id=firm_id, case_id=case_id))
    assert "chunks.language = 'en' AND" in mixed_sql  # with a word to find, the English branch runs
    hu_sql, _ = _pg_sql(search_statement("-kamat", {"hu"}, firm_id=firm_id, case_id=case_id))
    assert hu_sql == SNOWBALL_HU_SQL  # nothing to include: no prefix arm
    firm, case = _case_with(
        db,
        ("en", ["The notice arrived.\n\nThe memo arrived."], "notice_en.pdf"),
        ("mr", ["नोटीस मिळाली.\n\nमेमो आला."], "memo_mr.pdf"),
    )
    assert search(db, firm.id, case.id, "-memo") == []
    assert search(db, firm.id, case.id, "-मेमो") == []


def test_nfd_hungarian_query_returns_the_same_hits(db: Session) -> None:
    world = _world_with_documents(db)
    nfc = search(db, world.firm.id, world.case.id, "szerződés")
    nfd = search(db, world.firm.id, world.case.id, unicodedata.normalize("NFD", "szerződés"))
    assert nfc and [hit.chunk_id for hit in nfd] == [hit.chunk_id for hit in nfc]
    assert [hit.highlights for hit in nfd] == [hit.highlights for hit in nfc]


def test_query_of_invisible_characters_finds_nothing(db: Session) -> None:
    world = _world_with_documents(db)
    assert search(db, world.firm.id, world.case.id, "\u200b\u200d") == []


def test_indian_sample_documents_are_searchable(db: Session) -> None:
    """The Hindi, Marathi and English DOCX files of ``samples/in`` (python-docx text, chunk per paragraph)."""
    firm, case = _case_with(
        db,
        ("hi", ["\n\n".join(_docx_paragraphs("02_delivery_receipt_hi.docx"))], "02_delivery_receipt_hi.docx"),
        ("mr", ["\n\n".join(_docx_paragraphs("04_reply_notice_mr.docx"))], "04_reply_notice_mr.docx"),
        (
            "en",
            ["\n\n".join(_docx_paragraphs("05_statement_of_account_en.docx"))],
            "05_statement_of_account_en.docx",
        ),
    )

    def files(query: str) -> set[str]:
        return {hit.filename for hit in search(db, firm.id, case.id, query, limit=50)}

    assert "04_reply_notice_mr.docx" in files("004512")  # written ००४५१२ in the Marathi reply
    assert files("4,50,000") >= {
        "02_delivery_receipt_hi.docx",
        "04_reply_notice_mr.docx",
    }  # ₹4,50,000, ४,५०,०००
    assert files("पावती") >= {"02_delivery_receipt_hi.docx", "04_reply_notice_mr.docx"}
    assert files("धनादेशाचा") == {"04_reply_notice_mr.docx"}  # an inflected query, stem धनादेश
    assert files("रेजिडेंसी") == {"02_delivery_receipt_hi.docx"}  # stored with a nukta (रेज़िडेंसी)
    assert files('"केवळ सुरक्षा"') == {"04_reply_notice_mr.docx"}
    (reply,) = [hit for hit in search(db, firm.id, case.id, "सुरक्षा म्हणून") if hit.language == "mr"]
    assert [reply.snippet[start:end] for start, end in reply.highlights] == ["सुरक्षा"]  # म्हणून: a stopword
    (reply,) = search(db, firm.id, case.id, '"सुरक्षा म्हणून"')  # quoted: the stopword is part of the phrase
    assert [reply.snippet[start:end] for start, end in reply.highlights] == ["सुरक्षा म्हणून"]


# --------------------------------------------------------------------------- languages: digits (2026-10-26)
# Recorded before Devanagari digits were read as Latin digits in Hungarian and English passages
# (USER_DECISIONS, answers after the phase 2 review, Q1): for every query without a Devanagari digit the
# PostgreSQL statement (SQL text and parameters) and the SQLite results must stay byte-identical. Regenerate
# only for an intended change of search.
GOLDEN_SEARCH = Path(__file__).resolve().parent / "golden" / "search_without_devanagari_digits.json"
GOLDEN_FIRM_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
GOLDEN_CASE_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")
GOLDEN_LANGUAGE_SETS: tuple[tuple[str, ...], ...] = (
    ("hu",),
    ("en",),
    ("hi",),
    ("mr",),
    ("en", "hu"),
    ("en", "mr"),
    ("hi", "mr"),
    ("en", "hi", "hu", "mr"),
)
EN_DEVANAGARI_DIGITS = "The Marathi memo writes the cheque number as ००४५१२ and the date as १४.०९.२०२६."
GOLDEN_DOCUMENTS: tuple[tuple[str, list[str], str], ...] = (
    ("hu", [CONTRACT_PAGE, PENALTY_PAGE], "szerzodes.pdf"),
    (
        "hu",
        ["A 004512 számú csekket a bank fedezethiány miatt 2026. augusztus 14-én visszaküldte."],
        "csekk.pdf",
    ),
    (
        "en",
        ["\n\n".join((EN_NOTICE, "The dishonour memo arrived.", "A notice.", EN_DEVANAGARI_DIGITS))],
        "notice_en.pdf",
    ),
    (
        "hi",
        ["\n\n".join((HI_REPLY, HI_COMPLAINTS, "चेक संख्या ००४५१२ केवल सुरक्षा के रूप में दिया गया था।"))],
        "reply_hi.docx",
    ),
    ("mr", ["\n\n".join((MR_MEMO, MR_COURT, "धनादेश मिळाला; क्रमांक नंतर कळवला जाईल."))], "memo_mr.pdf"),
)
# Queries without a Devanagari digit: words of every language, Latin digits, identifiers, the query syntax,
# stopwords, nukta spellings and digits of other scripts (Bengali, Arabic-Indic, full-width), which are not
# folded.
GOLDEN_QUERIES: tuple[str, ...] = (
    "kötbér",
    "szerződésben",
    "SZERZŐDÉS",
    "EM-2026/0147",
    '"napi 242 500"',
    "kötbér -napi",
    "felmondás or kötbér",
    "-kamat",
    "a az és",
    "004512",
    "14.09.2026",
    "4,50,000",
    "Rs. 4,50,000",
    "cheque 004512",
    "cheques -memo",
    "dishonour or notice -memo",
    "धनादेश",
    "न्यायालयाने",
    "शिकायतों",
    "धनादेश क्रमांक",
    '"धनादेश क्रमांक"',
    "धनादेश -अपुऱ्या",
    "धनादेश 004512",
    "आहे",
    "-मेमो",
    "क़ानूनी",
    "रु.4,50,000/-",
    "चेक or cheque or csekket",
    "০০৪৫১২",
    "٠٠٤٥١٢",
    "００４５１２",
)


def _jsonable(value: Any) -> Any:
    return str(value) if isinstance(value, uuid.UUID) else value


def golden_statements() -> dict[str, Any]:
    """``{"sql": [distinct SQL texts], "statements": {"<languages>|<query>": [sql index, params] or None}}``
    for every golden language set and query (PostgreSQL dialect, fixed firm and case ids)."""
    texts: list[str] = []
    statements: dict[str, Any] = {}
    for languages in GOLDEN_LANGUAGE_SETS:
        for query in GOLDEN_QUERIES:
            statement = search_statement(
                normalize_query(query), set(languages), firm_id=GOLDEN_FIRM_ID, case_id=GOLDEN_CASE_ID
            )
            key = f"{'+'.join(languages)}|{query}"
            if statement is None:
                statements[key] = None
                continue
            sql, params = _pg_sql(statement)
            if sql not in texts:
                texts.append(sql)
            statements[key] = [texts.index(sql), {name: _jsonable(params[name]) for name in sorted(params)}]
    return {"sql": texts, "statements": statements}


def _golden_case(db: Session) -> tuple[Firm, Case]:
    """A case with the Hungarian, English, Hindi and Marathi :data:`GOLDEN_DOCUMENTS`, created a minute apart
    (ties keep their order)."""
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm)
    case = make_case(db, firm, owner)
    for minute, (language, pages, filename) in enumerate(GOLDEN_DOCUMENTS):
        make_document(
            db,
            case,
            owner,
            pages=pages,
            filename=filename,
            content_language=language,
            created_at=datetime(2026, 10, 1, 9, minute, tzinfo=UTC),
        )
    return firm, case


def golden_results(db: Session) -> dict[str, list[list[Any]]]:
    """``{query: [[filename, page_no, label, language, snippet, highlights, score], ...]}`` on the golden
    case."""
    firm, case = _golden_case(db)
    return {
        query: [
            [
                hit.filename,
                hit.page_no,
                hit.label,
                hit.language,
                hit.snippet,
                [list(span) for span in hit.highlights],
                hit.score,
            ]
            for hit in search(db, firm.id, case.id, query, limit=50)
        ]
        for query in GOLDEN_QUERIES
    }


def test_the_golden_queries_have_no_devanagari_digit() -> None:
    assert not [query for query in GOLDEN_QUERIES if set(query) & set(DEVA_DIGITS)]
    assert all(fold_deva_digits(query) == query for query in GOLDEN_QUERIES)
    assert all(digit_forms(query) is None for query in GOLDEN_QUERIES)


def test_queries_without_devanagari_digits_compile_to_the_recorded_statements() -> None:
    """Byte-identical PostgreSQL statements (SQL text and bound values) for every golden language set and
    query, the Hungarian-only statement included."""
    expected = json.loads(GOLDEN_SEARCH.read_text(encoding="utf-8"))["statements"]
    actual = golden_statements()
    assert actual["sql"] == expected["sql"]
    assert actual["statements"] == expected["statements"]
    sql_index, params = expected["statements"]["hu|kötbér"]
    assert expected["sql"][sql_index] == GOLDEN_HU_SQL
    assert params["websearch_to_tsquery_1"] == "kötbér"
    sql_index, _ = expected["statements"]["hu|-kamat"]
    assert expected["sql"][sql_index] == SNOWBALL_HU_SQL


def test_queries_without_devanagari_digits_return_the_recorded_results(db: Session) -> None:
    if _is_postgres(db):
        pytest.skip("the recorded results are SQLite's; on PostgreSQL the recorded statements pin them")
    expected = json.loads(GOLDEN_SEARCH.read_text(encoding="utf-8"))["sqlite_results"]
    assert golden_results(db) == expected


# A Devanagari-digit query and the same query typed with Latin digits.
DEVA_DIGIT_QUERIES: tuple[tuple[str, str], ...] = (
    ("००४५१२", "004512"),
    ("०04५१2", "004512"),
    ("१४.०९.२०२६", "14.09.2026"),
    ("४,५०,०००", "4,50,000"),
    ('"No. ००४५१२"', '"No. 004512"'),
    ("धनादेश ००४५१२", "धनादेश 004512"),
    ("cheques ००४५१२", "cheques 004512"),
    ("csekket or चेक -१४.०९.२०२६", "csekket or चेक -14.09.2026"),
    ("रु.४,५०,०००/-", "रु.4,50,000/-"),
    ("-००४५१२", "-004512"),
    ('cheque -"No. ००४५१२', 'cheque -"No. 004512'),
)
HU_DEVANAGARI_DIGITS = "A marathi nyelvű levél a csekket ००४५१२ számon említi."


def _either_form_sql(statement_sql: str, config: str, plain: str) -> str:
    """``statement_sql`` with the match and the rank of the ``config`` branch (its query bound as ``plain``)
    in their two-digit-form versions: ``@@ (typed || latin)`` and ``greatest(ts_rank, ts_rank)``."""
    vector = f"to_tsvector('{config}'::regconfig, chunks.text)"
    plain_query = f"websearch_to_tsquery('{config}'::regconfig, %({plain})s::VARCHAR)"
    typed = f"websearch_to_tsquery('{config}'::regconfig, %(q)s::VARCHAR)"
    latin = f"websearch_to_tsquery('{config}'::regconfig, %(q_latin)s::VARCHAR)"
    return statement_sql.replace(
        f"ts_rank({vector}, {plain_query})",
        f"greatest(ts_rank({vector}, {typed}), ts_rank({vector}, {latin}))",
    ).replace(f"{vector} @@ {plain_query}", f"{vector} @@ ({typed} || {latin})")


@pytest.mark.parametrize("languages", GOLDEN_LANGUAGE_SETS, ids="+".join)
def test_a_devanagari_digit_query_runs_in_both_digit_forms(languages: tuple[str, ...]) -> None:
    """Query-side only: the statement of the Latin-digit query, with just the Hungarian and English match and
    rank replaced by ``vector @@ (websearch_to_tsquery(q) || websearch_to_tsquery(q_latin))`` and the better
    of the two ranks. The vector expressions stay those of the indexes; the deva branch is unchanged."""
    for query, latin in DEVA_DIGIT_QUERIES:
        assert fold_deva_digits(query) == latin
        forms = digit_forms(query)
        assert forms is not None and fold_deva_digits(forms.typed) == fold_deva_digits(forms.latin)
        deva_statement, latin_statement = (
            search_statement(text, set(languages), firm_id=GOLDEN_FIRM_ID, case_id=GOLDEN_CASE_ID)
            for text in (query, latin)
        )
        if latin_statement is None:
            assert deva_statement is None, query
            continue
        assert deva_statement is not None, query
        (sql, params), (latin_sql, latin_params) = _pg_sql(deva_statement), _pg_sql(latin_statement)
        if languages == ("hu",):
            expected_sql = _either_form_sql(latin_sql, "hungarian", "websearch_to_tsquery_1")
        else:
            expected_sql = _either_form_sql(_either_form_sql(latin_sql, "hungarian", "q"), "english", "q")
        assert sql == expected_sql, query
        assert (expected_sql != latin_sql) == bool({"hu", "en"} & set(languages)), query
        prefix = ("pq", "px", "sx")
        expected_params = {
            k: v for k, v in latin_params.items() if k not in ("q", "websearch_to_tsquery_1", *prefix)
        }
        if expected_sql != latin_sql:
            expected_params |= {"q": forms.typed, "q_latin": forms.latin}
        assert {k: v for k, v in params.items() if k not in prefix} == expected_params, query
        # The prefix arm of a hu or en branch matches both digit forms through the parse (parse_query keeps
        # both); a deva-only case has none.
        parsed = parse_query(query)
        has_prefix_arm = bool({"hu", "en"} & set(languages)) and not parsed.is_empty
        assert params.get("pq") == (prefix_tsquery(parsed) if has_prefix_arm else None), query
        if has_prefix_arm:
            assert params.get("px") == prefix_exclusion_tsquery(parsed), query
            assert params.get("sx") == snowball_exclusion_query(parsed), query


def test_digit_forms_keep_the_query_and_exclude_both_forms() -> None:
    assert all(digit_forms(query) is None for query in GOLDEN_QUERIES)  # bound as typed
    assert digit_forms("cheque ००४५१२") == ("cheque ००४५१२", "cheque 004512")
    assert digit_forms("cheque -००४५१२") == ("cheque -००४५१२ -004512", "cheque -004512 -००४५१२")
    assert digit_forms('a -"No. ००४५१२" b -१४.०९.२०२६ or c') == (
        'a -"No. ००४५१२" -"No. 004512" b -१४.०९.२०२६ -14.09.2026 or c',
        'a -"No. 004512" -"No. ००४५१२" b -14.09.2026 -१४.०९.२०२६ or c',
    )
    # An unclosed excluded phrase is closed before its twin; exclusions without a Devanagari digit stay.
    assert digit_forms('१२ -"No. ००४५१२') == (
        '१२ -"No. ००४५१२" -"No. 004512"',
        '12 -"No. 004512" -"No. ००४५१२"',
    )
    assert digit_forms("१२ -memo -") == ("१२ -memo -", "12 -memo -")


def test_hungarian_and_english_parsing_keeps_both_digit_forms() -> None:
    def tokens(parsed: ParsedQuery) -> list[list[tuple[str, ...]]]:
        return [[term.tokens for term in alternative] for alternative in parsed.alternatives]

    for profile in ("hungarian", "english"):
        parsed = parse_query("धनादेश ००४५१२ -१४.०९.२०२६", profile)
        # The word keeps the hu/en tokenisation (no nukta folding, no stem); the digits come in both forms.
        assert tokens(parsed) == [[("धनादेश",), ("००४५१२",)], [("धनादेश",), ("004512",)]]
        assert [term.tokens for term in parsed.excluded] == [("१४", "०९", "२०२६"), ("14", "09", "2026")]
        assert tokens(parse_query("kötbér or ००४५१२", profile)) == [
            [("kötbér",)],
            [("००४५१२",)],
            [("004512",)],
        ]
        assert tokens(parse_query("004512", profile)) == [[("004512",)]]  # a Latin-digit query: unchanged
        # Bengali, Arabic-Indic and full-width digits are not Devanagari digits: left as typed.
        for other in ("০০৪৫১২", "٠٠٤٥١٢"):
            assert tokens(parse_query(other, profile)) == [[(other,)]]
    assert parse_query("००४५१२", "deva") == parse_query("004512", "deva")  # folded on both sides, as before


def test_devanagari_digits_find_the_number_in_every_language(db: Session) -> None:
    firm, case = _golden_case(db)
    hu_cheque = GOLDEN_DOCUMENTS[1][1][0]

    def snippets(query: str) -> set[str]:
        return {hit.snippet for hit in search(db, firm.id, case.id, query, limit=50)}

    hits = search(db, firm.id, case.id, "००४५१२", limit=50)
    highlighted = {hit.snippet: [hit.snippet[start:end] for start, end in hit.highlights] for hit in hits}
    assert {hit.language for hit in hits} == {"hu", "en", "hi", "mr"}
    assert highlighted[hu_cheque] == highlighted[EN_NOTICE] == ["004512"]  # Latin digits
    assert highlighted[EN_DEVANAGARI_DIGITS] == [
        "००४५१२"
    ]  # Devanagari digits in an English passage, as before
    assert highlighted[MR_MEMO] == ["००४५१२"]
    # The Latin-digit passages get exactly the hits of the Latin-digit query (passages, ranks, highlights);
    # the Latin-digit query itself is unchanged and does not find the Devanagari digits of an English passage.
    latin_hits = search(db, firm.id, case.id, "004512", limit=50)
    assert [hit for hit in hits if hit.snippet != EN_DEVANAGARI_DIGITS] == latin_hits
    assert EN_DEVANAGARI_DIGITS not in {hit.snippet for hit in latin_hits}
    assert snippets("१४.०९.२०२६") == snippets("14.09.2026") | {EN_DEVANAGARI_DIGITS}
    assert {EN_NOTICE, MR_MEMO} <= snippets("14.09.2026")
    # Mixed queries keep each language's word matching: the Marathi word only in Marathi passages, the
    # English stem only in English ones, the Hungarian inflection only in Hungarian ones.
    assert snippets("धनादेश ००४५१२") == {MR_MEMO}
    assert snippets("cheques ००४५१२") == {EN_NOTICE, EN_DEVANAGARI_DIGITS}
    assert snippets("csekket ००४५१२") == {hu_cheque}
    # An excluded number is excluded in both forms; the Latin-digit exclusion is unchanged.
    english = {EN_NOTICE, EN_DEVANAGARI_DIGITS}
    assert english <= snippets("cheque")
    assert not english & snippets("cheque -००४५१२")
    assert not english & snippets('cheque -"as ००४५१२" -"No. ००४५१२"')
    assert EN_NOTICE not in snippets("cheque -004512") and EN_DEVANAGARI_DIGITS in snippets("cheque -004512")


def test_a_hungarian_case_finds_both_digit_forms_with_a_devanagari_digit_query(db: Session) -> None:
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=[GOLDEN_DOCUMENTS[1][1][0]], filename="csekk.pdf")
    make_document(db, world.case, world.owner, pages=[HU_DEVANAGARI_DIGITS], filename="level.pdf")

    def highlighted(query: str) -> dict[str, list[str]]:
        hits = search(db, world.firm.id, world.case.id, query)
        return {hit.filename: [hit.snippet[start:end] for start, end in hit.highlights] for hit in hits}

    with _statements(db) as statements:
        assert highlighted("००४५१२") == {"csekk.pdf": ["004512"], "level.pdf": ["००४५१२"]}
    assert highlighted("004512") == {"csekk.pdf": ["004512"]}  # unchanged
    assert set(highlighted("csekket")) == {"csekk.pdf", "level.pdf"}
    assert highlighted("csekket -००४५१२") == {}
    assert highlighted("csekket -004512") == {"level.pdf": ["csekket"]}  # unchanged
    if _is_postgres(db):
        sql, params = _search_sql(statements)
        assert sql == _either_form_sql(GOLDEN_HU_SQL, "hungarian", "websearch_to_tsquery_1") != GOLDEN_HU_SQL
        assert (params["q"], params["q_latin"]) == ("००४५१२", "004512")


# --------------------------------------------------------------------------- languages: PostgreSQL only
@pytest.mark.postgres
def test_postgres_hu_only_case_runs_todays_statement(db: Session) -> None:
    world = _world_with_documents(db)
    with _statements(db) as statements:
        hits = search(db, world.firm.id, world.case.id, unicodedata.normalize("NFD", "kötbér"))
    assert hits
    (languages_query, _), (sql, params) = statements[0], _search_sql(statements)
    assert "DISTINCT documents.content_language" in languages_query
    assert sql == GOLDEN_HU_SQL
    assert params["websearch_to_tsquery_1"] == "kötbér"  # the bound query is NFC
    assert "ts_lexize" in statements[-1][0]  # the highlight lexemes, after the search


@pytest.mark.postgres
def test_postgres_mixed_case_binds_no_language_values(db: Session) -> None:
    firm, case = _case_with(db, ("mr", [MR_MEMO], "memo_mr.pdf"), ("en", [EN_NOTICE], "notice_en.pdf"))
    with _statements(db) as statements:
        assert search(db, firm.id, case.id, "004512")
    sql, params = _search_sql(statements)
    assert "chunks.language IN ('hi', 'mr')" in sql and "chunks.language = 'en'" in sql
    assert [key for key, value in params.items() if value in ("hu", "en", "hi", "mr")] == []


# --------------------------------------------------------------------------- prefix arm (2026-10-27)
# The Snowball stemmer of PostgreSQL's hungarian configuration stems "kötbért" to "kötb" but "kötbér" to
# "kötbér", and puts a hyphenated word before its parts ("műszaki átadás-átvételi" is műsz:1,
# átadás-átvétel:2, átadás:3), so "kötbér" and the phrase "műszaki átadás" missed passages; a later group of
# a hyphenated number ("01-09-987654") is stored as "-987654". The hu and en branches now also match by the
# SQLite rule on the simple vector. These tests run on both backends.
HANDOVER_PAGE = "A műszaki átadás-átvételi eljárás 2026. július 14-én kezdődött."
DEMAND_PAGE = (
    "A Megrendelő 3 395 000 Ft összegű késedelmi kötbért számított be, amelyet a Vállalkozó vitat.\n\n"
    "A Megrendelő a kötbért a vállalkozói díjba beszámítja.\n\n"
    "Cégjegyzékszám: 01-09-987654; számlaszám: 19900017-20045617-00000000."
)


def _demand_world(db: Session) -> Any:
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=[HANDOVER_PAGE], filename="jegyzokonyv.pdf")
    make_document(db, world.case, world.owner, pages=[DEMAND_PAGE], filename="felszolitas.pdf")
    return world


def test_a_phrase_ending_on_the_first_half_of_a_hyphenated_word_is_found(db: Session) -> None:
    world = _demand_world(db)
    hits = search(db, world.firm.id, world.case.id, '"műszaki átadás"')
    assert [(hit.filename, _highlighted(hit)) for hit in hits] == [("jegyzokonyv.pdf", ["műszaki átadás"])]
    assert prefix_tsquery(parse_query('"műszaki átadás"')) == "( ( 'műszak':* <-> 'átadá':* ) )"
    # the whole compound and the second half still work as before
    assert len(search(db, world.firm.id, world.case.id, '"műszaki átadás-átvételi"')) == 1
    assert len(search(db, world.firm.id, world.case.id, '"átvételi eljárás"')) == 1


def test_the_base_form_finds_the_inflected_form_the_stemmer_cuts_short(db: Session) -> None:
    world = _demand_world(db)
    hits = search(db, world.firm.id, world.case.id, "kötbér")
    assert {hit.filename for hit in hits} == {"felszolitas.pdf"}
    assert {text for hit in hits for text in _highlighted(hit)} == {"kötbért"}
    # an excluded word excludes its inflected forms too (beszámítás -> beszámítja)
    excluded = search(db, world.firm.id, world.case.id, "kötbér -beszámítás")
    assert len(excluded) == 1 and "beszámítja" not in excluded[0].snippet


def test_a_later_group_of_a_hyphenated_number_is_found(db: Session) -> None:
    world = _demand_world(db)
    for query, number in (("987654", "987654"), ("20045617", "20045617"), ("19900017", "19900017")):
        hits = search(db, world.firm.id, world.case.id, query)
        assert [_highlighted(hit) for hit in hits] == [[number]], query
    assert prefix_tsquery(parse_query("987654")) == "( ( '987654' | '-987654' ) )"


def test_stopwords_are_reported_as_ignored(db: Session) -> None:
    world = _demand_world(db)
    for query, ignored in (("mint", ["mint"]), ("a az és", ["a", "az", "és"]), ("kötbér mint", ["mint"])):
        result = run_search(db, world.firm.id, world.case.id, query)
        assert result.ignored_words == ignored, query
    assert run_search(db, world.firm.id, world.case.id, "mint").hits == []
    assert (
        run_search(db, world.firm.id, world.case.id, "kötbér -mint").ignored_words == []
    )  # excluded: not said
    assert run_search(db, world.firm.id, world.case.id, '"mint"').ignored_words == []  # quoted: searched
    # Devanagari stopwords count only where the case has Hindi or Marathi documents.
    assert run_search(db, world.firm.id, world.case.id, "आहे").ignored_words == []
    firm, case = _case_with(db, ("mr", [MR_MEMO], "memo_mr.pdf"))
    assert run_search(db, firm.id, case.id, "आहे").ignored_words == ["आहे"]


def test_search_endpoint_reports_ignored_words(db: Session, client: Any) -> None:
    world = _demand_world(db)
    login(client, world.viewer)
    body = client.get(f"/api/cases/{world.case.id}/search", params={"q": "mint"}).json()
    assert body == {"items": [], "ignored_words": ["mint"]}
    body = client.get(f"/api/cases/{world.case.id}/search", params={"q": "kötbér"}).json()
    assert body["ignored_words"] == [] and body["items"]


def test_highlights_follow_the_snowball_lexemes_when_given() -> None:
    text = "A teljesítés napja 2026. július 14.; a napon a felek jegyzőkönyvet vettek fel."
    parsed = parse_query("napjáig")
    assert highlight_spans(parsed, text) == []  # the prefix rule alone ("napjá") finds nothing here
    lexemes = {"napjáig": "nap", "napja": "nap", "napon": "nap", "teljesítés": "teljesítés"}
    spans = highlight_spans(parsed, text, lexemes)
    assert [text[start:end] for start, end in spans] == ["napja", "napon"]
    # a stopword has no lexeme and never matches by it
    assert highlight_spans(parse_query("napjáig"), "a a a", {"napjáig": "nap"}) == []


@pytest.mark.postgres
def test_postgres_highlights_every_snowball_hit(db: Session) -> None:
    world = make_world(db)
    make_document(
        db,
        world.case,
        world.owner,
        pages=["A teljesítés napja 2026. július 14.\n\nA felek a napon jegyzőkönyvet vettek fel."],
    )
    hits = search(db, world.firm.id, world.case.id, "napjáig")
    assert hits
    assert all(_highlighted(hit) for hit in hits), [hit.snippet for hit in hits]
    lexemes = snowball_lexemes(db, ["kötbér", "kötbért", "mint", "copies", "copy"])
    assert lexemes["hungarian"]["kötbért"] == "kötb" and "mint" not in lexemes["hungarian"]
    assert lexemes["english"]["copies"] == lexemes["english"]["copy"]
