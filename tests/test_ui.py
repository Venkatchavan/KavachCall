"""Streamlit interaction checks with isolated settings and no network access."""

import asyncio
import json
import subprocess
import sys
import threading
from base64 import b64encode
from pathlib import Path
from typing import get_args

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from app.config import Settings
from app.core.telemetry import measure, observe
from app.models.schemas import TelemetryMetric
from app.samples import SMS, Language, preview_transport
from app.ui_session import Workspace
from tests.fakes import wav_bytes

_UI = Path(__file__).resolve().parents[1] / "app" / "ui.py"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail closed even if a developer's real .env is present."""
    assert Settings().sarvam_api_key_llm is None

    async def blocked(*args: object) -> httpx.Response:
        raise AssertionError("Unexpected network call")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked)


def _app() -> AppTest:
    app = AppTest.from_file(str(_UI), default_timeout=5).run()
    assert not app.exception
    return app


def test_cloud_entry_point_starts_in_an_isolated_interpreter() -> None:
    """Run without pytest's import path or its already-loaded app modules."""
    script = """
import sys
from streamlit.testing.v1 import AppTest

app = AppTest.from_file(sys.argv[1], default_timeout=10).run()
assert not app.exception and len(app.tabs) == 3
"""
    subprocess.run([sys.executable, "-I", "-c", script, str(_UI)], check=True, timeout=30)


def test_all_three_sample_buttons_and_clear_session() -> None:
    app = _app()
    assert [tab.label for tab in app.tabs] == [
        "🛡️ Shield (Detect)",
        "🎯 Drill (Train)",
        "🍯 Honeypot (Counter)",
    ]
    assert app.selectbox(key="language").options == list(get_args(Language))
    assert app.toggle(key="mock").value
    assert not app.session_state.work.activity.recent
    for mode in ("shield", "drill", "honeypot"):
        app.button(key=f"sample_{mode}").click().run()
        assert not app.exception and not app.error
    work: Workspace = app.session_state.work
    assert app.text_area(key="sms").value == SMS
    assert work.shield("English").preview
    demo = work.shield("English").shield
    assert demo and demo.category == "kyc_phishing"
    training = work.training("English", "upi_collect")
    assert training.drill and training.drill.turn_count == 1 and training.preview
    counter = work.counter("English", "confused_uncle")
    assert counter.agent and counter.agent.intel.upi_ids == ["helpdesk@sample"]
    assert "Fictional sample" in app.code[-1].value
    assert work.activity.calls == 0 and len(work.activity.recent) == 8
    assert all(event.status == "preview" for event in work.activity.recent)
    assert work.cache and not work.cache.lookups
    app.selectbox(key="language").select("Tamil").run()
    assert not app.exception and work.shield("Tamil").shield is None
    app.selectbox(key="language").select("English").run()
    assert work.training("English", "upi_collect") is training
    app.button(key="new_chat").click().run()
    fresh = work.counter("English", "confused_uncle").agent
    assert fresh and not fresh.history
    app.button(key="new_drill").click().run()
    assert work.training("English", "upi_collect").last_turn is None
    app.sidebar.button[0].click().run()
    assert not app.exception and app.session_state.work is not work
    assert not app.session_state.work.activity.recent and not app.text_area(key="sms").value


@pytest.mark.parametrize("language", get_args(Language))
async def test_every_preview_language_has_valid_results(language: Language) -> None:
    settings = Settings()
    work = Workspace(settings)
    check = work.shield(language)
    training = work.training(language, "upi_collect")
    counter = work.counter(language, "tech_novice_auntie")
    await work.run("shield", check, settings)
    await work.run("drill", training, settings)
    await work.run("honeypot", counter, settings)
    assert check.shield and check.shield.risk_score == 0.96
    assert training.last_turn and training.last_turn.mocked
    assert counter.agent and not counter.agent.history[0].reply_fallback
    assert counter.agent.intel.claimed_organizations == ["Example Bank"]
    assert work.cache and work.cache.lookups == 0


def test_custom_content_never_receives_the_sample_verdict() -> None:
    app = _app()
    app.button(key="analyze").click().run()
    assert "Enter a message" in app.error[0].value
    app.text_area(key="sms").set_value("My own message").run()
    app.button(key="analyze").click().run()
    view = app.session_state.work.shield("English")
    assert not view.shield and not view.preview and "SARVAM_API_KEY_LLM" in view.error
    app.chat_input(key="learner").set_value("I refuse").run()
    assert not app.exception
    assert app.session_state.work.training("English", "upi_collect").drill.turn_count == 0
    app.chat_input(key="sender").set_value("From test@bank").run()
    first = app.session_state.work.counter("English", "confused_uncle")
    assert first.agent.intel.upi_ids == ["test@bank"]
    app.chat_input(key="sender").set_value("Also other@pay").run()
    assert first.agent.intel.upi_ids == ["test@bank", "other@pay"]
    assert len(first.agent.history) == 2 and not app.exception


def test_cache_telemetry_and_speech_across_new_event_loops(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[httpx.Request] = []

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/text-to-speech":
            return httpx.Response(200, json={"audios": [b64encode(wav_bytes()).decode("ascii")]})
        language: Language = "Hinglish" if b"Hinglish" in request.content else "Hindi"
        return await preview_transport("shield", language).handle_async_request(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    config = settings.model_copy(update={"mock_tts": True})
    work = Workspace(config)
    view = work.shield("Hindi")
    asyncio.run(work.run("shield", view, config, SMS))
    assert view.shield and view.silent and not view.preview
    assert len(calls) == 2
    asyncio.run(work.run("shield", view, config, SMS))
    assert len(calls) == 2
    work.activity.drain()
    assert work.activity.calls == 2 and work.activity.recent[0].name == "Shield result"
    assert work.cache and work.cache.hits == 1 and work.cache.lookups == 4
    mixed = work.shield("Hinglish")
    asyncio.run(work.run("shield", mixed, config, SMS))
    assert mixed.shield and "bank" in mixed.shield.explanation
    assert len(calls) == 3 and b"Hinglish" in calls[-1].content
    asyncio.run(work.run("shield", mixed, settings, SMS))
    assert not mixed.silent and mixed.shield.audio_bytes == wav_bytes()
    assert len(calls) == 4 and json.loads(calls[-1].content)["language_code"] == "hi-IN"
    work.activity.drain()
    assert work.activity.calls == 4
    assert all(item.ms >= 0 and SMS not in repr(item) for item in work.activity.recent)
    other = Workspace(config)
    assert not other.activity.recent and other.cache and not other.cache.lookups


def test_slow_action_releases_script_thread_and_updates_sidebar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()
    started = threading.Event()
    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")

    async def deferred(_: object, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/chat/completions":
            started.set()
            await asyncio.to_thread(release.wait, 4)
        return await preview_transport("shield", "English").handle_async_request(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", deferred)
    app = _app()
    try:
        app.button(key="sample_shield").click().run()
        assert started.is_set() and "job" in app.session_state
        assert app.button(key="analyze").disabled
        assert app.session_state.work.activity.calls == 1
    finally:
        release.set()
    app.session_state.job.result(timeout=3)
    app.run()
    assert not app.exception and "job" not in app.session_state
    assert app.session_state.work.activity.calls == 2
    assert not app.button(key="analyze").disabled


async def test_telemetry_observers_are_local_to_their_tasks() -> None:
    async def collect(name: str) -> list[TelemetryMetric]:
        rows: list[TelemetryMetric] = []
        with observe(rows.append):
            with measure("sarvam-105b", name):
                await asyncio.sleep(0)
        return rows

    left, right = await asyncio.gather(collect("left"), collect("right"))
    assert [item.endpoint for item in left] == ["left"]
    assert [item.endpoint for item in right] == ["right"]


@pytest.mark.parametrize(
    ("source", "key", "file", "expected_route"),
    [
        (
            "Image or PDF",
            "document",
            ("screen.jpg", b"test-image", "image/jpeg"),
            "/doc-ai/v1/job/parse",
        ),
        ("Voice note", "voice", ("note.opus", b"OggS-test", "audio/ogg"), "/speech-to-text"),
    ],
)
def test_upload_controls_and_return_to_sample(
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    key: str,
    file: tuple[str, bytes, str],
    expected_route: str,
) -> None:
    calls: list[httpx.Request] = []

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        await request.aread()
        calls.append(request)
        return httpx.Response(403, json={})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    monkeypatch.setenv("SARVAM_API_KEY_VOICE", "test-voice")
    monkeypatch.setenv("SARVAM_API_KEY_DOC", "test-doc")
    app = _app()
    app.segmented_control(key="source").set_value(source).run()
    app.file_uploader(key=key).set_value(file).run()
    assert not calls
    app.button(key="analyze").click().run()
    assert not app.exception and "authentication failed" in app.error[0].value
    assert len(calls) == 1 and calls[0].url.path == expected_route
    assert file[1] in calls[0].content and file[2].encode() in calls[0].content
    app.button(key="sample_shield").click().run()
    assert not app.exception and app.text_area(key="sms").value == SMS
    assert app.session_state.work.shield("English").preview
    assert len(calls) == 1
