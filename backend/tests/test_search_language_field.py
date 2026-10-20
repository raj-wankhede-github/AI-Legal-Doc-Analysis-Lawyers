"""Search hits carry the chunk's content language (``SearchHit.language`` / ``SearchHitOut.language``).

The frontend uses it for the ``lang`` attribute of snippets. Search behaviour itself is unchanged here.
"""

from __future__ import annotations

from tests.factories import login, make_case, make_document, make_firm, make_user
from verdictum.services import search as search_service

ENGLISH_NOTICE = (
    "The cheque No. 004512 dated 14.09.2026 for Rs. 4,50,000 was returned unpaid with the remark "
    "'funds insufficient'."
)
MARATHI_MEMO = "धनादेश क्रमांक 004512 दिनांक 14.09.2026 रोजी अपुऱ्या निधीमुळे न वटता परत आला."
HINDI_REPLY = "चेक संख्या 004512 केवल सुरक्षा के रूप में दिया गया था, यह कथन असत्य है।"


def test_search_hits_report_the_chunk_language(db) -> None:
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm)
    case = make_case(db, firm, owner)
    make_document(db, case, owner, pages=[ENGLISH_NOTICE], filename="01_notice_en.pdf", content_language="en")
    make_document(db, case, owner, pages=[MARATHI_MEMO], filename="03_memo_mr.pdf", content_language="mr")
    make_document(db, case, owner, pages=[HINDI_REPLY], filename="04_reply_hi.pdf", content_language="hi")

    hits = search_service.search(db, firm.id, case.id, "004512")
    assert {hit.filename: hit.language for hit in hits} == {
        "01_notice_en.pdf": "en",
        "03_memo_mr.pdf": "mr",
        "04_reply_hi.pdf": "hi",
    }
    labels = {hit.language: hit.label for hit in hits}
    assert labels == {"en": "Page 1", "mr": "पृष्ठ 1", "hi": "पृष्ठ 1"}


def test_hungarian_hits_are_hu(db) -> None:
    firm = make_firm(db)
    owner = make_user(db, firm)
    case = make_case(db, firm, owner)
    make_document(db, case, owner, pages=["A vállalkozási díj 5 000 000 Ft."])
    (hit,) = search_service.search(db, firm.id, case.id, "vállalkozási")
    assert (hit.language, hit.label) == ("hu", "1. oldal")


def test_search_api_returns_the_language(client, db) -> None:
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm)
    case = make_case(db, firm, owner, content_language="mr")
    make_document(db, case, owner, pages=[MARATHI_MEMO], filename="03_memo_mr.pdf", content_language="mr")
    make_document(db, case, owner, pages=[ENGLISH_NOTICE], filename="01_notice_en.pdf", content_language="en")
    login(client, owner)

    response = client.get(f"/api/cases/{case.id}/search", params={"q": "004512"})
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert {item["filename"]: item["language"] for item in items} == {
        "03_memo_mr.pdf": "mr",
        "01_notice_en.pdf": "en",
    }
    for item in items:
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
