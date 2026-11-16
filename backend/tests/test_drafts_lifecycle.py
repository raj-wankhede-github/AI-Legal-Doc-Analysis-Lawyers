"""Full draft lifecycle in demo mode on the sample case: create → job → v1 → manual edit v2 → revise v3 →
DOCX export, with assertions on grounding, flags, review counts, progress, usage and audit."""

from __future__ import annotations

import io
import uuid
from typing import Any

import pytest
from docx import Document as load_docx
from sqlalchemy import select

from tests.factories import login, run_jobs
from tests.test_drafts_helpers import all_paragraphs, section, section_text, setup_drafting
from verdictum.ai.demo import DemoProvider
from verdictum.ai.schemas.drafting import has_missing_marker
from verdictum.ai.verification import match_score
from verdictum.models import AIUsage, AuditEvent, Chunk, Draft, DraftVersion, Job
from verdictum.services import drafting


@pytest.fixture
def world(db):
    return setup_drafting(db)


@pytest.fixture
def owner_client(world, make_client):
    client = make_client()
    login(client, world.owner)
    return client


def _assert_grounded(db, content: dict[str, Any]) -> None:
    """Every source is verified against the real chunk text it points to; flags follow spec §8."""
    for sec, paragraph in all_paragraphs(content):
        assert paragraph["id"].startswith("p-") and len(paragraph["id"]) == 10
        if sec["kind"] == "fixed":
            assert paragraph["support"] == "no_source" and paragraph["sources"] == []
        for source in paragraph["sources"]:
            assert source["verified"] is True, source
            chunk = db.get(Chunk, uuid.UUID(source["chunk_id"]))
            assert chunk is not None
            assert match_score(source["quote"], chunk.text)[0]
            assert source["filename"] and source["label"]
        if has_missing_marker(paragraph["text"]):
            assert paragraph["needs_review"] is True and paragraph["review_note"]
        expected_support = "supported" if paragraph["sources"] else "no_source"
        assert paragraph["support"] == expected_support


def _assert_review_counts(content: dict[str, Any]) -> None:
    review = content["review"]
    pairs = all_paragraphs(content)
    assert review["paragraphs_total"] == len(pairs)
    assert review["supported"] + review["unverified"] + review["no_source"] + review["fixed"] == len(pairs)
    assert review["fixed"] == sum(1 for s, _ in pairs if s["kind"] == "fixed")
    assert review["needs_review"] == sum(1 for _, p in pairs if p["needs_review"])
    assert review["flagged"] == sum(1 for s, p in pairs if drafting.is_flagged(s["kind"], p))


def test_full_lifecycle(world, owner_client, make_client, app, db, monkeypatch):
    template = world.template("keresetlevel")
    ai_sections = [s for s in template.sections if s["kind"] == "ai"]

    # ---------------------------------------------------------------- create (editor)
    editor = make_client()
    login(editor, world.editor)
    response = editor.post(
        f"/api/cases/{world.case.id}/drafts",
        json={"template_id": str(template.id), "instructions": "Hangsúlyozd a beszámítás alaptalanságát."},
    )
    assert response.status_code == 202, response.text
    summary = response.json()
    assert summary["title"] == template.name
    assert summary["template"] == {"id": str(template.id), "name": template.name}
    assert summary["status"] == "draft" and summary["current_version_no"] == 0
    assert summary["generation_state"] == "running"
    assert summary["generation_progress"] == {"done": 0, "total": len(template.sections)}
    draft_id = summary["id"]

    job = db.scalar(select(Job).where(Job.kind == "draft.generate"))
    assert job is not None and job.case_id == world.case.id
    assert set(job.payload) == {"draft_id", "request_id"}  # ids only — no text in the queue

    # ---------------------------------------------------------------- generation job (progress per section)
    seen_progress: list[int] = []

    class RecordingProvider(DemoProvider):
        def generate_structured(self, **kwargs: Any):  # type: ignore[override]
            with app.state.session_factory() as other:
                stored = other.get(Draft, uuid.UUID(draft_id))
                seen_progress.append(stored.generation_progress["done"])
                assert stored.generation_state == "running"
            assert kwargs["purpose"] == "draft.generate"
            assert kwargs["effort"] == "high"
            return super().generate_structured(**kwargs)

    monkeypatch.setattr(drafting, "get_provider", lambda settings=None, **_: RecordingProvider())
    assert run_jobs(app) == 1
    # progress is committed after every section (fixed ones included), so another session sees it advance:
    # when the AI section at position i is written, the i sections before it are done.
    assert seen_progress == [i for i, s in enumerate(template.sections) if s["kind"] == "ai"]

    detail = owner_client.get(f"/api/drafts/{draft_id}").json()
    assert detail["generation_state"] == "idle" and detail["generation_error_code"] is None
    assert detail["generation_progress"] == {"done": len(template.sections), "total": len(template.sections)}
    assert detail["current_version_no"] == 1
    assert [v["version_no"] for v in detail["versions"]] == [1]
    v1 = detail["current"]
    assert v1["source"] == "ai_generate" and v1["feedback"] is None
    assert v1["created_by"]["id"] == str(world.editor.id)
    content = v1["content"]
    assert [s["key"] for s in content["sections"]] == [s["key"] for s in template.sections]
    assert {s["kind"] for s in content["sections"]} == {"ai", "fixed"}
    _assert_grounded(db, content)
    _assert_review_counts(content)
    assert content["review"]["supported"] >= 15
    assert "az eljáró bíróság megnevezése" in content["missing_information"]
    assert "az eljárási illeték összege" in content["missing_information"]
    assert content["context"] == {
        "included_passages": 108,
        "total_passages": 108,
        "truncated": False,
        "excluded_duplicates": 0,
    }
    assert content["generation"]["prompt_version"].startswith("draft_section@")
    assert content["generation"]["template_version"] == 1
    assert "43 116 500 Ft" in section_text(content, "kereseti_kerelem")
    assert "01-09-987654" in section_text(content, "felek")

    usage = db.scalars(select(AIUsage).where(AIUsage.purpose == "draft.generate")).all()
    assert len(usage) == len(ai_sections)
    assert all(
        u.status == "ok" and u.case_id == world.case.id and u.user_id == world.editor.id for u in usage
    )
    version_row = db.scalar(select(DraftVersion).where(DraftVersion.draft_id == uuid.UUID(draft_id)))
    assert sorted(version_row.ai_usage_ids) == sorted(str(u.id) for u in usage)
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "draft.created")).details == {
        "template_id": str(template.id),
        "template_version": 1,
        "has_instructions": True,
        "batch": False,  # batch drafting (FU-8) is off by default
    }

    # ---------------------------------------------------------------- manual edit → v2
    court = section(content, "birosag")["paragraphs"][0]
    relief = section(content, "kereseti_kerelem")["paragraphs"][0]
    legal = section(content, "jogi_indokolas")["paragraphs"]
    removed = legal[-1]
    edited_relief = relief["text"] + " Kérem továbbá [[HIÁNYZÓ: a végrehajthatóság]] kimondását."
    response = editor.post(
        f"/api/drafts/{draft_id}/versions",
        json={
            "base_version_no": 1,
            "sections": [
                {
                    "key": "birosag",
                    "paragraphs": [{"id": court["id"], "text": "Fővárosi Törvényszék részére"}],
                },
                {"key": "kereseti_kerelem", "paragraphs": [{"id": relief["id"], "text": edited_relief}]},
                {"key": "jogi_indokolas", "paragraphs": [{"id": removed["id"], "text": "  "}]},
            ],
        },
    )
    assert response.status_code == 201, response.text
    v2 = response.json()
    assert v2["version_no"] == 2 and v2["source"] == "manual_edit"
    assert v2["created_by"]["id"] == str(world.editor.id)
    c2 = v2["content"]
    new_court = section(c2, "birosag")["paragraphs"][0]
    assert new_court["id"] == court["id"] and new_court["edited"] is True
    assert new_court["text"] == "Fővárosi Törvényszék részére"
    assert new_court["sources"] == court["sources"]  # sources are kept
    assert new_court["needs_review"] is True  # the AI's jurisdiction note still asks for review
    new_relief = section(c2, "kereseti_kerelem")["paragraphs"][0]
    assert new_relief["needs_review"] is True and new_relief["edited"] is True  # marker re-flags
    assert "a végrehajthatóság" in c2["missing_information"]
    assert "az eljáró bíróság megnevezése" not in c2["missing_information"]
    assert [p["id"] for p in section(c2, "jogi_indokolas")["paragraphs"]] == [p["id"] for p in legal[:-1]]
    _assert_review_counts(c2)
    untouched = section(content, "tenyek")
    assert section(c2, "tenyek") == untouched

    # ---------------------------------------------------------------- revise targeted section → v3
    reviser = make_client()
    login(reviser, world.owner)
    feedback = "Egészítsd ki a pótmunka írásbeli megrendelésének hiányával."
    response = reviser.post(
        f"/api/drafts/{draft_id}/revise", json={"feedback": feedback, "section_keys": ["tenyek"]}
    )
    assert response.status_code == 202, response.text
    assert response.json()["generation_state"] == "running"
    assert response.json()["generation_progress"] == {"done": 0, "total": 1}
    revise_job = db.scalar(select(Job).where(Job.kind == "draft.revise"))
    assert set(revise_job.payload) == {"draft_id", "request_id"}

    monkeypatch.setattr(drafting, "get_provider", lambda settings=None, **_: DemoProvider())
    assert run_jobs(app) == 1
    detail = owner_client.get(f"/api/drafts/{draft_id}").json()
    assert detail["generation_state"] == "idle" and detail["current_version_no"] == 3
    assert [v["version_no"] for v in detail["versions"]] == [3, 2, 1]
    v3 = detail["current"]
    assert v3["source"] == "ai_revise"
    assert v3["feedback"] == feedback
    assert v3["created_by"]["id"] == str(world.owner.id)
    c3 = v3["content"]
    for key in [s["key"] for s in c2["sections"] if s["key"] != "tenyek"]:
        assert section(c3, key) == section(c2, key)  # untouched sections copied verbatim
    old_paragraphs = section(c2, "tenyek")["paragraphs"]
    new_paragraphs = section(c3, "tenyek")["paragraphs"]
    assert new_paragraphs[: len(old_paragraphs)] == old_paragraphs  # unchanged paragraphs keep id + sources
    added = new_paragraphs[len(old_paragraphs) :]
    assert len(added) == 1 and added[0]["needs_review"] is True
    assert "pótmunk" in added[0]["text"].lower() or "írásbeli" in added[0]["text"].lower()
    _assert_grounded(db, c3)
    _assert_review_counts(c3)
    assert c3["generation"]["revise_prompt_version"].startswith("draft_revise@")
    revise_usage = db.scalars(select(AIUsage).where(AIUsage.purpose == "draft.revise")).all()
    assert len(revise_usage) == 1 and revise_usage[0].user_id == world.owner.id
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "draft.revised"))
    assert event.details == {
        "base_version_no": 2,
        "section_keys": ["tenyek"],
        "feedback_length": len(feedback),
    }

    # ---------------------------------------------------------------- export v3
    response = editor.get(f"/api/drafts/{draft_id}/versions/3/export.docx")
    assert response.status_code == 200
    assert response.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    disposition = response.headers["content-disposition"]
    assert disposition.startswith(
        'attachment; filename="Keresetlevel_vallalkozoi_dij_megfizetese_irant_v3.docx"'
    )
    assert "filename*=UTF-8''Keresetlev%C3%A9l%20v%C3%A1llalkoz%C3%B3i" in disposition
    assert response.headers["cache-control"] == "no-store"
    document = load_docx(io.BytesIO(response.content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "MI által támogatott tervezet – ügyvédi felülvizsgálat szükséges" in text
    assert "Fővárosi Törvényszék részére" in text
    assert len(list(document.comments)) == c3["review"]["flagged"]
    exported = db.scalar(select(AuditEvent).where(AuditEvent.action == "draft.exported"))
    assert exported.details["version_no"] == 3 and exported.actor_user_id == world.editor.id

    # older versions stay readable and exportable
    assert owner_client.get(f"/api/drafts/{draft_id}/versions/1").json()["content"] == content
    assert owner_client.get(f"/api/drafts/{draft_id}/versions/1/export.docx").status_code == 200
    listing = owner_client.get(f"/api/cases/{world.case.id}/drafts").json()
    assert [d["id"] for d in listing] == [draft_id] and listing[0]["current_version_no"] == 3


def test_payment_demand_from_sample_case(world, owner_client, app, db):
    template = world.template("fizetesi_felszolitas")
    response = owner_client.post(
        f"/api/cases/{world.case.id}/drafts",
        json={"template_id": str(template.id), "title": "Felszólítás II."},
    )
    assert response.status_code == 202
    run_jobs(app)
    detail = owner_client.get(f"/api/drafts/{response.json()['id']}").json()
    assert detail["title"] == "Felszólítás II."
    content = detail["current"]["content"]
    _assert_grounded(db, content)
    _assert_review_counts(content)
    header = section_text(content, "fejlec")
    assert header.startswith(world.firm.name) and "KT/2026/0412" in header
    assert "EM-2026/0147" in section_text(content, "targy")
    demand = section_text(content, "felszolitas")
    assert "43 116 500 Ft" in demand and "2026. augusztus 15. napjától" in demand
    assert "Ptk. 6:155. §" in demand and "19900017-20045617-00000000" in demand
    assert "3 395 000 Ft" in section_text(content, "kifogasok")
    for _, paragraph in all_paragraphs(content):
        assert "[S" not in paragraph["text"]  # refs never leak into the document text
