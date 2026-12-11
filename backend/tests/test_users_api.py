"""Directory, taxonomy and meta endpoints (all tenant scoped)."""

from __future__ import annotations

import uuid

import pytest

from tests.factories import login, make_firm, make_user
from verdictum import __version__
from verdictum.models import TaxonomyItem


def test_directory_lists_only_active_users_of_own_firm(client, db):
    firm = make_firm(db)
    other_firm = make_firm(db)
    me = make_user(db, firm, full_name="B Felhasználó", role="lawyer")
    make_user(db, firm, full_name="A Felhasználó", role="assistant")
    make_user(db, firm, full_name="C Inaktív", is_active=False)
    make_user(db, other_firm, full_name="Idegen Iroda Tagja")
    login(client, me)

    response = client.get("/api/users/directory")
    assert response.status_code == 200
    users = response.json()
    assert [u["full_name"] for u in users] == ["A Felhasználó", "B Felhasználó"]
    assert set(users[0]) == {"id", "full_name", "email", "role"}  # no hashes or MFA data


def test_directory_requires_auth(client):
    assert client.get("/api/users/directory").status_code == 401


def test_taxonomy_is_grouped_sorted_and_firm_scoped(client, db):
    firm = make_firm(db)
    other = make_firm(db, with_taxonomy=False)
    db.add(
        TaxonomyItem(
            id=uuid.uuid4(),
            firm_id=firm.id,
            kind="case_type",
            key="regi",
            label_hu="Régi",
            label_en="Old",
            sort_order=0,
            is_active=False,
        )
    )
    db.add(
        TaxonomyItem(
            id=uuid.uuid4(),
            firm_id=other.id,
            kind="case_type",
            key="idegen",
            label_hu="Idegen",
            label_en="Foreign",
            sort_order=0,
            is_active=True,
        )
    )
    db.commit()
    login(client, make_user(db, firm))

    body = client.get("/api/taxonomy").json()
    assert set(body) == {"case_types", "procedural_stages", "objectives", "inactive"}
    assert [t["key"] for t in body["case_types"]] == ["polgari", "munkajog"]
    # The deactivated item is listed apart, with its labels, so that an existing case or template
    # that keeps its key can show "Old" instead of the key; the other firm's items never appear.
    assert body["inactive"] == {
        "case_types": [
            {"key": "regi", "label_hu": "Régi", "label_en": "Old", "label_hi": None, "label_mr": None}
        ],
        "procedural_stages": [],
        "objectives": [],
    }
    assert body["procedural_stages"][0] == {
        "key": "peren_kivuli",
        "label_hu": "Peren kívüli szakasz",
        "label_en": "Pre-litigation",
        "label_hi": None,
        "label_mr": None,
    }
    assert [t["key"] for t in body["objectives"]] == ["fizetesi_felszolitas", "keresetlevel"]


def test_taxonomy_of_an_india_firm_has_hindi_and_marathi_labels(client, db):
    firm = make_firm(db, legal_profile="in")
    login(client, make_user(db, firm, locale="hi"))
    body = client.get("/api/taxonomy").json()
    assert [t["key"] for t in body["case_types"]] == ["cheque_dishonour", "civil_recovery"]
    assert body["procedural_stages"][0] == {
        "key": "pre_litigation",
        "label_hu": "Pre-litigation / legal notice",  # the fallback label mirrors label_en
        "label_en": "Pre-litigation / legal notice",
        "label_hi": "मुकदमा-पूर्व",
        "label_mr": "दावापूर्व",
    }


def test_meta_in_demo_mode(client, db):
    login(client, make_user(db, make_firm(db)))
    assert client.get("/api/meta").json() == {
        "version": __version__,
        "llm_provider": "demo",
        "model": "demo",
        "demo_mode": True,
        "ocr_engine": "none",
        "max_upload_mb": 25,
        "ocr_content_languages": [],
        "ocr_vision_fallback": False,
        "usd_inr_rate": 95.95,
        "email_enabled": False,
        "pdf_export": False,
    }


def test_meta_says_whether_pdf_export_is_available(make_settings, tmp_path):
    """The draft editor disables its PDF items where no LibreOffice is installed."""
    program = tmp_path / "LibreOffice" / "soffice"
    program.parent.mkdir()
    program.write_bytes(b"")
    assert _meta(make_settings, libreoffice_path=str(program))["pdf_export"] is True
    assert _meta(make_settings)["pdf_export"] is False  # tests point at a program that does not exist


def test_meta_says_whether_email_is_on(make_settings):
    """The lawyer's notice of a batch draft promises an e-mail only where one is sent (FU-8)."""
    smtp = {"smtp_host": "smtp.example.test", "smtp_from": "Verdictum <noreply@verdictum.example.test>"}
    assert _meta(make_settings, **smtp)["email_enabled"] is True


def test_meta_reports_the_configured_rupee_rate(make_settings):
    assert _meta(make_settings, usd_inr_rate="83.5")["usd_inr_rate"] == 83.5


def _meta(make_settings, **overrides):
    from tests.conftest import ApiClient
    from tests.factories import make_firm as mf
    from tests.factories import make_user as mu
    from verdictum.main import create_app

    app = create_app(make_settings(**overrides))
    session = app.state.session_factory()
    c = ApiClient(app)
    try:
        login(c, mu(session, mf(session)))
        meta: dict = c.get("/api/meta").json()
        return meta
    finally:
        session.close()
        c.close()
        app.state.engine.dispose()


def test_meta_reports_configured_model(make_settings):
    meta = _meta(make_settings, llm_provider="anthropic", anthropic_model="claude-opus-5-5")
    assert meta["model"] == "claude-opus-5-5"
    assert meta["demo_mode"] is False
    assert meta["ocr_vision_fallback"] is False  # the deployment switch defaults to off


@pytest.mark.parametrize(
    ("allow_list", "expected"),
    [
        ("hun+eng", ["hu", "en"]),
        ("hun+eng+hin+mar", ["hu", "en", "hi", "mr"]),
        ("eng+mar", ["en", "mr"]),
        ("hun; rm -rf /", ["hu", "en"]),  # an invalid allow-list falls back to hun+eng
    ],
)
def test_meta_reports_the_ocr_content_languages(make_settings, allow_list, expected):
    meta = _meta(make_settings, ocr_engine="tesseract", ocr_languages=allow_list)
    assert meta["ocr_engine"] == "tesseract"
    assert meta["ocr_content_languages"] == expected


@pytest.mark.parametrize(
    ("provider", "switch", "expected"),
    [
        ("anthropic", True, True),
        ("anthropic", False, False),
        # The demo provider simulates vision OCR (FU-30), so its deployment switch is reported as set.
        ("demo", True, True),
        ("demo", False, False),
    ],
)
def test_meta_reports_the_vision_fallback(make_settings, provider, switch, expected):
    meta = _meta(make_settings, llm_provider=provider, ocr_vision_fallback=switch)
    assert meta["ocr_vision_fallback"] is expected


def test_meta_requires_auth(client):
    assert client.get("/api/meta").status_code == 401
