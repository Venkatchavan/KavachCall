"""Local operator enrolment, cross-session protection and Streamlit access tests."""

import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyotp
import pytest
from argon2 import PasswordHasher
from pydantic import SecretStr, ValidationError
from streamlit.testing.v1 import AppTest

from app import setup_operator
from app.config import Settings
from app.core.security import OperatorSession, authenticate_operator, operator_metrics
from app.core.usage import Counters, SessionBudget

_PASSWORD = "test-only uneventful sample passphrase"
_NOW = 1800000000
_UI = Path(__file__).resolve().parents[1] / "app" / "ui.py"


@pytest.fixture
def operator(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Keep the encrypted database and both factors local to this test."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("USAGE_DB_KEY", pyotp.random_base32())
    monkeypatch.setenv("ADMIN_TOTP_SECRET", pyotp.random_base32())
    hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hasher.hash(_PASSWORD))
    return Settings()


def _code(settings: Settings, now: int = _NOW) -> str:
    assert settings.admin_totp_secret
    return pyotp.TOTP(settings.admin_totp_secret.get_secret_value()).at(now)


def _login(settings: Settings, now: int = _NOW) -> OperatorSession | None:
    return authenticate_operator(
        settings, SessionBudget(settings).counters, _PASSWORD, _code(settings, now), now=now
    )


def test_reject_partial_weak_or_ambiguous_configuration(operator: Settings) -> None:
    for invalid in (
        {"admin_password_hash": None},
        {"admin_totp_secret": None},
        {"usage_db_key": None},
        {"admin_subject": "operator", "admin_issuer": "https://example.org"},
        {"admin_password_hash": _PASSWORD},
        {"admin_password_hash": PasswordHasher(time_cost=1).hash(_PASSWORD)},
        {"admin_totp_secret": "invalid"},
        {"admin_totp_secret": operator.usage_db_key},
    ):
        with pytest.raises(ValidationError) as error:
            Settings.model_validate(invalid)
        assert _PASSWORD not in str(error.value)


def test_require_both_factors_and_encrypted_store(
    operator: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    code = _code(operator)
    wrong = str((int(code) + 1) % 1000000).zfill(6)
    plain = Counters(operator.usage_db)
    assert authenticate_operator(operator, plain, _PASSWORD, code, now=_NOW) is None
    assert not operator.usage_db.exists()
    counters = SessionBudget(operator).counters
    assert operator_metrics(operator, {}, now=_NOW) is None
    for password, otp in ((_PASSWORD, wrong), (_PASSWORD, "123"), (_PASSWORD + "!", code)):
        assert authenticate_operator(operator, counters, password, otp, now=_NOW) is None
    grant = _login(operator)
    assert grant and operator_metrics(operator, {}, grant=grant, now=_NOW + 899)
    assert operator_metrics(operator, {}, grant=grant, now=_NOW + 900) is None
    assert operator_metrics(operator, {}, grant=grant, now=_NOW - 1) is None
    rotated = Settings(admin_totp_secret=SecretStr(pyotp.random_base32()))
    assert operator_metrics(rotated, {}, grant=grant, now=_NOW) is None
    assert operator.admin_password_hash and operator.admin_totp_secret
    exposed = caplog.text + repr(grant) + repr(operator) + operator.model_dump_json()
    assert operator.admin_password_hash.get_secret_value() not in exposed
    assert operator.admin_totp_secret.get_secret_value() not in exposed
    assert _PASSWORD not in exposed and code not in caplog.text
    assert b"operator_gate" not in operator.usage_db.read_bytes()


def test_concurrent_sign_ins_consume_a_code_once(operator: Settings) -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_login, (operator, operator)))
    assert sum(grant is not None for grant in results) == 1
    assert _login(operator) is None
    assert _login(operator, _NOW + 30)
    assert SessionBudget(operator).counters.spent() == 0


def test_mounted_credentials_replace_environment_and_can_be_withdrawn(
    operator: Settings, tmp_path: Path
) -> None:
    assert operator.admin_password_hash and operator.usage_db_key
    (tmp_path / "USAGE_DB_KEY").write_text(operator.usage_db_key.get_secret_value())
    seed = tmp_path / "ADMIN_TOTP_SECRET"
    encoded = tmp_path / "ADMIN_PASSWORD_HASH"
    seed.write_text(pyotp.random_base32())
    encoded.write_text(operator.admin_password_hash.get_secret_value())
    mounted = Settings(kavach_secrets_dir=tmp_path)
    assert mounted.admin_totp_secret != operator.admin_totp_secret
    grant = _login(mounted)
    assert grant
    seed.unlink()
    encoded.unlink()
    withdrawn = Settings(kavach_secrets_dir=tmp_path)
    assert withdrawn.admin_password_hash is None and withdrawn.admin_totp_secret is None
    assert operator_metrics(withdrawn, {}, grant=grant, now=_NOW) is None


def test_failed_attempts_are_shared_and_expire(operator: Settings) -> None:
    for _ in range(5):
        assert (
            authenticate_operator(
                operator,
                SessionBudget(operator).counters,
                _PASSWORD + "!",
                _code(operator),
                now=_NOW,
            )
            is None
        )
    assert _login(operator, _NOW + 299) is None
    assert _login(operator, _NOW + 300)


def test_enrolment_verifies_code_and_writes_only_private_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seed = pyotp.random_base32()
    monkeypatch.setattr(time, "time", lambda: _NOW)
    monkeypatch.setattr(pyotp, "random_base32", lambda: seed)
    monkeypatch.setattr("qrcode.QRCode.print_ascii", lambda self, tty: None)
    replies = iter([_PASSWORD, _PASSWORD, "x", _PASSWORD, _PASSWORD, pyotp.TOTP(seed).at(_NOW)])
    monkeypatch.setattr(setup_operator, "getpass", lambda _: next(replies))
    out = Path("data/operator.toml")
    with pytest.raises(ValueError):
        setup_operator.enrol()
    assert not out.exists()
    setup_operator.enrol(new_store=True)
    assert out.stat().st_mode & 0o077 == 0
    saved = out.read_text()
    assert _PASSWORD not in saved
    printed = capsys.readouterr().out
    assert seed not in printed and _PASSWORD not in printed
    for name, value in tomllib.loads(saved).items():
        monkeypatch.setenv(name, value)
    assert _login(Settings())
    with pytest.raises(FileExistsError):
        setup_operator.enrol()
    assert out.read_text() == saved


def test_ui_requires_both_factors_and_forgets_credentials(
    operator: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A form callback uses the clock imported on the preceding Streamlit run.
    now = _NOW
    monkeypatch.setattr(time, "time", lambda: now)
    app = AppTest.from_file(str(_UI), default_timeout=8).run()
    app.session_state.operations = True
    app.run()
    assert not app.exception and not app.sidebar.json
    assert [field.label for field in app.sidebar.text_input] == [
        "Operator password",
        "Authenticator code",
    ]

    def submit(password: str) -> None:
        app.text_input(key="operator_password").set_value(password)
        app.text_input(key="operator_code").set_value(_code(operator, now))
        next(b for b in app.sidebar.button if b.label == "Sign in").click().run()
        assert not app.exception

    submit(_PASSWORD + "!")
    assert app.sidebar.warning and not app.sidebar.json
    assert not any(field.value for field in app.sidebar.text_input)
    submit(_PASSWORD)
    assert app.sidebar.json and app.sidebar.get("progress")
    assert "operator_password" not in app.session_state and "operator_code" not in app.session_state
    assert "access_granted" in app.sidebar.json[0].value
    app.button(key="operator_logout").click().run()
    assert not app.sidebar.json and not app.sidebar.get("progress")
    submit(_PASSWORD)
    assert app.sidebar.warning and not app.sidebar.json
    now += 30
    submit(_PASSWORD)
    assert app.sidebar.json
    now += 900
    app.run()
    assert not app.exception and not app.sidebar.json and not app.sidebar.get("progress")
    assert "_operator_session" not in app.session_state
