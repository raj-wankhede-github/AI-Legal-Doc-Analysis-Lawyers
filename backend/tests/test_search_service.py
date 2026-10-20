"""Search: ranking, Hungarian matching, query syntax, plain-text snippets with highlight offsets, scope."""

from __future__ import annotations

import pytest

from tests.factories import login, make_case, make_document
from tests.fixtures.ingestion.builders import make_world
from verdictum.errors import AppError
from verdictum.services.search import build_snippet, parse_query, search, stem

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
