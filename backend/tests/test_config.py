"""Settings parsing, key derivation and production startup checks."""

from __future__ import annotations

import base64
import os
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from pydantic import AliasChoices, ValidationError

from verdictum.ai import model_choice
from verdictum.config import DEV_MASTER_KEY, Settings, get_settings, override_settings
from verdictum.languages import tesseract_languages_for
from verdictum.main import StartupConfigurationError, create_app
from verdictum.services.ingestion.ocr import PageOcr, resolve_ocr_cross_check, resolve_ocr_languages


def _strong_key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


def _production_values(**overrides):
    values = {
        "env": "production",
        "database_url": "postgresql+psycopg://verdictum:pw@127.0.0.1:1/verdictum",
        "master_key": _strong_key(),
        "cookie_secure": True,
        "allowed_origins": ["https://verdictum.example.hu"],
        "public_url": "https://verdictum.example.hu",
    }
    values.update(overrides)
    return values


def test_defaults_are_development_with_dev_key():
    s = Settings(_env_file=None)
    assert s.env == "development"
    assert s.uses_dev_master_key
    assert s.is_sqlite
    assert not s.is_production
    assert s.max_upload_bytes == 25 * 1024 * 1024


def test_default_ocr_allow_list_keeps_hungarian_ocr_unchanged(monkeypatch):
    """The default allow-list holds all four models, but each document is OCR'd only with the models of its
    content language: a Hungarian document (and a bare PageOcr) still gets exactly hun+eng, an English one
    eng, so Hungarian scans are never read with the Devanagari models."""
    monkeypatch.delenv("VERDICTUM_OCR_LANGUAGES", raising=False)
    s = Settings(_env_file=None)
    assert s.ocr_languages == "hun+eng+hin+mar"
    assert PageOcr(s).languages == tesseract_languages_for(s.ocr_languages, "hu") == "hun+eng"
    assert resolve_ocr_languages(s, "hu") == "hun+eng"
    assert resolve_ocr_languages(s, "en") == "eng"
    assert resolve_ocr_languages(s, "hi") == "hin+eng"
    assert resolve_ocr_languages(s, "mr") == "mar+eng"


def test_ocr_cross_check_is_on_by_default_for_marathi_only(monkeypatch):
    """VERDICTUM_OCR_CROSS_CHECK: Marathi scans get a second reading (mar_best+eng); Hungarian OCR stays."""
    monkeypatch.delenv("VERDICTUM_OCR_CROSS_CHECK", raising=False)
    monkeypatch.delenv("VERDICTUM_OCR_LANGUAGES", raising=False)
    s = Settings(_env_file=None, ocr_engine="tesseract")
    assert s.ocr_cross_check is True
    assert resolve_ocr_cross_check(s, "mr") is not None
    assert resolve_ocr_cross_check(s, "mr").languages == "mar_best+eng"  # type: ignore[union-attr]
    assert [resolve_ocr_cross_check(s, code) for code in ("hu", "en", "hi")] == [None, None, None]
    assert PageOcr(s).cross_check is None  # a bare PageOcr (Hungarian) never reads twice
    monkeypatch.setenv("VERDICTUM_OCR_CROSS_CHECK", "false")
    off = Settings(_env_file=None, ocr_engine="tesseract")
    assert off.ocr_cross_check is False
    assert resolve_ocr_cross_check(off, "mr") is None


_EFFORT_ENV = {
    "ai_effort_analysis": "VERDICTUM_AI_EFFORT_ANALYSIS",
    "ai_effort_draft": "VERDICTUM_AI_EFFORT_DRAFT",
    "ai_effort_revise": "VERDICTUM_AI_EFFORT_REVISE",
    "ai_effort_qa": "VERDICTUM_AI_EFFORT_QA",
    "ai_effort_ocr": "VERDICTUM_AI_EFFORT_OCR",
}


def test_effort_defaults_keep_todays_behaviour(monkeypatch):
    """Revision keeps the draft default (high) and vision OCR the former fixed value (low)."""
    for name in _EFFORT_ENV.values():
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None)
    assert {field: getattr(s, field) for field in _EFFORT_ENV} == {
        "ai_effort_analysis": "high",
        "ai_effort_draft": "high",
        "ai_effort_revise": "high",
        "ai_effort_qa": "medium",
        "ai_effort_ocr": "low",
    }


@pytest.mark.parametrize("field", sorted(_EFFORT_ENV))
def test_each_effort_is_set_by_its_own_variable(monkeypatch, field):
    for name in _EFFORT_ENV.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(_EFFORT_ENV[field], "xhigh")
    s = Settings(_env_file=None)
    assert getattr(s, field) == "xhigh"
    assert [other for other in _EFFORT_ENV if getattr(s, other) == "xhigh"] == [field]


@pytest.mark.parametrize("name", ["VERDICTUM_AI_EFFORT_REVISE", "VERDICTUM_AI_EFFORT_OCR"])
def test_invalid_effort_is_rejected(monkeypatch, name):
    monkeypatch.setenv(name, "extreme")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


_MODEL_ENV = {
    "analysis": "VERDICTUM_AI_MODEL_ANALYSIS",
    "draft": "VERDICTUM_AI_MODEL_DRAFT",
    "revise": "VERDICTUM_AI_MODEL_REVISE",
    "qa": "VERDICTUM_AI_MODEL_QA",
    "ocr": "VERDICTUM_AI_MODEL_OCR",
}


def test_model_per_feature_defaults_to_the_anthropic_model(monkeypatch):
    for name in [*_MODEL_ENV.values(), *_EFFORT_ENV.values(), "VERDICTUM_ANTHROPIC_MODEL"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VERDICTUM_ANTHROPIC_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("VERDICTUM_AI_MODEL_QA", "")  # docker-compose passes an unset variable as ""
    monkeypatch.setenv("VERDICTUM_AI_MODEL_OCR", "claude-haiku-5-5")
    s = Settings(_env_file=None)
    assert {feature: model_choice.deployment_default(s, feature).model for feature in _MODEL_ENV} == {
        "analysis": "claude-sonnet-5-5",
        "draft": "claude-sonnet-5-5",
        "revise": "claude-sonnet-5-5",
        "qa": "claude-sonnet-5-5",
        "ocr": "claude-haiku-5-5",
    }
    assert model_choice.deployment_default(s, "ocr").effort == "low"
    assert model_choice.deployment_default(s, "qa").effort == "medium"


_CAP_ENV = {feature: f"VERDICTUM_AI_MAX_OUTPUT_TOKENS_{feature.upper()}" for feature in _MODEL_ENV}


def test_output_cap_per_feature_defaults(monkeypatch):
    """FU-4: analysis gets 32,000 output tokens by default; every other feature the global 16,000."""
    for name in [*_CAP_ENV.values(), "VERDICTUM_AI_MAX_OUTPUT_TOKENS"]:
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None)
    assert s.ai_max_output_tokens == 16_000 and s.ai_max_output_tokens_analysis == 32_000
    assert {feature: model_choice.max_output_tokens(s, feature) for feature in _CAP_ENV} == {
        "analysis": 32_000,
        "draft": 16_000,
        "revise": 16_000,
        "qa": 16_000,
        "ocr": 16_000,
    }


def test_output_cap_per_feature_from_the_environment(monkeypatch):
    for name in _CAP_ENV.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VERDICTUM_AI_MAX_OUTPUT_TOKENS", "12000")
    monkeypatch.setenv("VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS", "")  # empty: the global cap
    monkeypatch.setenv("VERDICTUM_AI_MAX_OUTPUT_TOKENS_DRAFT", "40000")
    monkeypatch.setenv("VERDICTUM_AI_MAX_OUTPUT_TOKENS_QA", " ")
    s = Settings(_env_file=None)
    assert {feature: model_choice.max_output_tokens(s, feature) for feature in _CAP_ENV} == {
        "analysis": 12_000,
        "draft": 40_000,
        "revise": 12_000,
        "qa": 12_000,
        "ocr": 12_000,
    }


@pytest.mark.parametrize("value", ["255", "0", "-1", "lots"])
def test_invalid_output_cap_per_feature_is_rejected(monkeypatch, value):
    monkeypatch.setenv("VERDICTUM_AI_MAX_OUTPUT_TOKENS_REVISE", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_compose_passes_the_output_caps_with_their_defaults():
    env = _compose_env()
    # No colon for analysis: unset gives 32000, an empty value reaches the app and means the global cap.
    analysis = "VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS"
    assert env[analysis] == f"${{{analysis}-32000}}"
    for feature in ("draft", "revise", "qa", "ocr"):
        name = _CAP_ENV[feature]
        assert env[name] == f"${{{name}:-}}"


def test_env_parsing_of_origins_and_flags(monkeypatch):
    monkeypatch.setenv("VERDICTUM_ALLOWED_ORIGINS", "https://A.example.hu/, https://b.example.hu:8443 ,")
    monkeypatch.setenv("VERDICTUM_COOKIE_SECURE", "true")
    monkeypatch.setenv("VERDICTUM_LOG_LEVEL", "debug")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    s = Settings(_env_file=None)
    assert s.allowed_origins == ["https://a.example.hu", "https://b.example.hu:8443"]
    assert s.cookie_secure is True
    assert s.log_level == "DEBUG"
    assert s.anthropic_api_key is not None
    assert "sk-test" not in repr(s)  # secrets never appear in reprs


def test_rupee_rate_default_and_env(monkeypatch):
    monkeypatch.delenv("VERDICTUM_USD_INR_RATE", raising=False)
    assert Settings(_env_file=None).usd_inr_rate == Decimal("95.95")
    monkeypatch.setenv("VERDICTUM_USD_INR_RATE", "88.1234")
    assert Settings(_env_file=None).usd_inr_rate == Decimal("88.1234")


def _compose_env() -> dict[str, str]:
    compose_file = Path(__file__).resolve().parents[2] / "docker-compose.yml"
    env: dict[str, str] = yaml.safe_load(compose_file.read_text(encoding="utf-8"))["x-verdictum-env"]
    return env


def test_compose_passes_every_setting_to_the_containers():
    # Compose passes only the variables of x-verdictum-env, so a setting missing there ignores .env (OB-4).
    passed = set(_compose_env())
    missing = []
    for name, field in Settings.model_fields.items():
        alias = field.validation_alias
        names = set(alias.choices) if isinstance(alias, AliasChoices) else {f"VERDICTUM_{name.upper()}"}
        if not names & passed:
            missing.append(name)
    assert missing == []


def test_compose_passes_the_rupee_rate_with_its_default():
    assert _compose_env()["VERDICTUM_USD_INR_RATE"] == "${VERDICTUM_USD_INR_RATE:-95.95}"


def test_batch_drafting_settings_default_and_env(monkeypatch):
    """FU-8: firms may switch batch drafting on by default; a waiting draft checks its batch every minute."""
    s = Settings(_env_file=None)
    assert (s.ai_batch_enabled, s.ai_batch_poll_seconds) == (True, 60)
    monkeypatch.setenv("VERDICTUM_AI_BATCH_ENABLED", "false")
    monkeypatch.setenv("VERDICTUM_AI_BATCH_POLL_SECONDS", "300")
    s = Settings(_env_file=None)
    assert (s.ai_batch_enabled, s.ai_batch_poll_seconds) == (False, 300)
    env = _compose_env()
    assert env["VERDICTUM_AI_BATCH_ENABLED"] == "${VERDICTUM_AI_BATCH_ENABLED:-true}"
    assert env["VERDICTUM_AI_BATCH_POLL_SECONDS"] == "${VERDICTUM_AI_BATCH_POLL_SECONDS:-60}"


def test_hearing_reminder_settings_default_and_env(monkeypatch):
    """Hearing reminders (India): on by default (they need e-mail), queued from 18:00 local time the evening
    before and from 08:00 on the morning of the day (FU-51)."""
    s = Settings(_env_file=None)
    assert (s.hearing_reminders_enabled, s.hearing_reminder_hour, s.hearing_morning_reminder_hour) == (
        True,
        18,
        8,
    )
    monkeypatch.setenv("VERDICTUM_HEARING_REMINDERS_ENABLED", "false")
    monkeypatch.setenv("VERDICTUM_HEARING_REMINDER_HOUR", "7")
    monkeypatch.setenv("VERDICTUM_HEARING_MORNING_REMINDER_HOUR", "6")
    s = Settings(_env_file=None)
    assert (s.hearing_reminders_enabled, s.hearing_reminder_hour, s.hearing_morning_reminder_hour) == (
        False,
        7,
        6,
    )
    env = _compose_env()
    assert env["VERDICTUM_HEARING_REMINDERS_ENABLED"] == "${VERDICTUM_HEARING_REMINDERS_ENABLED:-true}"
    assert env["VERDICTUM_HEARING_REMINDER_HOUR"] == "${VERDICTUM_HEARING_REMINDER_HOUR:-18}"
    assert env["VERDICTUM_HEARING_MORNING_REMINDER_HOUR"] == "${VERDICTUM_HEARING_MORNING_REMINDER_HOUR:-8}"


@pytest.mark.parametrize("hour", ["-1", "24", "6pm"])
@pytest.mark.parametrize(
    "name", ["VERDICTUM_HEARING_REMINDER_HOUR", "VERDICTUM_HEARING_MORNING_REMINDER_HOUR"]
)
def test_invalid_hearing_reminder_hour_is_rejected(monkeypatch, name, hour):
    monkeypatch.setenv(name, hour)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("seconds", ["4", "0", "-1", "3601", "soon"])
def test_invalid_batch_poll_interval_is_rejected(monkeypatch, seconds):
    monkeypatch.setenv("VERDICTUM_AI_BATCH_POLL_SECONDS", seconds)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("rate", ["0", "-1", "abc", "1000.01", "88.12345"])
def test_invalid_rupee_rate_is_rejected(monkeypatch, rate):
    monkeypatch.setenv("VERDICTUM_USD_INR_RATE", rate)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("origin", ["ftp://x.hu", "https://x.hu/path", "x.hu", "https://x.hu?q=1"])
def test_invalid_origins_are_rejected(origin):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, allowed_origins=[origin])


def test_master_key_must_be_base64():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, master_key="not base64 !!!")


def test_derived_keys_are_deterministic_and_purpose_separated():
    key = _strong_key()
    a = Settings(_env_file=None, master_key=key)
    b = Settings(_env_file=None, master_key=key)
    assert a.derived_key("csrf") == b.derived_key("csrf")
    assert len(a.derived_key("csrf")) == 32
    purposes = ["csrf", "file-encryption", "mfa-secrets", "tokens"]
    assert len({a.derived_key(p) for p in purposes}) == 4
    assert a.derived_key("csrf") != Settings(_env_file=None, master_key=_strong_key()).derived_key("csrf")
    with pytest.raises(ValueError):
        a.derived_key("Bad Purpose")


def test_previous_master_keys_parsing():
    old = _strong_key()
    s = Settings(_env_file=None, master_key=_strong_key(), master_key_id=3, previous_master_keys=f"1:{old}")
    assert set(s.master_keys()) == {1, 3}
    assert set(s.derived_keys("file-encryption")) == {1, 3}
    with pytest.raises(KeyError):
        s.derived_key("csrf", key_id=9)
    broken = Settings(_env_file=None, previous_master_keys="garbage")
    with pytest.raises(ValueError):
        broken.master_keys()


def test_production_problems_for_insecure_defaults():
    s = Settings(_env_file=None, env="production", allowed_origins=[])
    problems = " | ".join(s.production_problems())
    assert "development key" in problems
    assert "COOKIE_SECURE" in problems
    assert "SQLite" in problems
    assert "ALLOWED_ORIGINS" in problems
    assert "PUBLIC_URL" in problems


def test_short_master_key_is_a_production_problem():
    s = Settings(_env_file=None, **_production_values(master_key=base64.b64encode(b"x" * 16).decode()))
    assert any("at least 32 bytes" in p for p in s.production_problems())


def test_http_origins_are_a_production_problem():
    s = Settings(_env_file=None, **_production_values(allowed_origins=["http://verdictum.example.hu"]))
    assert any("https" in p for p in s.production_problems())


_SMTP_ENV = (
    "VERDICTUM_SMTP_HOST",
    "VERDICTUM_SMTP_PORT",
    "VERDICTUM_SMTP_SECURITY",
    "VERDICTUM_SMTP_USERNAME",
    "VERDICTUM_SMTP_PASSWORD",
    "VERDICTUM_SMTP_FROM",
    "VERDICTUM_SMTP_TIMEOUT_SECONDS",
)


def test_email_is_off_by_default(monkeypatch):
    for name in _SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None)
    assert s.mail_enabled is False
    assert (s.smtp_host, s.smtp_port, s.smtp_security, s.smtp_username, s.smtp_password, s.smtp_from) == (
        "",
        587,
        "starttls",
        "",
        None,
        "",
    )
    assert s.smtp_timeout_seconds == 10.0


def test_smtp_settings_from_the_environment(monkeypatch):
    monkeypatch.setenv("VERDICTUM_SMTP_HOST", " smtp.example.hu ")
    monkeypatch.setenv("VERDICTUM_SMTP_PORT", "465")
    monkeypatch.setenv("VERDICTUM_SMTP_SECURITY", "tls")
    monkeypatch.setenv("VERDICTUM_SMTP_USERNAME", "verdictum")
    monkeypatch.setenv("VERDICTUM_SMTP_PASSWORD", "smtp-Secret-not-real")
    monkeypatch.setenv("VERDICTUM_SMTP_FROM", "Verdictum <noreply@example.hu>")
    monkeypatch.setenv("VERDICTUM_SMTP_TIMEOUT_SECONDS", "5")
    s = Settings(_env_file=None)
    assert s.mail_enabled is True
    assert (s.smtp_host, s.smtp_port, s.smtp_security, s.smtp_timeout_seconds) == (
        "smtp.example.hu",
        465,
        "tls",
        5,
    )
    assert s.smtp_password is not None and s.smtp_password.get_secret_value() == "smtp-Secret-not-real"
    assert "smtp-Secret" not in repr(s)  # the password never appears in reprs


def test_an_empty_smtp_password_from_compose_means_none(monkeypatch):
    monkeypatch.setenv("VERDICTUM_SMTP_HOST", "relay.internal")
    monkeypatch.setenv("VERDICTUM_SMTP_FROM", "noreply@example.hu")
    monkeypatch.setenv("VERDICTUM_SMTP_USERNAME", "")
    monkeypatch.setenv("VERDICTUM_SMTP_PASSWORD", "")  # ${VERDICTUM_SMTP_PASSWORD:-}
    s = Settings(_env_file=None)
    assert (s.smtp_username, s.smtp_password) == ("", None)


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"smtp_host": "smtp.example.hu"}, "VERDICTUM_SMTP_FROM is required"),
        ({"smtp_host": "smtp://smtp.example.hu", "smtp_from": "a@example.hu"}, "without scheme or path"),
        ({"smtp_host": "smtp example.hu", "smtp_from": "a@example.hu"}, "without scheme or path"),
        ({"smtp_from": "not an address"}, "must be an e-mail address"),
        ({"smtp_from": "Verdictum <noreply@localhost>"}, "must be an e-mail address"),
        ({"smtp_from": "a@example.hu\r\nBcc: x@example.hu"}, "must be an e-mail address"),
        ({"smtp_username": "verdictum"}, "must be set together"),
        ({"smtp_password": "only-a-password"}, "must be set together"),
        ({"smtp_security": "ssl"}, "smtp_security"),
        ({"smtp_port": 0}, "smtp_port"),
        ({"smtp_timeout_seconds": 0}, "smtp_timeout_seconds"),
        ({"smtp_timeout_seconds": 121}, "smtp_timeout_seconds"),
    ],
)
def test_invalid_smtp_settings_are_rejected(values, message):
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None, **values)
    assert message in str(info.value)
    assert "only-a-password" not in str(info.value)  # hide_input_in_errors


def test_smtp_password_in_clear_text_is_a_production_problem():
    smtp = {
        "smtp_host": "smtp.example.hu",
        "smtp_from": "noreply@example.hu",
        "smtp_username": "verdictum",
        "smtp_password": "smtp-Secret-not-real",
    }
    clear = Settings(_env_file=None, **_production_values(**smtp, smtp_security="none"))
    assert clear.production_problems() == [
        "VERDICTUM_SMTP_SECURITY=none would send the SMTP password unencrypted"
    ]
    assert Settings(_env_file=None, **_production_values(**smtp)).production_problems() == []
    # a relay without sign-in on the same host may use clear text
    relay = {"smtp_host": "relay.internal", "smtp_from": "noreply@example.hu", "smtp_security": "none"}
    assert Settings(_env_file=None, **_production_values(**relay)).production_problems() == []


def test_compose_takes_the_smtp_password_from_env_only():
    env = _compose_env()
    assert env["VERDICTUM_SMTP_HOST"] == "${VERDICTUM_SMTP_HOST:-}"  # e-mail off unless set in .env
    assert env["VERDICTUM_SMTP_PASSWORD"] == "${VERDICTUM_SMTP_PASSWORD:-}"


def test_create_app_refuses_unsafe_production_config():
    with pytest.raises(StartupConfigurationError) as excinfo:
        create_app(Settings(_env_file=None, env="production"))
    assert "development key" in str(excinfo.value)
    for field, value in [
        ("cookie_secure", False),
        ("database_url", "sqlite:///./x.db"),
        ("allowed_origins", []),
        ("master_key", DEV_MASTER_KEY),
    ]:
        with pytest.raises(StartupConfigurationError):
            create_app(Settings(_env_file=None, **_production_values(**{field: value})))


def test_production_app_starts_with_safe_config_and_hides_docs():
    from starlette.testclient import TestClient

    app = create_app(Settings(_env_file=None, **_production_values()))
    try:
        c = TestClient(app, base_url="https://verdictum.example.hu")
        assert c.get("/api/health").status_code == 200
        assert c.get("/api/docs").status_code == 404
        assert c.get("/api/openapi.json").status_code == 404
        assert "max-age=63072000" in c.get("/api/health").headers["strict-transport-security"]
        c.close()
    finally:
        app.state.engine.dispose()


def test_override_settings_controls_get_settings(settings):
    assert get_settings() is settings
    override_settings(None)
    assert get_settings() is not settings
