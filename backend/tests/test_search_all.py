"""Search across one's cases (``GET /api/search``, ``services.search.run_search_all``).

The documents of every case the caller is a member of (any case role, any case status) are searched at once;
a firm administrator's other cases, the firm's cases without the caller and other firms' cases stay out. Each
chunk is matched and ranked with its own language's profile, exactly as in its case's search, and the
per-case statements stay as recorded (``test_search_service.py``: ``GOLDEN_HU_SQL`` and the golden file).
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy.dialects.postgresql import psycopg

from tests.factories import login, make_case, make_document, make_firm, make_user
from tests.fixtures.ingestion.builders import make_world
from verdictum import timeutils
from verdictum.errors import AppError
from verdictum.services.search import run_search, run_search_all, search_all_statement, search_statement

PENALTY = "A kötbér összege napi 242 500 Ft, a kötbér felső határa 4 850 000 Ft."
OTHER_PENALTY = "A késedelmi kötbér a szerződés 8. pontja szerint jár."
EN_NOTICE = "The cheque No. 004512 dated 14.09.2026 for Rs. 4,50,000 was returned unpaid."
MR_MEMO = "धनादेश क्रमांक ००४५१२ दिनांक १४.०९.२०२६ रोजी अपुऱ्या निधीमुळे परत आला."
HI_REPLY = "चेक संख्या 004512 केवल सुरक्षा के रूप में दिया गया था, यह कथन असत्य है।"

HIT_KEYS = {
    "chunk_id",
    "document_id",
    "filename",
    "page_no",
    "label",
    "snippet",
    "highlights",
    "score",
    "language",
    "case",
}


def _case_ids(hits) -> set[uuid.UUID]:
    return {hit.case_id for hit in hits}


# --------------------------------------------------------------------------- scope
def test_only_the_member_cases_of_the_user_are_searched(db) -> None:
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=[PENALTY], filename="szerzodes.pdf")
    # The viewer's second case, closed: every case status is searched.
    closed = make_case(db, world.firm, world.viewer, title="Lezárt ügy", status="closed")
    make_document(db, closed, world.viewer, pages=[OTHER_PENALTY], filename="lezart.pdf")
    archived = make_case(db, world.firm, world.stranger, members={world.viewer: "viewer"}, status="archived")
    make_document(db, archived, world.stranger, pages=["Archivált kötbér ügy."], filename="archiv.pdf")
    # A case of the firm without the viewer, and a case of another firm.
    not_member = make_case(db, world.firm, world.stranger, title="Idegen ügy")
    make_document(db, not_member, world.stranger, pages=["A kötbér itt nem látható."], filename="idegen.pdf")
    foreign = make_case(db, world.other_firm, world.outsider)
    make_document(db, foreign, world.outsider, pages=["Kötbér egy másik irodánál."], filename="kulso.pdf")

    result = run_search_all(db, world.firm.id, world.viewer.id, "kötbér")
    assert _case_ids(result.hits) == {world.case.id, closed.id, archived.id}
    assert {hit.filename for hit in result.hits} == {"szerzodes.pdf", "lezart.pdf", "archiv.pdf"}
    assert {case.status for case in result.cases.values()} == {"open", "closed", "archived"}
    assert result.cases[closed.id].title == "Lezárt ügy"
    assert all(hit.score >= nxt.score for hit, nxt in zip(result.hits, result.hits[1:], strict=False))

    # The stranger sees the other two cases only; another firm's user sees nothing of this firm.
    stranger = run_search_all(db, world.firm.id, world.stranger.id, "kötbér")
    assert _case_ids(stranger.hits) == {archived.id, not_member.id}
    assert _case_ids(run_search_all(db, world.other_firm.id, world.outsider.id, "kötbér").hits) == {
        foreign.id
    }
    # A user id of this firm with the other firm's id (a wrong tenant) finds nothing: both filters hold.
    assert run_search_all(db, world.other_firm.id, world.viewer.id, "kötbér").hits == []


def test_an_administrator_searches_only_the_cases_they_are_a_member_of(db) -> None:
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=[PENALTY])
    assert run_search_all(db, world.firm.id, world.admin.id, "kötbér").hits == []
    own = make_case(db, world.firm, world.admin, title="Az adminisztrátor ügye")
    make_document(db, own, world.admin, pages=[OTHER_PENALTY])
    assert _case_ids(run_search_all(db, world.firm.id, world.admin.id, "kötbér").hits) == {own.id}


def test_only_ready_documents_are_searched(db) -> None:
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=["Kötbér feldolgozás alatt."], status="processing")
    make_document(db, world.case, world.owner, pages=["Kötbér hibás feldolgozás."], status="failed")
    assert run_search_all(db, world.firm.id, world.owner.id, "kötbér").hits == []
    make_document(db, world.case, world.owner, pages=[PENALTY])
    (hit,) = run_search_all(db, world.firm.id, world.owner.id, "kötbér").hits
    assert hit.case_id == world.case.id and "felső határa" in hit.snippet


# --------------------------------------------------------------------------- matching and ranking
def test_each_chunk_matches_and_ranks_as_in_its_own_case(db) -> None:
    """Hungarian, English and Devanagari cases at once: every hit is the hit of its own case's search."""
    firm = make_firm(db, legal_profile="in")
    lawyer = make_user(db, firm)
    start = timeutils.utcnow()
    cases = {}
    for minute, (language, text, filename) in enumerate(
        (
            ("hu", PENALTY, "szerzodes.pdf"),
            ("en", EN_NOTICE, "notice_en.pdf"),
            ("mr", MR_MEMO, "memo_mr.pdf"),
            ("hi", HI_REPLY, "reply_hi.pdf"),
        )
    ):
        case = make_case(db, firm, lawyer, title=f"Case {language}", content_language="en")
        make_document(
            db,
            case,
            lawyer,
            pages=[text],
            filename=filename,
            content_language=language,
            created_at=start + timedelta(minutes=minute),
        )
        cases[language] = case

    for query, languages in (("004512", {"en", "mr", "hi"}), ("kötbér", {"hu"}), ("धनादेश", {"mr"})):
        result = run_search_all(db, firm.id, lawyer.id, query)
        assert {hit.language for hit in result.hits} == languages, query
        for hit in result.hits:
            own = run_search(db, firm.id, hit.case_id, query).hits
            same = [other for other in own if other.chunk_id == hit.chunk_id]
            assert len(same) == 1, (query, hit.filename)
            assert (same[0].snippet, same[0].highlights, same[0].score, same[0].label) == (
                hit.snippet,
                hit.highlights,
                hit.score,
                hit.label,
            )
            assert hit.case_id == cases[hit.language].id


def test_the_best_hits_overall_up_to_the_limit(db) -> None:
    world = make_world(db)
    make_document(
        db, world.case, world.owner, pages=["\n\n".join(f"{i}. kötbér bekezdés." for i in range(30))]
    )
    second = make_case(db, world.firm, world.owner)
    make_document(db, second, world.owner, pages=["Kötbér, kötbér, kötbér: a kötbér háromszor."])
    hits = run_search_all(db, world.firm.id, world.owner.id, "kötbér", limit=5).hits
    assert len(hits) == 5
    assert hits[0].case_id == second.id  # four mentions beat one
    assert len(run_search_all(db, world.firm.id, world.owner.id, "kötbér", limit=500).hits) == 31  # cap 50


def test_ignored_words_follow_the_languages_of_all_the_cases(db) -> None:
    firm = make_firm(db, legal_profile="in")
    lawyer = make_user(db, firm)
    hu_case = make_case(db, firm, lawyer, content_language="en")
    make_document(db, hu_case, lawyer, pages=[PENALTY], content_language="hu")
    assert run_search_all(db, firm.id, lawyer.id, "mint").ignored_words == ["mint"]
    assert run_search_all(db, firm.id, lawyer.id, "आहे").ignored_words == []
    mr_case = make_case(db, firm, lawyer, content_language="mr")
    make_document(db, mr_case, lawyer, pages=[MR_MEMO], content_language="mr")
    result = run_search_all(db, firm.id, lawyer.id, "आहे")
    assert (result.hits, result.ignored_words) == ([], ["आहे"])


@pytest.mark.parametrize("query", ["", "   ", None, "x" * 201])
def test_invalid_queries(db, query) -> None:
    world = make_world(db)
    with pytest.raises(AppError) as info:
        run_search_all(db, world.firm.id, world.owner.id, query)
    assert (info.value.code, info.value.status_code) == ("validation_error", 422)


def test_the_statement_scopes_by_firm_and_membership_and_leaves_the_case_statement_alone() -> None:
    firm_id, user_id, case_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    dialect = psycopg.dialect()
    for languages in ({"hu"}, {"hu", "en"}, {"en", "mr"}):
        statement = search_all_statement("kötbér", languages, firm_id=firm_id, user_id=user_id)
        sql = str(statement.compile(dialect=dialect))
        params = statement.compile(dialect=dialect).params
        assert "chunks.case_id IN (SELECT case_members.case_id" in sql
        assert "documents.case_id IN (SELECT case_members.case_id" in sql
        assert "chunks.case_id = " not in sql and "documents.case_id = " not in sql
        assert sql.startswith("SELECT chunks.id, chunks.document_id, chunks.page_no, chunks.chunk_index, ")
        assert {params[name] for name in params if name.startswith("firm_id")} == {firm_id}
        assert {params[name] for name in params if name.startswith("user_id")} == {user_id}
        case_statement = search_statement("kötbér", languages, firm_id=firm_id, case_id=case_id)
        case_sql = str(case_statement.compile(dialect=dialect))
        assert "case_members" not in case_sql
        # Only the scope differs: from the status filter on (the match, the order, the limit) the statement
        # is the case statement, with the same bound query texts.
        tail = "documents.status = %(status_1)s::VARCHAR AND "
        assert sql[sql.index(tail) :] == case_sql[case_sql.index(tail) :]
    assert search_all_statement("आहे", {"mr"}, firm_id=firm_id, user_id=user_id) is None
    assert search_all_statement("kötbér", set(), firm_id=firm_id, user_id=user_id) is None


# --------------------------------------------------------------------------- API
def test_search_endpoint_returns_hits_with_their_case(db, client) -> None:
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=[PENALTY], filename="szerzodes.pdf")
    archived = make_case(
        db,
        world.firm,
        world.owner,
        members={world.viewer: "viewer"},
        reference_no="KT/2026/0001",
        status="archived",
    )
    make_document(db, archived, world.owner, pages=[OTHER_PENALTY], filename="regi.pdf")
    login(client, world.viewer)
    response = client.get("/api/search", params={"q": "kötbér"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"items", "ignored_words"}
    items = body["items"]
    assert {item["filename"] for item in items} == {"szerzodes.pdf", "regi.pdf"}
    for item in items:
        assert set(item) == HIT_KEYS
        start, end = item["highlights"][0]
        assert item["snippet"][start:end].casefold().startswith("kötbér")
    by_file = {item["filename"]: item["case"] for item in items}
    assert by_file["regi.pdf"] == {
        "id": str(archived.id),
        "title": archived.title,
        "reference_no": "KT/2026/0001",
        "status": "archived",
    }
    assert by_file["szerzodes.pdf"]["id"] == str(world.case.id)
    # The hit opens like a case search hit: its chunk is readable by the member.
    assert client.get(f"/api/chunks/{items[0]['chunk_id']}").status_code == 200

    assert len(client.get("/api/search", params={"q": "kötbér", "limit": 1}).json()["items"]) == 1
    common = client.get("/api/search", params={"q": "mint"}).json()
    assert (common["items"], common["ignored_words"]) == ([], ["mint"])


def test_search_endpoint_access(db, make_client) -> None:
    world = make_world(db)
    make_document(db, world.case, world.owner, pages=[PENALTY])
    expected = {"owner": 1, "editor": 1, "viewer": 1, "admin": 0, "stranger": 0, "outsider": 0}
    for name, count in expected.items():
        client = make_client()
        login(client, getattr(world, name))
        response = client.get("/api/search", params={"q": "kötbér"})
        assert response.status_code == 200, (name, response.text)
        assert len(response.json()["items"]) == count, name
    assert make_client().get("/api/search", params={"q": "kötbér"}).status_code == 401


@pytest.mark.parametrize(
    "params",
    [{"q": ""}, {"q": "  "}, {}, {"q": "x" * 201}, {"q": "kötbér", "limit": 0}, {"q": "kötbér", "limit": 51}],
)
def test_search_endpoint_validation(db, client, params) -> None:
    world = make_world(db)
    login(client, world.viewer)
    response = client.get("/api/search", params=params)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")
