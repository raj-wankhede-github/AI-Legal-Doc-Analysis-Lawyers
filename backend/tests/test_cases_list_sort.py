"""Sort and filters of the case list (FU-39): ``sort``, ``order``, ``case_type``, ``stage``.

Without them the list is ordered as before (last change, newest first). Empty values sort last in both
orders; case type and stage sort by the administrator's order of the firm's categories; ``next_hearing``
exists only in firms with a hearing diary.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from tests.factories import login, make_case, make_firm, make_user
from tests.fixtures.ingestion.builders import make_world
from verdictum import timeutils
from verdictum.models import Hearing, TaxonomyItem

START = datetime(2026, 3, 1, 8, 0, 0, tzinfo=UTC)


def _ids(client, **params) -> list[str]:  # type: ignore[no-untyped-def]
    response = client.get("/api/cases", params=params)
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


def _cases(db, world):  # type: ignore[no-untyped-def]
    """Four cases of the owner, changed an hour apart (the world's case first, so it is the oldest change)."""
    at = START
    world.case.updated_at, world.case.client_name = at, "Zeta Bt."
    db.commit()
    made = {"world": world.case}
    for hours, (key, fields) in enumerate(
        (
            ("bravo", {"title": "Bravo ügy", "reference_no": "KT/2026/0002", "client_name": "ügyfél Béla"}),
            ("alpha", {"title": "alpha ügy", "reference_no": None, "client_name": "Ábel Kft."}),
            (
                "charlie",
                {
                    "title": "Charlie ügy",
                    "reference_no": "KT/2026/0001",
                    "client_name": None,
                    "case_type": "munkajog",
                    "procedural_stage": "peren_kivuli",
                    "status": "closed",
                },
            ),
        ),
        start=1,
    ):
        made[key] = make_case(db, world.firm, world.owner, updated_at=at + timedelta(hours=hours), **fields)
    return made


def test_without_parameters_the_list_keeps_its_order_newest_change_first(db, client) -> None:
    world = make_world(db)
    cases = _cases(db, world)
    login(client, world.owner)
    newest_first = [str(cases[key].id) for key in ("charlie", "alpha", "bravo", "world")]
    assert _ids(client) == newest_first
    assert _ids(client, sort="updated") == _ids(client, sort="updated", order="desc") == newest_first
    assert _ids(client, order="asc") == newest_first[::-1]
    # Pagination follows the sort.
    page = client.get("/api/cases", params={"sort": "updated", "order": "asc", "limit": 2})
    assert [item["id"] for item in page.json()["items"]] == newest_first[::-1][:2]
    assert page.json()["total"] == 4


def test_text_columns_sort_case_insensitively_with_empty_values_last(db, client) -> None:
    world = make_world(db)
    cases = _cases(db, world)
    login(client, world.owner)
    ids = {key: str(case.id) for key, case in cases.items()}
    title = (
        world.case.title
    )  # "Építő-Mester Kft. kontra …": a non-ASCII first letter sorts after the ASCII ones
    assert title.startswith("É")
    assert _ids(client, sort="title")[:3] == [ids["alpha"], ids["bravo"], ids["charlie"]]
    assert _ids(client, sort="title", order="desc")[-3:] == [ids["charlie"], ids["bravo"], ids["alpha"]]
    # No case number: last in both orders, among themselves by the newest change.
    assert _ids(client, sort="reference_no") == [ids["charlie"], ids["bravo"], ids["alpha"], ids["world"]]
    assert _ids(client, sort="reference_no", order="desc") == [
        ids["bravo"],
        ids["charlie"],
        ids["alpha"],
        ids["world"],
    ]
    # No client: last.
    assert _ids(client, sort="client")[-1] == ids["charlie"]
    assert _ids(client, sort="client", order="desc")[-1] == ids["charlie"]
    # The SQLite search path (Python casefolding) keeps the sort.
    assert _ids(client, sort="title", q="ügy") == [ids["alpha"], ids["bravo"], ids["charlie"]]


def test_case_type_and_stage_sort_by_the_firms_category_order(db, client) -> None:
    world = make_world(db)
    cases = _cases(db, world)
    login(client, world.owner)
    ids = {key: str(case.id) for key, case in cases.items()}
    # The factory taxonomy lists polgari before munkajog and peren_kivuli before elsofoku (unlike the keys).
    assert _ids(client, sort="case_type")[-1] == ids["charlie"]  # munkajog
    assert _ids(client, sort="case_type", order="desc")[0] == ids["charlie"]
    assert _ids(client, sort="stage")[0] == ids["charlie"]  # peren_kivuli
    assert _ids(client, sort="stage", order="desc")[-1] == ids["charlie"]

    # The administrator's order decides, also for a deactivated category.
    munkajog = db.scalar(
        select(TaxonomyItem).where(TaxonomyItem.firm_id == world.firm.id, TaxonomyItem.key == "munkajog")
    )
    assert munkajog is not None
    munkajog.sort_order, munkajog.is_active = -1, False
    db.commit()
    assert _ids(client, sort="case_type")[0] == ids["charlie"]


def test_filters_by_case_type_and_stage(db, client, make_client) -> None:
    world = make_world(db)
    cases = _cases(db, world)
    other = make_case(db, world.firm, world.stranger, case_type="munkajog")  # not the owner's case
    login(client, world.owner)
    ids = {key: str(case.id) for key, case in cases.items()}
    assert _ids(client, case_type="munkajog") == [ids["charlie"]]
    assert str(other.id) not in _ids(client, case_type="munkajog")
    assert _ids(client, stage="peren_kivuli") == [ids["charlie"]]
    assert set(_ids(client, case_type="polgari", stage="elsofoku")) == {
        ids["world"],
        ids["alpha"],
        ids["bravo"],
    }
    assert _ids(client, case_type="munkajog", stage="elsofoku") == []
    # Combined with the status filter and the search, and counted.
    body = client.get("/api/cases", params={"case_type": "munkajog"}).json()  # status: all statuses
    assert body["total"] == 1
    assert client.get("/api/cases", params={"case_type": "munkajog", "status": "open"}).json()["total"] == 0
    assert _ids(client, case_type="polgari", q="bravo") == [ids["bravo"]]
    # A deactivated category still filters; a key no case has finds nothing.
    item = db.scalar(
        select(TaxonomyItem).where(TaxonomyItem.firm_id == world.firm.id, TaxonomyItem.key == "munkajog")
    )
    assert item is not None
    item.is_active = False
    db.commit()
    assert _ids(client, case_type="munkajog") == [ids["charlie"]]
    assert _ids(client, case_type="nincs_ilyen") == []
    # Another firm's admin sees none of it.
    other_admin = make_client()
    login(other_admin, make_user(db, world.other_firm, role="admin"))
    assert _ids(other_admin, case_type="munkajog") == []


@pytest.mark.parametrize(
    "params",
    [
        {"sort": "created"},
        {"sort": ""},
        {"order": "up"},
        {"case_type": "Polgári jog"},
        {"case_type": ""},
        {"stage": "x" * 65},
        {"stage": "_kezdo"},
    ],
)
def test_invalid_sort_and_filter_values_are_refused(db, client, params) -> None:
    world = make_world(db)
    login(client, world.owner)
    response = client.get("/api/cases", params=params)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")


def test_next_hearing_sorts_by_the_first_hearing_from_today_in_firms_with_a_diary(
    db, client, frozen_time
) -> None:
    firm = make_firm(db, legal_profile="in")
    advocate = make_user(db, firm)
    today = timeutils.utcnow().date()  # 2026-03-02, also in Kolkata at 09:00 UTC

    def case_with(title: str, *days: int):  # type: ignore[no-untyped-def]
        case = make_case(db, firm, advocate, title=title)
        for offset in days:
            db.add(
                Hearing(
                    firm_id=firm.id,
                    case_id=case.id,
                    hearing_date=today + timedelta(days=offset),
                    created_by_id=advocate.id,
                )
            )
        db.commit()
        return str(case.id)

    later = case_with("Later", 8, 30)
    sooner = case_with("Sooner", -3, 3)  # the past hearing does not count
    past_only = case_with("Past only", -10)
    none = case_with("No hearing")
    login(client, advocate)
    ascending = _ids(client, sort="next_hearing")
    assert ascending[:2] == [sooner, later]
    assert set(ascending[2:]) == {past_only, none}  # no next hearing: last
    descending = _ids(client, sort="next_hearing", order="desc")
    assert descending[:2] == [later, sooner]
    assert set(descending[2:]) == {past_only, none}
    body = client.get("/api/cases", params={"sort": "next_hearing"}).json()
    assert body["items"][0]["next_hearing"]["hearing_date"] == (today + timedelta(days=3)).isoformat()
    assert body["items"][1]["next_hearing"]["hearing_date"] == (today + timedelta(days=8)).isoformat()


def test_next_hearing_is_not_available_without_a_hearing_diary(db, client) -> None:
    world = make_world(db)
    login(client, world.owner)
    response = client.get("/api/cases", params={"sort": "next_hearing"})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {"sort": ["not_available"]}
