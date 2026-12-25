"""Isolated configuration and mocked Sarvam responses for pytest."""

import logging
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic import SecretStr
from tenacity import wait_none

from app.config import Settings
from app.services.sarvam_client import SarvamClient
from tests.fakes import MockSarvam


@pytest.fixture(autouse=True)
def isolate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Keep local credentials, .env files, and real retry delays out of tests."""
    monkeypatch.chdir(tmp_path)
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("app.services.sarvam_client._BACKOFF", wait_none())
    caplog.set_level(logging.INFO, logger="app.core.telemetry")


@pytest.fixture
def settings() -> Settings:
    """Use unmistakable test markers to verify key routing on the fake transport."""
    return Settings(
        sarvam_api_key_llm=SecretStr("test-llm"),
        sarvam_api_key_voice=SecretStr("test-voice"),
        sarvam_api_key_doc=SecretStr("test-doc"),
        mock_tts=False,
        document_poll_seconds=0.001,
    )


@pytest.fixture
def api() -> MockSarvam:
    """Provide a separate request queue per test."""
    return MockSarvam()


@pytest.fixture
async def client(settings: Settings, api: MockSarvam) -> AsyncIterator[SarvamClient]:
    """Run each test with a fresh HTTP pool and cache."""
    async with SarvamClient(settings, transport=api) as sarvam:
        yield sarvam
