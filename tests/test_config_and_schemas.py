"""Settings precedence, secret handling, and strict application contracts."""

from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.models.schemas import (
    ChatRequest,
    DocumentRequest,
    DrillTurn,
    HoneypotIntel,
    ScamAnalysisResult,
    SpeechRequest,
    TelemetryMetric,
    TranscriptionRequest,
)


def test_environment_overrides_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    Path(".env").write_text(
        "APP_ENV=staging\nSARVAM_API_KEY_LLM=local-value\nSARVAM_API_KEY_DOC=\n"
        "MOCK_TTS=false\nENABLE_CACHE=false\nCACHE_TTL_SECONDS=60\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("SARVAM_API_KEY_LLM", "environment-value")
    config = Settings()
    assert config.app_env == "staging"
    assert config.sarvam_api_key_llm is not None
    assert config.sarvam_api_key_llm.get_secret_value() == "environment-value"
    assert config.sarvam_api_key_doc is None
    assert not config.enable_cache and not config.mock_tts
    assert config.cache_ttl_seconds == 60
    assert "environment-value" not in repr(config)
    assert "environment-value" not in config.model_dump_json()


def test_invalid_secret_stays_out_of_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY_VOICE", "private\nheader")
    with pytest.raises(ValidationError) as caught:
        Settings()
    assert "private" not in str(caught.value)


def test_defaults_allow_offline_startup() -> None:
    config = Settings()
    assert config.app_env == "development"
    assert config.mock_tts and config.enable_cache
    assert config.sarvam_api_key_llm is None
    assert config.sarvam_api_key_voice is None
    assert config.sarvam_api_key_doc is None


@pytest.mark.parametrize(
    ("schema", "data"),
    [
        (DrillTurn, {"role": "user", "language_code": "hi-IN", "message": "   "}),
        (HoneypotIntel, {"summary": "Example", "unexpected": True}),
        (HoneypotIntel, {"summary": "Example", "phone_numbers": [123]}),
        (TelemetryMetric, {"product": "sarvam-105b", "endpoint": "/test", "input_tokens": -1}),
        (ChatRequest, {"messages": []}),
        (SpeechRequest, {"language_code": "hi-IN", "text": "x" * 2501}),
        (TranscriptionRequest, {"audio": "not bytes"}),
        (DocumentRequest, {"document": b""}),
    ],
)
def test_invalid_contracts(schema: type[BaseModel], data: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        schema.model_validate(data)


def test_indic_domain_results_round_trip() -> None:
    analysis = ScamAnalysisResult(
        risk_score=0.93,
        category="kyc_phishing",
        explanation="यह संदेश संदिग्ध है। अपना ओटीपी साझा न करें।",
        red_flags=["OTP"],
        audio_bytes=b"\xff\x01",
        latency_ms=12.0,
    )
    turn = DrillTurn(role="user", message="வணக்கம்", language_code="ta-IN")
    intel = HoneypotIntel(summary="Unverified sender", upi_ids=["example@upi"])
    for item in (analysis, turn, intel):
        assert type(item).model_validate_json(item.model_dump_json()) == item
