"""Search words marked in the document viewer (FU-44): ``GET /api/documents/{id}/pages/{n}?q=``.

With ``q`` every passage of the page carries ``matches``, the spans of the words the search matches in it as
page offsets, computed with the search's own matching (stems, accents kept, Devanagari folding, both digit
forms); without ``q`` the response is exactly as before.
"""

from __future__ import annotations

import pytest

from tests.factories import login, make_case, make_document, make_firm, make_user
from tests.fixtures.ingestion.builders import make_world
from verdictum.errors import AppError
from verdictum.services.search import match_ranges

PAGE = (
    "A felek vállalkozási szerződést kötöttek.\n\n"
    "A késedelmi kötbér napi 242 500 Ft; a kötbért a Megrendelő beszámította.\n\n"
    "Késedelmi kamat nem jár."
)
MR_PAGE = "हे प्रकरण पुणे येथील न्यायालयात प्रलंबित आहे.\n\nधनादेश क्रमांक ००४५१२ परत आला."
PAGE_KEYS = {"page_no", "label", "method", "ocr_confidence", "text", "chunks"}
CHUNK_KEYS = {"id", "chunk_index", "char_start", "char_end"}


def _page(client, document_id, **params):  # type: ignore[no-untyped-def]
    response = client.get(f"/api/documents/{document_id}/pages/1", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _marked(body) -> list[list[str]]:  # type: ignore[no-untyped-def]
    return [[body["text"][start:end] for start, end in chunk["matches"]] for chunk in body["chunks"]]


def test_without_q_the_page_is_unchanged(db, client) -> None:
    world = make_world(db)
    document = make_document(db, world.case, world.owner, pages=[PAGE])
    login(client, world.viewer)
    for params in ({}, {"q": ""}, {"q": "   "}):
        body = _page(client, document.id, **params)
        assert set(body) == PAGE_KEYS
        assert body["ocr_confidence"] is None  # an unset-looking None field stays in the response
        assert [set(chunk) for chunk in body["chunks"]] == [CHUNK_KEYS] * 3


def test_q_marks_the_words_the_search_matches_as_page_offsets(db, client) -> None:
    world = make_world(db)
    document = make_document(db, world.case, world.owner, pages=[PAGE])
    login(client, world.viewer)
    body = _page(client, document.id, q="kötbér")
    assert set(body) == PAGE_KEYS
    assert [set(chunk) for chunk in body["chunks"]] == [CHUNK_KEYS | {"matches"}] * 3
    # The inflected form by its stem, in the second passage only; the offsets are the page's.
    assert _marked(body) == [[], ["kötbér", "kötbért"], []]
    assert body["chunks"][1]["matches"][0][0] > body["chunks"][1]["char_start"]
    # Accents are kept (as in the search); case is not.
    assert _marked(_page(client, document.id, q="kotber")) == [[], [], []]
    assert _marked(_page(client, document.id, q="KÉSEDELMI")) == [[], ["késedelmi"], ["Késedelmi"]]
    # Every alternative is marked; an excluded word is not.
    assert _marked(_page(client, document.id, q="szerződés or kamat -kötbér")) == [
        ["szerződést"],
        [],
        ["kamat"],
    ]
    assert _marked(_page(client, document.id, q='"napi 242 500"')) == [[], ["napi 242 500"], []]
    assert _marked(_page(client, document.id, q="mint")) == [[], [], []]  # a stopword alone: nothing


def test_q_marks_devanagari_words_by_stem_folding_and_both_digit_forms(db, client) -> None:
    firm = make_firm(db, legal_profile="in")
    advocate = make_user(db, firm)
    case = make_case(db, firm, advocate, content_language="mr")
    document = make_document(db, case, advocate, pages=[MR_PAGE], content_language="mr")
    login(client, advocate)
    assert _marked(_page(client, document.id, q="न्यायालय")) == [["न्यायालयात"], []]
    assert _marked(_page(client, document.id, q="004512")) == [[], ["००४५१२"]]
    assert _marked(_page(client, document.id, q="००४५१२ धनादेश")) == [[], ["धनादेश", "००४५१२"]]


def test_q_has_the_length_limit_of_the_search_and_the_access_of_the_page(db, make_client) -> None:
    world = make_world(db)
    document = make_document(db, world.case, world.owner, pages=[PAGE])
    member = make_client()
    login(member, world.viewer)
    response = member.get(f"/api/documents/{document.id}/pages/1", params={"q": "x" * 201})
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")
    assert member.get(f"/api/documents/{document.id}/pages/1", params={"q": "x" * 200}).status_code == 200
    for user in (world.admin, world.stranger, world.outsider):
        client = make_client()
        login(client, user)
        assert client.get(f"/api/documents/{document.id}/pages/1", params={"q": "kötbér"}).status_code == 404


def test_match_ranges_uses_each_passages_own_language(db) -> None:
    passages = [("A kötbért beszámította.", "hu"), ("न्यायालयात प्रलंबित", "mr"), ("The cheque bounced.", "en")]
    expected = [[(2, 9)], [(0, 10)], [(4, 10)]]
    assert match_ranges(db, passages, "kötbér or न्यायालय or cheque") == expected
    # Every word of the query is marked where it occurs, also when the passage lacks the others.
    assert match_ranges(db, passages, "kötbér न्यायालय cheque") == expected
    assert match_ranges(db, passages, "​") == [[], [], []]
    with pytest.raises(AppError) as info:
        match_ranges(db, passages, " ")
    assert info.value.status_code == 422
