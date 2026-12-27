"""Security boundaries with synthetic secrets, identity claims and temporary databases."""

import logging
import sqlite3
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.core.security import Event, operator_metrics
from app.core.usage import Counters, LimitReached, SessionBudget
from app.models.schemas import ChatMessage, ChatRequest
from app.services.sarvam_client import SarvamClient, SarvamError
from tests.fakes import MockSarvam

_ISSUER = "https://sso.example/tenant"
_SUBJECT = "operator-example"
_VALID: dict[str, object] = {
    "is_logged_in": True,
    "iss": _ISSUER,
    "sub": _SUBJECT,
    "amr": ["pwd", "mfa"],
    "auth_time": 1000,
    "exp": 4000,
}
_KEY = SecretStr("synthetic-only-usage-database-secret")


@pytest.mark.parametrize(
    "changes",
    [
        {"is_logged_in": False},
        {"iss": "https://another.example"},
        {"sub": "another-operator", "email_verified": True},
        {"amr": "mfa"},
        {"amr": ["pwd"]},
        {"amr": None},
        {"exp": 1100},
        {"auth_time": 1101},
        {"auth_time": 200},
        {"auth_time": "1000"},
        {"exp": None},
        {"auth_time": True},
    ],
)
def test_reject_untrusted_or_stale_identity(
    changes: dict[str, object], caplog: pytest.LogCaptureFixture
) -> None:
    settings = Settings(admin_issuer=_ISSUER, admin_subject=_SUBJECT)
    assert operator_metrics(settings, {**_VALID, **changes}, now=1100) is None
    assert "access_denied" in caplog.text
    assert _SUBJECT not in caplog.text and _ISSUER not in caplog.text


def test_no_default_admin_or_persistent_grant() -> None:
    assert operator_metrics(Settings(), _VALID, now=1100) is None
    settings = Settings(admin_issuer=_ISSUER, admin_subject=_SUBJECT)
    allowed = operator_metrics(settings, _VALID, now=1899)
    assert allowed and allowed["access_granted"] >= 1
    assert set(allowed) == {e.value for e in Event}
    assert operator_metrics(settings, _VALID, now=1900) is None


def test_admin_configuration_requires_a_specific_issuer_and_subject() -> None:
    with pytest.raises(ValidationError):
        Settings(admin_issuer=_ISSUER)
    with pytest.raises(ValidationError):
        Settings(admin_subject=_SUBJECT, admin_issuer="http://example.org")
    with pytest.raises(ValidationError):
        Settings(admin_subject="   ", admin_issuer=_ISSUER)


async def test_mounted_key_rotation_removal_and_no_environment_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, api: MockSarvam
) -> None:
    monkeypatch.setenv("SARVAM_API_KEY_LLM", "stale-env-credential")
    monkeypatch.setenv("KAVACH_SECRETS_DIR", str(tmp_path))
    path = tmp_path / "SARVAM_API_KEY_LLM"
    request = ChatRequest(messages=[ChatMessage(role="user", content="Example")])
    for version in ("first", "replacement"):
        key = "mock-secret-" + version
        path.write_text(key + "\n")
        settings = Settings()
        assert key not in str(settings.model_dump()) + repr(settings)
        api.respond({}, 403)
        async with SarvamClient(settings, transport=api) as client:
            with pytest.raises(SarvamError):
                await client.chat(request)
        assert api.requests[-1].headers["api-subscription-key"] == key
    path.unlink()
    assert Settings().sarvam_api_key_llm is None
    async with SarvamClient(Settings(), transport=api) as client:
        with pytest.raises(SarvamError):
            await client.chat(request)
    assert len(api.requests) == 2


def test_invalid_mount_does_not_expose_secret(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        Settings(kavach_secrets_dir=tmp_path / "absent")
    (tmp_path / "SARVAM_API_KEY_LLM").write_text("invalid secret")
    with pytest.raises(ValidationError) as error:
        Settings(kavach_secrets_dir=tmp_path)
    assert "invalid secret" not in str(error.value)


def test_reject_reused_and_too_short_database_keys() -> None:
    with pytest.raises(ValidationError):
        Settings(sarvam_api_key_voice=_KEY, usage_db_key=_KEY)
    with pytest.raises(ValidationError):
        Settings(usage_db_key=SecretStr("short"))


def test_encrypted_store_preserves_counters_and_fails_closed_on_wrong_key(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "service.sqlite3"
    settings = Settings(app_env="production", usage_db=path, usage_db_key=_KEY)
    budget = SessionBudget(settings)
    budget.authorize(billable=True)
    for _ in range(3):
        budget.counters.record("south", "upi_collect")
    reopened = SessionBudget(settings).counters
    assert reopened.spent() == 1
    assert reopened.regional() == {("south", "upi_collect"): 3}
    encrypted = path.read_bytes()
    assert b"SQLite format 3" not in encrypted and b"upi_collect" not in encrypted
    assert path.stat().st_mode & 0o077 == 0
    with sqlite3.connect(path) as db, pytest.raises(sqlite3.DatabaseError):
        db.execute("SELECT * FROM credits").fetchone()
    wrong = Counters(path, key=SecretStr("a-different-synthetic-credential-here"))
    with pytest.raises(LimitReached, match="storage"):
        wrong.charge(500)
    assert path.read_bytes() == encrypted and reopened.spent() == 1
    assert "storage_unavailable" in caplog.text
    assert _KEY.get_secret_value() not in caplog.text + repr(settings) + settings.model_dump_json()


@pytest.mark.parametrize("environment", ["production", "staging"])
async def test_missing_encryption_key_blocks_live_http_and_contributions(
    environment: str, api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    settings = Settings.model_validate({"app_env": environment, "sarvam_api_key_llm": "fake-key"})
    budget = SessionBudget(settings)
    async with SarvamClient(settings, transport=api, budget=budget) as client:
        with pytest.raises(LimitReached, match="storage"):
            await client.chat(ChatRequest(messages=[ChatMessage(role="user", content="hello")]))
    with pytest.raises(LimitReached, match="storage"):
        budget.counters.record("east", "digital_arrest")
    assert not api.requests and not settings.usage_db.exists()
    assert "storage_unavailable" in caplog.text and "hello" not in caplog.text


def test_never_overwrite_existing_plaintext_counters(tmp_path: Path) -> None:
    path = tmp_path / "legacy.sqlite3"
    old = Counters(path)
    old.charge(5)
    original = path.read_bytes()
    with pytest.raises(LimitReached, match="storage"):
        Counters(path, key=_KEY).charge(5)
    assert original == path.read_bytes() and old.spent() == 1


def test_counter_migration_is_read_only_and_never_clobbers_a_file(tmp_path: Path) -> None:
    from app.encrypt_usage import encrypted_copy

    source = tmp_path / "original database.sqlite3"
    target = tmp_path / "protected.sqlite3"
    old = Counters(source)
    old.charge(10)
    for _ in range(3):
        old.record("east", "job_scam")
    before = source.read_bytes()
    settings = Settings(usage_db=source, usage_db_key=_KEY)
    encrypted_copy(settings, target)
    with pytest.raises(FileExistsError):
        encrypted_copy(settings, target)
    with pytest.raises(FileExistsError):
        encrypted_copy(settings, source)
    assert source.read_bytes() == before
    assert b"job_scam" not in target.read_bytes()
    new = Counters(target, key=_KEY)
    assert new.spent() == old.spent() and new.regional() == old.regional()
    bad = tmp_path / "wrong.sqlite3"
    bad.write_bytes(b"something else")
    with pytest.raises(Exception, match="file is not a database"):
        encrypted_copy(Settings(usage_db=bad, usage_db_key=_KEY), tmp_path / "unused")
    assert not (tmp_path / "unused").exists()


def test_revoking_storage_secret_does_not_reset_rolling_limit() -> None:
    protected = Settings(app_env="production", usage_db_key=_KEY, requests_per_minute=1)
    budget = SessionBudget(protected)
    budget.authorize(billable=True)
    budget.configure(Settings(app_env="production", requests_per_minute=1))
    with pytest.raises(LimitReached, match="minute"):
        budget.authorize(billable=True)
    with pytest.raises(LimitReached, match="storage"):
        budget.counters.spent()
    budget.configure(protected)
    assert budget.counters.spent() == 1
