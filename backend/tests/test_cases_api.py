"""Cases API: create/list/get/update/delete, membership management, the permission matrix and the case
language (``content_language``) per legal profile."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from tests.factories import login, make_case, make_document, make_firm, make_user
from tests.fixtures.ingestion.builders import World, make_world
from verdictum import jobs
from verdictum.models import (
    AIUsage,
    AnalysisRun,
    AuditEvent,
    Case,
    CaseMember,
    Chunk,
    Document,
    DocumentPage,
    Draft,
    DraftVersion,
    Job,
    QAExchange,
    Template,
)
from verdictum.services.storage import LocalEncryptedStorage

CASE_KEYS = {
    "id",
    "title",
    "reference_no",
    "case_type",
    "procedural_stage",
    "status",
    "client_name",
    "content_language",
    "my_role",
    "document_count",
    "next_hearing",
    "created_at",
    "updated_at",
}
# The court details (null outside the India profile, revision 0007).
COURT_KEYS = {
    "court_name",
    "court_case_number",
    "cnr_number",
    "judge_name",
    "court_hall",
    "filing_date",
    "opposing_advocate",
}
DETAIL_KEYS = CASE_KEYS | COURT_KEYS | {"opposing_party", "description", "created_by", "members", "counts"}


def _client_for(make_client, user):
    client = make_client()
    login(client, user)
    return client


def _clients(make_client, world: World) -> dict:
    return {
        name: _client_for(make_client, getattr(world, name))
        for name in ("owner", "editor", "viewer", "admin", "stranger", "outsider")
    }


def _audit(db, action: str) -> list[AuditEvent]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


# --------------------------------------------------------------------------- create
def test_lawyer_creates_case_and_becomes_owner(db, client):
    world = make_world(db)
    login(client, world.owner)
    response = client.post(
        "/api/cases",
        json={
            "title": "  Építő-Mester Kft. kontra Lakóház Beruházó Zrt.  ",
            "reference_no": "KT/2026/0412",
            "case_type": "polgari",
            "procedural_stage": "peren_kivuli",
            "client_name": "Építő-Mester Kft.",
            "opposing_party": "Lakóház Beruházó Zrt.",
            "description": "Vállalkozási díj megfizetése.\r\nMásodik sor.",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == DETAIL_KEYS
    assert body["title"] == "Építő-Mester Kft. kontra Lakóház Beruházó Zrt."
    assert body["description"] == "Vállalkozási díj megfizetése.\nMásodik sor."
    assert (body["status"], body["my_role"], body["document_count"]) == ("open", "owner", 0)
    assert body["counts"] == {"documents": 0, "analyses": 0, "drafts": 0, "questions": 0}
    assert body["created_by"] == {
        "id": str(world.owner.id),
        "full_name": world.owner.full_name,
        "email": world.owner.email,
    }
    assert body["members"] == [{"user": body["created_by"], "role": "owner"}]
    assert body["content_language"] == "hu"  # the only language of the Hungarian profile
    events = _audit(db, "case.created")
    assert len(events) == 1
    assert events[0].case_id == uuid.UUID(body["id"])
    assert events[0].actor_user_id == world.owner.id
    assert events[0].details == {
        "title": "Építő-Mester Kft. kontra Lakóház Beruházó Zrt.",
        "case_type": "polgari",
        "procedural_stage": "peren_kivuli",
        "content_language": "hu",
    }


def test_assistant_cannot_create_cases_but_admin_can(db, make_client):
    world = make_world(db)
    payload = {"title": "Új ügy", "case_type": "polgari", "procedural_stage": "elsofoku"}
    assistant = _client_for(make_client, world.editor)
    assert assistant.post("/api/cases", json=payload).status_code == 403
    admin = _client_for(make_client, world.admin)
    assert admin.post("/api/cases", json=payload).status_code == 201


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"title": "X", "case_type": "nincs_ilyen", "procedural_stage": "elsofoku"}, "case_type"),
        ({"title": "X", "case_type": "polgari", "procedural_stage": "nincs"}, "procedural_stage"),
        ({"title": "   ", "case_type": "polgari", "procedural_stage": "elsofoku"}, "title"),
        ({"title": "X" * 301, "case_type": "polgari", "procedural_stage": "elsofoku"}, "title"),
        ({"title": "X", "case_type": "Polgári jog", "procedural_stage": "elsofoku"}, "case_type"),
        ({"title": "X", "case_type": "polgari", "procedural_stage": "elsofoku", "firm_id": "x"}, "firm_id"),
        (
            {"title": "X", "case_type": "polgari", "procedural_stage": "elsofoku", "content_language": "de"},
            "content_language",
        ),
        (
            {"title": "X", "case_type": "polgari", "procedural_stage": "elsofoku", "content_language": "en"},
            "content_language",
        ),
    ],
)
def test_create_validation(db, client, payload, field):
    world = make_world(db)
    login(client, world.owner)
    response = client.post("/api/cases", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert field in body["error"]["details"]["fields"]


def test_inactive_taxonomy_key_is_rejected_on_create(db, client):
    from verdictum.models import TaxonomyItem

    world = make_world(db)
    item = db.scalar(
        select(TaxonomyItem).where(TaxonomyItem.firm_id == world.firm.id, TaxonomyItem.key == "munkajog")
    )
    item.is_active = False
    db.commit()
    login(client, world.owner)
    response = client.post(
        "/api/cases", json={"title": "X", "case_type": "munkajog", "procedural_stage": "elsofoku"}
    )
    assert response.json()["error"]["details"]["fields"] == {"case_type": ["invalid_key"]}


# --------------------------------------------------------------------------- list / get
def test_list_visibility_filters_and_pagination(db, make_client):
    world = make_world(db)
    second = make_case(
        db,
        world.firm,
        world.stranger,
        title="Munkaügyi per – Kovács Béla",
        status="closed",
        case_type="munkajog",
    )
    make_case(db, world.other_firm, world.outsider, title="Idegen iroda ügye")
    make_document(db, world.case, world.owner)
    make_document(db, world.case, world.owner)

    owner = _client_for(make_client, world.owner)
    body = owner.get("/api/cases").json()
    assert body["total"] == 1
    item = body["items"][0]
    assert set(item) == CASE_KEYS
    assert (item["id"], item["my_role"], item["document_count"]) == (str(world.case.id), "owner", 2)

    admin = _client_for(make_client, world.admin)
    body = admin.get("/api/cases").json()
    assert body["total"] == 2
    assert {i["my_role"] for i in body["items"]} == {None}
    assert admin.get("/api/cases", params={"status": "closed"}).json()["items"][0]["id"] == str(second.id)
    # Hungarian casefolding with accents (also on SQLite)
    assert [i["id"] for i in admin.get("/api/cases", params={"q": "építő-mester"}).json()["items"]] == [
        str(world.case.id)
    ]
    assert admin.get("/api/cases", params={"q": "KOVÁCS"}).json()["total"] == 1
    assert admin.get("/api/cases", params={"q": "100%_"}).json()["total"] == 0
    page = admin.get("/api/cases", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 2
    assert len(page["items"]) == 1

    outsider = _client_for(make_client, world.outsider)
    assert [i["title"] for i in outsider.get("/api/cases").json()["items"]] == ["Idegen iroda ügye"]


def test_list_mine_limits_admins_to_their_own_cases(db, make_client):
    world = make_world(db)
    own = make_case(db, world.firm, world.admin, title="Az iroda vezetőjének ügye")
    make_case(db, world.firm, world.admin, title="Lezárt saját ügy", status="closed")

    admin = _client_for(make_client, world.admin)
    assert admin.get("/api/cases", params={"status": "open"}).json()["total"] == 2  # the whole firm
    body = admin.get("/api/cases", params={"status": "open", "mine": "true"}).json()
    # The dashboard counts the admin's own open cases from `total`, not from a page of every firm case.
    assert body["total"] == 1
    assert [(i["id"], i["my_role"]) for i in body["items"]] == [(str(own.id), "owner")]
    assert admin.get("/api/cases", params={"mine": "false"}).json()["total"] == 3

    # Everybody else sees only their own cases anyway.
    owner = _client_for(make_client, world.owner)
    assert owner.get("/api/cases", params={"mine": "true"}).json() == owner.get("/api/cases").json()


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 201},
        {"offset": -1},
        {"status": "deleted"},
        {"q": "x" * 201},
        {"mine": "maybe"},
    ],
)
def test_list_parameter_validation(db, client, params):
    world = make_world(db)
    login(client, world.owner)
    assert client.get("/api/cases", params=params).status_code == 422


def test_get_case_permission_matrix(db, make_client):
    world = make_world(db)
    clients = _clients(make_client, world)
    expected = {"owner": 200, "editor": 200, "viewer": 200, "admin": 200, "stranger": 404, "outsider": 404}
    for name, status in expected.items():
        response = clients[name].get(f"/api/cases/{world.case.id}")
        assert response.status_code == status, name
    admin_view = clients["admin"].get(f"/api/cases/{world.case.id}").json()
    assert admin_view["my_role"] is None
    assert [m["role"] for m in admin_view["members"]] == ["owner", "editor", "viewer"]
    assert clients["owner"].get(f"/api/cases/{uuid.uuid4()}").status_code == 404
    assert clients["owner"].get("/api/cases/not-a-uuid").status_code == 422


def test_unauthenticated_requests_are_rejected(db, client):
    world = make_world(db)
    assert client.get("/api/cases").status_code == 401
    assert client.get(f"/api/cases/{world.case.id}").status_code == 401
    assert client.post("/api/cases", json={}).status_code == 401


def test_counts_reflect_case_content(db, client):
    world = make_world(db)
    make_document(db, world.case, world.owner)
    db.add(
        AnalysisRun(
            id=uuid.uuid4(),
            firm_id=world.firm.id,
            case_id=world.case.id,
            step="facts",
            created_by_id=world.owner.id,
        )
    )
    db.add(
        QAExchange(
            id=uuid.uuid4(),
            firm_id=world.firm.id,
            case_id=world.case.id,
            question="Mi?",
            created_by_id=world.owner.id,
        )
    )
    db.commit()
    login(client, world.viewer)
    body = client.get(f"/api/cases/{world.case.id}").json()
    assert body["counts"] == {"documents": 1, "analyses": 1, "drafts": 0, "questions": 1}
    assert body["my_role"] == "viewer"


# --------------------------------------------------------------------------- update
def test_owner_updates_case(db, client, frozen_time):
    world = make_world(db)
    login(client, world.owner)
    before = client.get(f"/api/cases/{world.case.id}").json()
    frozen_time.advance(minutes=5)
    response = client.patch(
        f"/api/cases/{world.case.id}",
        json={"title": "Új cím", "status": "archived", "reference_no": None, "case_type": "munkajog"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["title"], body["status"], body["reference_no"], body["case_type"]) == (
        "Új cím",
        "archived",
        None,
        "munkajog",
    )
    assert body["updated_at"] != before["updated_at"]
    event = _audit(db, "case.updated")[0]
    assert event.details == {"fields": ["case_type", "status", "title"], "status": "archived"}
    # no-op update records nothing
    client.patch(f"/api/cases/{world.case.id}", json={"title": "Új cím"})
    assert len(_audit(db, "case.updated")) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"title": None},
        {"status": None},
        {"case_type": "nincs"},
        {"status": "deleted"},
        {"bogus": 1},
        {"content_language": None},
        {"content_language": "en"},
        {"content_language": "xx"},
    ],
)
def test_update_validation(db, client, payload):
    world = make_world(db)
    login(client, world.owner)
    response = client.patch(f"/api/cases/{world.case.id}", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_update_permission_matrix(db, make_client):
    world = make_world(db)
    clients = _clients(make_client, world)
    expected = {"owner": 200, "editor": 403, "viewer": 403, "admin": 403, "stranger": 404, "outsider": 404}
    for name, status in expected.items():
        response = clients[name].patch(f"/api/cases/{world.case.id}", json={"description": f"by {name}"})
        assert response.status_code == status, name
        if status >= 400:
            assert response.json()["error"]["code"] == ("forbidden" if status == 403 else "not_found")


def test_update_requires_csrf(db, client):
    world = make_world(db)
    login(client, world.owner)
    client.auto_csrf = False
    response = client.patch(f"/api/cases/{world.case.id}", json={"title": "X"})
    assert (response.status_code, response.json()["error"]["code"]) == (403, "csrf_failed")


# --------------------------------------------------------------------------- delete
def _populate_case(db, world: World, settings) -> tuple[Document, str]:
    storage = LocalEncryptedStorage(settings.storage_dir, settings)
    document = make_document(
        db, world.case, world.owner, pages=["Első oldal szövege.\n\nMásodik bekezdés.", "2. oldal"]
    )
    document.storage_key = storage.put(world.firm.id, document.id, b"%PDF-1.4 fake original")
    template = Template(id=uuid.uuid4(), firm_id=world.firm.id, name="Fizetési felszólítás", sections=[])
    db.add(template)
    db.flush()
    draft = Draft(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=world.case.id,
        template_id=template.id,
        template_version=1,
        title="Tervezet",
        created_by_id=world.owner.id,
    )
    db.add(draft)
    db.flush()
    db.add(
        DraftVersion(
            id=uuid.uuid4(),
            firm_id=world.firm.id,
            draft_id=draft.id,
            version_no=1,
            source="ai_generate",
            created_by_id=world.owner.id,
        )
    )
    usage = AIUsage(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=world.case.id,
        purpose="qa",
        provider="demo",
        model="demo",
        cost_usd=Decimal("0"),
    )
    db.add(usage)
    db.add(
        AnalysisRun(
            id=uuid.uuid4(),
            firm_id=world.firm.id,
            case_id=world.case.id,
            step="facts",
            created_by_id=world.owner.id,
        )
    )
    db.add(
        QAExchange(
            id=uuid.uuid4(),
            firm_id=world.firm.id,
            case_id=world.case.id,
            question="Mi?",
            created_by_id=world.owner.id,
        )
    )
    jobs.enqueue(
        db,
        firm_id=world.firm.id,
        kind="document.ingest",
        payload={"document_id": str(document.id)},
        case_id=world.case.id,
    )
    db.commit()
    return document, document.storage_key


def test_case_deletion_purges_content_and_blobs(db, client, settings):
    world = make_world(db)
    other_case = make_case(db, world.firm, world.owner, title="Másik ügy")
    other_document = make_document(db, other_case, world.owner)
    document, storage_key = _populate_case(db, world, settings)
    storage = LocalEncryptedStorage(settings.storage_dir, settings)
    assert storage.exists(world.firm.id, storage_key)
    login(client, world.owner)
    client.get(f"/api/documents/{document.id}/file")  # leaves a document.downloaded audit event

    case_id, document_id, firm_id = world.case.id, document.id, world.firm.id
    response = client.delete(f"/api/cases/{case_id}")
    assert response.status_code == 204
    db.expire_all()
    assert db.get(Case, case_id) is None
    for model in (CaseMember, Document, Chunk, AnalysisRun, QAExchange, Draft, Job):
        column = model.case_id
        assert db.scalar(select(func.count()).select_from(model).where(column == case_id)) == 0, (
            model.__name__
        )
    assert (
        db.scalar(
            select(func.count()).select_from(DocumentPage).where(DocumentPage.document_id == document_id)
        )
        == 0
    )
    assert db.scalar(select(func.count()).select_from(DraftVersion)) == 0
    assert not storage.exists(firm_id, storage_key)
    # cost accounting and the audit trail survive
    assert db.scalar(select(AIUsage.case_id)) is None
    assert db.scalar(select(func.count()).select_from(AIUsage)) == 1
    deleted = _audit(db, "case.deleted")
    assert len(deleted) == 1
    assert (deleted[0].case_id, deleted[0].details["documents_purged"]) == (case_id, 1)
    assert _audit(db, "document.downloaded")[0].case_id == case_id
    # other cases are untouched
    assert db.get(Document, other_document.id) is not None
    assert client.get(f"/api/cases/{case_id}").status_code == 404


def test_delete_permission_matrix(db, make_client):
    world = make_world(db)
    clients = _clients(make_client, world)
    for name, status in {
        "editor": 403,
        "viewer": 403,
        "admin": 403,
        "stranger": 404,
        "outsider": 404,
    }.items():
        assert clients[name].delete(f"/api/cases/{world.case.id}").status_code == status, name
    assert clients["owner"].delete(f"/api/cases/{world.case.id}").status_code == 204


# --------------------------------------------------------------------------- members
def test_owner_manages_members(db, client):
    world = make_world(db)
    login(client, world.owner)
    url = f"/api/cases/{world.case.id}/members"
    response = client.post(url, json={"user_id": str(world.stranger.id), "role": "viewer"})
    assert response.status_code == 201, response.text
    assert response.json() == {
        "user": {
            "id": str(world.stranger.id),
            "full_name": world.stranger.full_name,
            "email": world.stranger.email,
        },
        "role": "viewer",
    }
    assert (
        client.post(url, json={"user_id": str(world.stranger.id), "role": "editor"}).json()["error"]["code"]
        == "already_member"
    )

    response = client.patch(f"{url}/{world.stranger.id}", json={"role": "editor"})
    assert (response.status_code, response.json()["role"]) == (200, "editor")
    assert client.delete(f"{url}/{world.stranger.id}").status_code == 204
    assert client.delete(f"{url}/{world.stranger.id}").status_code == 404

    assert [e.details for e in _audit(db, "case.member.added")] == [{"role": "viewer", "self_added": False}]
    assert [e.details for e in _audit(db, "case.member.updated")] == [
        {"old_role": "viewer", "new_role": "editor"}
    ]
    assert [e.details for e in _audit(db, "case.member.removed")] == [
        {"role": "editor", "self_removed": False}
    ]


def test_member_validation(db, client):
    world = make_world(db)
    inactive = make_user(db, world.firm, is_active=False)
    login(client, world.owner)
    url = f"/api/cases/{world.case.id}/members"
    assert (
        client.post(url, json={"user_id": str(inactive.id), "role": "viewer"}).json()["error"]["code"]
        == "user_inactive"
    )
    response = client.post(url, json={"user_id": str(world.outsider.id), "role": "viewer"})
    assert (response.status_code, response.json()["error"]["details"]["fields"]) == (
        422,
        {"user_id": ["unknown_user"]},
    )
    assert client.post(url, json={"user_id": str(uuid.uuid4()), "role": "viewer"}).status_code == 422
    assert client.post(url, json={"user_id": str(world.stranger.id), "role": "admin"}).status_code == 422
    assert client.patch(f"{url}/{uuid.uuid4()}", json={"role": "viewer"}).status_code == 404


def test_last_owner_cannot_be_removed_or_demoted(db, client):
    world = make_world(db)
    login(client, world.owner)
    url = f"/api/cases/{world.case.id}/members/{world.owner.id}"
    for response in (client.patch(url, json={"role": "editor"}), client.delete(url)):
        assert (response.status_code, response.json()["error"]["code"]) == (409, "last_owner")
    # with a second owner, the first one may step down
    assert (
        client.patch(
            f"/api/cases/{world.case.id}/members/{world.editor.id}", json={"role": "owner"}
        ).status_code
        == 200
    )
    assert client.patch(url, json={"role": "viewer"}).status_code == 200


def test_member_management_permission_matrix(db, make_client):
    world = make_world(db)
    clients = _clients(make_client, world)
    target = make_user(db, world.firm)
    expected = {"editor": 403, "viewer": 403, "stranger": 404, "outsider": 404}
    for name, status in expected.items():
        response = clients[name].post(
            f"/api/cases/{world.case.id}/members", json={"user_id": str(target.id), "role": "viewer"}
        )
        assert response.status_code == status, name
        response = clients[name].patch(
            f"/api/cases/{world.case.id}/members/{world.viewer.id}", json={"role": "editor"}
        )
        assert response.status_code == status, name
    for name in ("editor", "stranger", "outsider"):  # removing someone else
        status = 403 if name == "editor" else 404
        assert (
            clients[name].delete(f"/api/cases/{world.case.id}/members/{world.viewer.id}").status_code
            == status
        )


def test_admin_without_membership_manages_members_and_adds_self(db, make_client):
    world = make_world(db)
    admin = _client_for(make_client, world.admin)
    url = f"/api/cases/{world.case.id}/members"
    assert admin.get(f"/api/cases/{world.case.id}/documents").status_code == 404  # no content access yet
    assert admin.patch(f"{url}/{world.viewer.id}", json={"role": "editor"}).status_code == 200
    response = admin.post(url, json={"user_id": str(world.admin.id), "role": "viewer"})
    assert response.status_code == 201
    event = _audit(db, "case.member.added")[0]
    assert (event.actor_user_id, event.details) == (world.admin.id, {"role": "viewer", "self_added": True})
    assert admin.get(f"/api/cases/{world.case.id}/documents").status_code == 200  # now a member
    assert admin.get(f"/api/cases/{world.case.id}").json()["my_role"] == "viewer"


def test_member_can_leave_and_then_loses_access(db, make_client):
    world = make_world(db)
    viewer = _client_for(make_client, world.viewer)
    assert viewer.delete(f"/api/cases/{world.case.id}/members/{world.editor.id}").status_code == 403
    response = viewer.delete(f"/api/cases/{world.case.id}/members/{world.viewer.id}")
    assert response.status_code == 204
    assert _audit(db, "case.member.removed")[0].details == {"role": "viewer", "self_removed": True}
    assert viewer.get(f"/api/cases/{world.case.id}").status_code == 404
    assert viewer.get("/api/cases").json()["total"] == 0


# --------------------------------------------------------------------------- case language (legal profiles)
def _india_lawyer(db, make_client, **firm_fields):
    firm = make_firm(db, name="Deshmukh & Associates", legal_profile="in", **firm_fields)
    lawyer = make_user(db, firm, role="lawyer", full_name="Adv. Rohan Kulkarni")
    return firm, lawyer, _client_for(make_client, lawyer)


CHEQUE_CASE = {
    "title": "Sahyadri Agro Traders (fictional) v. Pawar Hardware (fictional)",
    "case_type": "cheque_dishonour",
    "procedural_stage": "pre_litigation",
}


def test_india_case_defaults_to_the_firm_language(db, make_client):
    _, _, client = _india_lawyer(db, make_client)
    response = client.post("/api/cases", json=CHEQUE_CASE)
    assert response.status_code == 201, response.text
    assert response.json()["content_language"] == "en"
    _, _, marathi_client = _india_lawyer(db, make_client, default_content_language="mr")
    assert marathi_client.post("/api/cases", json=CHEQUE_CASE).json()["content_language"] == "mr"


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_india_case_takes_any_of_the_profiles_output_languages(db, make_client, language):
    _, _, client = _india_lawyer(db, make_client)
    response = client.post(
        "/api/cases",
        json={**CHEQUE_CASE, "title": "धनादेश अनादर प्रकरण – कलम 138", "content_language": language},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["title"], body["content_language"]) == ("धनादेश अनादर प्रकरण – कलम 138", language)
    (event,) = _audit(db, "case.created")
    assert event.details is not None and event.details["content_language"] == language
    listed = client.get("/api/cases").json()["items"][0]
    assert listed["content_language"] == language


def test_india_case_rejects_hungarian(db, make_client):
    _, _, client = _india_lawyer(db, make_client)
    response = client.post("/api/cases", json={**CHEQUE_CASE, "content_language": "hu"})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {"content_language": ["invalid_language"]}
    assert db.scalar(select(func.count()).select_from(Case)) == 0


def test_hungarian_case_rejects_other_languages_with_invalid_language(db, client):
    world = make_world(db)
    login(client, world.owner)
    payload = {"title": "X", "case_type": "polgari", "procedural_stage": "elsofoku", "content_language": "mr"}
    response = client.post("/api/cases", json=payload)
    assert response.json()["error"]["details"]["fields"] == {"content_language": ["invalid_language"]}
    explicit = client.post("/api/cases", json={**payload, "content_language": "hu"})
    assert explicit.status_code == 201 and explicit.json()["content_language"] == "hu"


def test_case_language_can_be_changed_and_is_audited(db, make_client):
    firm, lawyer, client = _india_lawyer(db, make_client)
    case = make_case(db, firm, lawyer, content_language="en")
    response = client.patch(f"/api/cases/{case.id}", json={"content_language": "hi"})
    assert response.status_code == 200, response.text
    assert response.json()["content_language"] == "hi"
    (event,) = _audit(db, "case.updated")
    assert event.details == {"fields": ["content_language"], "content_language": "hi"}
    rejected = client.patch(f"/api/cases/{case.id}", json={"content_language": "hu"})
    assert rejected.status_code == 422
    assert rejected.json()["error"]["details"]["fields"] == {"content_language": ["invalid_language"]}
    db.expire_all()
    assert db.get(Case, case.id).content_language == "hi"


def test_stored_language_is_accepted_unchanged_after_a_profile_switch(db, make_client):
    world = make_world(db)
    owner = _client_for(make_client, world.owner)
    admin = _client_for(make_client, world.admin)
    assert admin.patch("/api/admin/settings", json={"legal_profile": "in"}).status_code == 200
    # the Hungarian case keeps "hu"; a PATCH that resends it (as the edit form does) is accepted
    response = owner.patch(
        f"/api/cases/{world.case.id}", json={"title": "Építő-Mester Kft. ügye", "content_language": "hu"}
    )
    assert response.status_code == 200, response.text
    assert (response.json()["title"], response.json()["content_language"]) == ("Építő-Mester Kft. ügye", "hu")
    (event,) = _audit(db, "case.updated")
    assert event.details == {"fields": ["title"]}
    # moving it to an India language works; moving it back to hu does not
    assert owner.patch(f"/api/cases/{world.case.id}", json={"content_language": "mr"}).status_code == 200
    back = owner.patch(f"/api/cases/{world.case.id}", json={"content_language": "hu"})
    assert back.status_code == 422
    # new cases of the switched firm get the new default language
    created = owner.post(
        "/api/cases", json={"title": "Új", "case_type": "cheque_dishonour", "procedural_stage": "filing"}
    )
    assert created.status_code == 201, created.text
    assert created.json()["content_language"] == "en"
