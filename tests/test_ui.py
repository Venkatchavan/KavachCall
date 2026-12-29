"""Streamlit interaction checks with isolated settings and no network access."""

import asyncio
import io
import json
import subprocess
import sys
import threading
from base64 import b64encode
from pathlib import Path
from time import time
from typing import get_args
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

from app.config import Settings
from app.core.privacy import mask_text
from app.core.telemetry import measure, observe
from app.i18n import catalogue, tabs
from app.languages import LANGUAGES, VOICES, display_name
from app.models.schemas import DocumentRequest, TelemetryMetric
from app.modules.advisories import public_notices
from app.modules.drill import evaluate_session
from app.prompts.scenarios import ScenarioId
from app.samples import SMS, Language, MediaSample, Mode, preview_transport
from app.ui_session import Workspace
from tests.fakes import image_bytes, voice_bytes, wav_bytes
from tests.test_shield import _decisions, _warning
from tests.test_upi import qr_image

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


def _approve(app: AppTest) -> None:
    """A custom submission must first stop at a one-time review."""
    assert not app.exception and "pending" in app.session_state
    app.button(key="approve_" + app.session_state.pending.token).click().run()
    assert not app.exception and "pending" not in app.session_state


def test_cloud_entry_point_starts_in_an_isolated_interpreter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run with the deployed config, without local secrets or pytest's import path."""
    config = Path(".streamlit/config.toml")
    config.parent.mkdir()
    config.write_bytes((_UI.parents[1] / config).read_bytes())
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("STREAMLIT_SERVER_PORT", raising=False)
    script = """
import sys
from streamlit import config
from streamlit.testing.v1 import AppTest

# Streamlit can fall back to a different port when 8501 is only the implicit default.
assert config.get_option("server.port") == 8501
assert config.is_manually_set("server.port")
app = AppTest.from_file(sys.argv[1], default_timeout=10).run()
assert not app.exception and len(app.tabs) == 3
"""
    subprocess.run([sys.executable, "-I", "-c", script, str(_UI)], check=True, timeout=30)


def test_all_three_sample_buttons_and_clear_session() -> None:
    app = _app()
    assert [tab.label for tab in app.tabs] == [
        "Shield",
        "Drill",
        "Honeypot",
    ]
    assert app.selectbox(key="language").options == [
        display_name(lang) for lang in get_args(Language)
    ]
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
    _approve(app)
    view = app.session_state.work.shield("English")
    assert not view.shield and not view.preview and "SARVAM_API_KEY_LLM" in view.error
    app.chat_input(key="learner").set_value("I refuse").run()
    _approve(app)
    assert not app.exception
    assert app.session_state.work.training("English", "upi_collect").drill.turn_count == 0
    app.chat_input(key="sender").set_value("From test@bank").run()
    _approve(app)
    first = app.session_state.work.counter("English", "confused_uncle")
    assert first.agent.intel.upi_ids == ["test@bank"]
    app.chat_input(key="sender").set_value("Also other@pay").run()
    _approve(app)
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
            ("screen.jpg", image_bytes(), "image/jpeg"),
            "/doc-ai/v1/job/parse",
        ),
        ("Voice note", "voice", ("note.opus", voice_bytes("opus"), "audio/ogg"), "/speech-to-text"),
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
    assert not calls and not app.exception
    assert ("45 days" if key == "document" else "unmasked recording") in app.warning[0].value
    _approve(app)
    assert not app.exception and "authentication failed" in app.error[0].value
    assert len(calls) == 1 and calls[0].url.path == expected_route
    expected = b"image/jpeg" if key == "document" else b"audio/wav"
    assert file[1] not in calls[0].content and expected in calls[0].content
    assert b"private-marker" not in calls[0].content
    app.button(key="sample_shield").click().run()
    assert not app.exception and not app.text_area and not app.error
    assert app.segmented_control(key="source").value == source
    view = app.session_state.work.shield("English")
    assert view.preview and view.sample and view.shield and not view.can_contribute
    product = "document-ai" if key == "document" else "saaras:v4"
    assert any(
        row.name == product and row.status == "preview"
        for row in app.session_state.work.activity.recent
    )
    assert app.get("image" if key == "document" else "audio")
    assert len(calls) == 1
    # The user's file is still theirs to submit. Clicking the example does not approve it.
    app.button(key="analyze").click().run()
    assert "pending" in app.session_state and len(calls) == 1
    assert not app.session_state.work.shield("English").shield


@pytest.mark.parametrize("fixture", list(MediaSample))
def test_live_media_sample_uses_only_its_fixture(
    fixture: MediaSample, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[httpx.Request] = []

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        await request.aread()
        calls.append(request)
        return await preview_transport("shield", "Hindi").handle_async_request(request)

    for group in ("LLM", "VOICE", "DOC"):
        monkeypatch.setenv("SARVAM_API_KEY_" + group, "test-" + group)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    app.selectbox(key="language").select("Hindi").run()
    app.segmented_control(key="source").set_value(fixture.value).run()
    media = fixture.source()
    if isinstance(media, DocumentRequest):
        key, filename, mime = "document", "private.png", "image/png"
        expected, route = media.document, "/doc-ai/v1/job/parse"
    else:
        key, filename, mime = "voice", "private.mp3", "audio/mpeg"
        expected, route = media.audio, "/speech-to-text"
    private_data = b"unsent-private-file"
    app.file_uploader(key=key).set_value((filename, private_data, mime)).run()
    app.button(key="sample_shield").click().run()
    assert not app.exception and not app.error and not app.text_area
    assert app.session_state.source == fixture.value and "pending" not in app.session_state
    assert app.file_uploader(key=key).value.getvalue() == private_data
    view = app.session_state.work.shield("Hindi")
    assert view.sample and not view.preview and view.shield and not view.can_contribute
    assert calls[0].url.path == route and expected in calls[0].content
    assert all(private_data not in request.content for request in calls)
    # Both analyses start after extraction and can reach the transport in either order.
    assert {r.url.path for r in calls[-2:]} == {"/v2/systemone", "/v2/chat/completions"}
    app.segmented_control(key="source").set_value("Message").run()
    assert not app.session_state.work.shield("Hindi").shield
    assert not app.text_area(key="sms").value


def test_silent_result_names_current_sidebar_switch_and_updates_on_unmute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    language: Language = "English"

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        return await preview_transport("shield", language).handle_async_request(request)

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    for language in ("English", "Hindi", "Hinglish", "Kanglish"):
        app.selectbox(key="language").select(language).run()
        app.button(key="sample_shield").click().run()
        assert not app.exception and not app.error
        labels = catalogue(language)
        switch = app.toggle(key="mock")
        assert switch.label == labels["mock"] and switch.value
        hint = labels["no_speech"].format(control=switch.label)
        assert switch.label in hint and "Mock TTS" not in hint
        assert hint in [c.value for c in app.caption]
        switch.set_value(False).run()
        assert hint not in [c.value for c in app.caption]
        assert labels["spoken"] in [c.value for c in app.caption]
        app.toggle(key="mock").set_value(True).run()


def test_senior_hindi_sample_uses_one_warning_for_reading_and_listening(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/systemone":
            return httpx.Response(200, json=_decisions("kyc_phishing", 0.97))
        return httpx.Response(200, json=_warning("यह सामान्य अपडेट है। लिंक खोलें।"))

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    app.selectbox(key="language").select("Hindi").run()
    app.toggle(key="senior").set_value(True).run()
    app.button(key="sample_shield").click().run()
    assert not app.exception and not app.error
    panel = "".join(e.value for e in app.html)
    assert "97%" in panel and "फ़र्ज़ी KYC" in panel and "सामान्य अपडेट" not in panel
    advice = next(c for c in app.get("bidi_component") if c.key == "listen_advice")
    spoken = json.loads(advice.proto.json)["text"]
    assert "लिंक न खोलें" in spoken and spoken in panel


def test_document_example_stays_in_senior_mode_and_never_becomes_a_message() -> None:
    app = _app()
    app.segmented_control(key="source").set_value("Image or PDF").run()
    app.button(key="sample_shield").click().run()
    app.toggle(key="senior").set_value(True).run()
    assert app.session_state.senior_source == "Image or PDF"
    assert app.image and not app.text_area and not app.exception
    app.button(key="change_type").click().run()
    assert not app.image and not app.session_state.work.shield("English").shield
    app.button(key="check_message").click().run()
    assert not app.text_area(key="sms").value
    assert not app.session_state.work.activity.calls


@pytest.mark.parametrize(
    ("scenario", "persona"),
    [("upi_collect", "confused_uncle"), ("job_scam", "tech_novice_auntie")],
)
def test_language_switch_resends_translated_selectbox_values(scenario: str, persona: str) -> None:
    """A browser keeps the old label until Streamlit explicitly sends a new one."""
    app = _app()
    selections = {"scenario": scenario, "persona": persona}
    for key, choice in selections.items():
        if app.selectbox(key=key).value != choice:
            app.selectbox(key=key).select(choice).run()
    for language in ("Kannada", "English"):
        app.selectbox(key="language").select(language).run()
        assert not app.exception and not app.error
        for key, choice in selections.items():
            box = app.selectbox(key=key)
            assert box.value == choice
            assert box.proto.set_value and box.proto.raw_value == catalogue(language)[choice]
    assert app.session_state.work.activity.calls == 0


def test_senior_mode_practice_and_language_switching() -> None:
    """Switch the visible scenario without mixing conversations or recording on load."""
    app = _app()
    state = app.session_state
    app.toggle(key="senior").set_value(True).run()
    assert not state.get("senior_source") and not app.get("audio_input")
    app.button(key="record_voice").click().run()
    assert state.senior_source == "Voice note" and state.audio_source == "Record"
    assert not state.recording and state.work.activity.calls == 0
    app.button(key="sample_shield").click().run()
    components = {e.key: json.loads(e.proto.json) for e in app.get("bidi_component")}
    assert state.senior_source == "Voice note" and state.audio_source == "Record"
    assert components["listen_advice"]["text"] == catalogue("English")["tip_kyc_phishing"]
    assert all(SMS not in str(data) for data in components.values())
    assert "contribute" not in {button.key for button in app.button}
    app.button(key="practice").click().run()
    assert state.scenario == "kyc_urgent"
    for language in LANGUAGES:
        app.selectbox(key="language").select(language).run()
        assert not app.exception and not app.error
        assert [tab.label for tab in app.tabs] == tabs(language)
        assert state.modes == tabs(language)[1] and state.scenario == "kyc_urgent"
        assert app.button(key="analyze").label == catalogue(language)["analyze"]
        assert app.button(key="sample_drill").label == catalogue(language)["sample"]
        session = state.work.training(language, "kyc_urgent").drill
        assert session.turn_count == 0 and SMS not in session.opening
        components = {e.key: json.loads(e.proto.json) for e in app.get("bidi_component")}
        assert components["listen_opening"]["lang"] == VOICES[language]
        assert components["listen_opening"]["text"] == session.opening
    app.toggle(key="senior").set_value(False).run()
    assert not app.exception and not app.get("bidi_component")
    assert state.source == "Voice note"


def test_senior_playback_only_once_on_the_active_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    """Identical audio results must never render competing players."""
    mode: Mode = "shield"

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/text-to-speech":
            return httpx.Response(200, json={"audios": [b64encode(wav_bytes()).decode("ascii")]})
        return await preview_transport(mode, "English", scenario="kyc_urgent").handle_async_request(
            request
        )

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setenv("SARVAM_API_KEY_VOICE", "test-voice")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    app.toggle(key="senior").set_value(True).run()
    app.toggle(key="mock").set_value(False).run()
    app.button(key="sample_shield").click().run()
    assert [player.proto.autoplay for player in app.get("audio")] == [True]
    app.button(key="practice").click().run()
    assert not app.get("audio")
    mode = "drill"
    app.chat_input(key="learner").set_value("I'll check").run()
    _approve(app)
    assert not app.exception
    assert [player.proto.autoplay for player in app.get("audio")] == [True]
    app.run()
    assert [player.proto.autoplay for player in app.get("audio")] == [False]


def test_loading_sample_clears_custom_result_in_other_languages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    language: Language = "English"

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        return await preview_transport("shield", language).handle_async_request(request)

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    state = app.session_state
    original = "A different message to check"
    app.text_area(key="sms").set_value(original).run()
    app.button(key="analyze").click().run()
    _approve(app)
    assert state.work.shield("English").can_contribute
    app.toggle(key="senior").set_value(True).run()
    assert state.senior_source == "Message" and app.text_area(key="sms").value == original
    language = "Kannada"
    app.selectbox(key="language").select(language).run()
    app.button(key="sample_shield").click().run()
    language = "English"
    app.selectbox(key="language").select(language).run()
    assert not app.exception and state.sms == SMS
    assert state.work.shield(language).shield is None
    assert not state.work.shield(language).can_contribute
    app.button(key="analyze").click().run()
    _approve(app)
    assert state.work.shield(language).shield is not None
    assert not state.work.shield(language).can_contribute


@pytest.mark.parametrize(
    ("category", "scenario"),
    [
        ("safe", None),
        ("job_scam", "job_scam"),
        ("kyc_phishing", "kyc_urgent"),
        ("digital_arrest", "digital_arrest"),
        ("upi_collect", "upi_collect"),
    ],
)
def test_practice_uses_only_the_category_and_current_language(
    category: str, scenario: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    language = "Gujarati + English"
    labels = catalogue(language)

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/systemone":
            return httpx.Response(200, json=_decisions(category, 0.01 if not scenario else 0.97))
        return httpx.Response(200, json=_warning(labels["sample_warning"]))

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    app.selectbox(key="language").select(language).run()
    app.text_area(key="sms").set_value("Private custom message").run()
    app.button(key="analyze").click().run()
    _approve(app)
    assert not app.exception and not app.error
    state = app.session_state
    assert state.work.shield(language).shield.category == category
    if scenario is None:
        assert not {"practice", "contribute"}.intersection(button.key for button in app.button)
        assert not app.get("link_button") and not app.get("bidi_component")
        return
    app.button(key="practice").click().run()
    assert not app.exception and state.modes == labels["drill"]
    assert state.scenario == scenario and state.language == language
    session = state.work.training(language, scenario).drill
    assert not session.history
    assert session.opening == labels["practice_label"] + " " + labels["opening_" + scenario]
    assert state.work.activity.calls == 2


def test_unwritable_counters_block_live_calls_but_keep_samples(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("USAGE_DB", str(tmp_path))  # A directory cannot be a database file.
    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    app = _app()
    app.button(key="sample_shield").click().run()
    assert not app.exception and app.warning
    view = app.session_state.work.shield("English")
    assert view.preview and view.limit == "storage" and view.shield
    app.text_area(key="sms").set_value("A custom message").run()
    app.button(key="analyze").click().run()
    _approve(app)
    view = app.session_state.work.shield("English")
    assert not app.exception and view.limit == "storage"
    assert not view.preview and not view.shield and not view.can_contribute
    assert app.session_state.work.activity.calls == 0


def test_regional_dashboard_demo_is_separate() -> None:
    app = _app()
    app.session_state.trends = True
    app.run()
    assert app.info and not app.metric
    app.toggle(key="demo_trends").set_value(True).run()
    assert app.warning and app.metric[0].value == "336"
    app.selectbox(key="filter_region").select("north").run()
    assert app.metric[0].value == "63" and app.metric[1].value == "UPI collect request"
    app.toggle(key="demo_trends").set_value(False).run()
    assert app.info and not app.metric and not app.exception
    assert not app.session_state.budget.counters.regional()


def test_contribution_needs_opt_in_and_only_advice_is_shared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        return await preview_transport("shield", "English").handle_async_request(request)

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    state = app.session_state
    counters = state.budget.counters
    for _ in range(2):
        counters.record("south", "kyc_phishing")
    app.text_area(key="sms").set_value("Sensitive material at private.example").run()
    app.button(key="analyze").click().run()
    _approve(app)
    assert app.button(key="contribute").disabled and not counters.regional()
    message = parse_qs(urlsplit(app.get("link_button")[0].proto.url).query)["text"][0]
    assert catalogue("English")["tip_kyc_phishing"] in message and "private.example" not in message
    assert "private.example" not in app.get("bidi_component")[0].proto.json
    app.selectbox(key="contribute_region").select("south").run()
    assert not counters.regional()
    app.button(key="contribute").click().run()
    assert not app.exception and state.work.shield("English").contributed
    assert counters.regional() == {("south", "kyc_phishing"): 3}
    app.button(key="analyze").click().run()
    _approve(app)
    assert not state.work.shield("English").can_contribute
    assert "contribute" not in {b.key for b in app.button}
    assert state.work.activity.calls == 2
    budget = state.budget
    app.sidebar.button[0].click().run()
    assert state.budget is budget and budget.counters.spent() == 2


def test_webp_upload_converted_before_document_api(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[httpx.Request] = []

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        await request.aread()
        calls.append(request)
        return httpx.Response(403, json={})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    monkeypatch.setenv("SARVAM_API_KEY_DOC", "test-doc")
    app = _app()
    app.segmented_control(key="source").set_value("Image or PDF").run()
    app.file_uploader(key="document").set_value(("bad.webp", b"bad", "image/webp")).run()
    app.button(key="analyze").click().run()
    assert not calls and app.error and not app.exception
    stream = io.BytesIO()
    Image.new("RGBA", (2, 2), (30, 20, 40, 0)).save(stream, format="WEBP")
    app.file_uploader(key="document").set_value(
        ("image.webp", stream.getvalue(), "image/webp")
    ).run()
    app.button(key="analyze").click().run()
    _approve(app)
    assert not app.exception and len(calls) == 1 and calls[0].url.path == "/doc-ai/v1/job/parse"
    assert b"image/png" in calls[0].content and b"\x89PNG" in calls[0].content
    assert stream.getvalue() not in calls[0].content


def test_qr_only_scan_is_separate_from_consent_and_clears_on_new_input() -> None:
    app = _app()
    app.text_area(key="sms").set_value("previously reviewed").run()
    app.button(key="analyze").click().run()
    app.segmented_control(key="source").set_value("UPI QR").run()
    state = app.session_state
    assert "pending" not in state and app.button(key="scan_qr").disabled
    assert "analyze" not in [b.key for b in app.button]
    app.file_uploader(key="document").set_value(("screenshot.png", qr_image(), "image/png")).run()
    app.button(key="scan_qr").click().run()
    assert state.qr_check.payment and state.qr_check.payment.name == "Demo Store"
    panel = next(e.value for e in app.html if 'class="qr-result"' in e.value)
    assert "₹128.90" in panel and "example@sample" in panel
    assert "href=" not in panel and "upi://" not in panel
    assert "pending" not in state and not app.get("link_button")
    app.selectbox(key="language").select("Kannada").run()
    assert any(catalogue("Kannada")["qr_pay"] in element.value for element in app.html)
    app.button(key="practice_qr").click().run()
    assert state.scenario == "upi_collect" and state.modes == catalogue("Kannada")["drill"]
    assert "example@sample" not in repr(state.work.training("Kannada", state.scenario).drill)
    app.file_uploader(key="document").set_value(("new.png", b"not a file", "image/png")).run()
    assert "qr_check" not in state
    app.button(key="scan_qr").click().run()
    assert app.error and "qr_check" not in state and not app.exception
    assert state.work.activity.calls == 0 and not state.work.cache.lookups


@pytest.mark.parametrize("language", LANGUAGES)
def test_senior_qr_example_and_reset(language: Language) -> None:
    app = _app()
    app.selectbox(key="language").select(language).run()
    app.toggle(key="senior").set_value(True).run()
    app.button(key="upload_screenshot").click().run()
    app.button(key="open_qr").click().run()
    app.button(key="sample_qr").click().run()
    labels = catalogue(language)
    assert app.session_state.qr_check.sample and not app.exception
    assert any(labels["qr_pay"] in e.value and "₹1,250.00" in e.value for e in app.html)
    spoken = next(c for c in app.get("bidi_component") if c.key == "listen_qr_advice")
    assert (
        "training@demo" not in spoken.proto.json
        and labels["tip_upi_collect"] in json.loads(spoken.proto.json)["text"]
    )
    app.button(key="change_type").click().run()
    assert "qr_check" not in app.session_state and not app.file_uploader
    assert app.session_state.work.activity.calls == 0 and not app.exception


def test_conflicting_shield_verdict_disables_distribution(monkeypatch: pytest.MonkeyPatch) -> None:
    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/systemone":
            return httpx.Response(200, json=_decisions("job_scam", 0.06))
        return httpx.Response(200, json=_warning())

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    app.text_area(key="sms").set_value("Today pay a fee at https://example.org").run()
    app.button(key="analyze").click().run()
    _approve(app)
    view = app.session_state.work.shield("English")
    assert view.shield and view.shield.review_reason == "conflict"
    assert not view.can_contribute and not app.get("link_button")
    assert not {"contribute", "practice", "translate_warning"}.intersection(
        b.key for b in app.button
    )
    assert not any('class="score ' in el.value for el in app.html)
    assert any("Check before acting" in el.value for el in app.html)
    assert any("Payment terms" in el.value and "Time pressure" in el.value for el in app.html)
    assert not app.exception


def _emergency(app: AppTest) -> str:
    panels = [item.value for item in app.html if '<section class="urgent-help"' in item.value]
    assert len(panels) == 1
    panel = panels[0]
    assert 'href="tel:1930"' in panel
    assert 'href="https://cybercrime.gov.in/"' in panel
    assert 'href="https://sancharsaathi.gov.in/sfc/"' in panel
    assert panel.count('rel="noopener noreferrer"') == 2
    assert panel.count("href=") == 3
    return panel


def test_emergency_actions_are_local_and_translated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DAILY_CREDIT_LIMIT", "0")
    app = _app()
    for lang in LANGUAGES:
        app.selectbox(key="language").select(lang).run()
        panel = _emergency(app)
        labels = catalogue(lang)
        assert all(labels[key] in panel for key in ("bank_help", "call_now", "chakshu"))
        assert not app.exception
    assert app.session_state.work.activity.calls == 0
    assert not Settings().usage_db.exists()


def test_emergency_survives_invalid_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USAGE_DB_KEY", "bad")
    app = _app()
    assert app.error and "Call 1930" in _emergency(app)
    assert "bad" not in app.error[0].value
    app.session_state.call_help = True
    app.run()
    assert not app.exception and app.selectbox(key="call_topic").value == "not_sure"
    assert any(catalogue("English")["hang_up"] in item.value for item in app.html)


def test_call_help_uses_only_localized_reviewed_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DAILY_CREDIT_LIMIT", "0")
    app = _app()
    app.text_area(key="sms").set_value("Private text").run()
    app.session_state.call_help = True
    app.run()
    assert len(app.selectbox(key="call_topic").options) == 7
    app.selectbox(key="call_topic").select("family_emergency").run()
    for lang in LANGUAGES:
        app.selectbox(key="language").select(lang).run()
        assert not app.exception and app.session_state.call_topic == "family_emergency"
        labels = catalogue(lang)
        data = {e.key: json.loads(e.proto.json) for e in app.get("bidi_component")}
        speech = data["listen_call_help"]
        assert speech["lang"] == VOICES[lang] and "Private text" not in speech["text"]
        for key in ("hang_up", "tip_family_emergency", "sample_reply_family_emergency"):
            assert labels[key] in speech["text"]
    app.selectbox(key="call_topic").select("kyc_urgent").run()
    assert not app.exception and not app.get("audio_input")
    assert not app.session_state.work.activity.calls and not Settings().usage_db.exists()


def test_trusted_contacts_receive_only_fixed_text_and_forget_on_clear() -> None:
    app = _app()
    secret = "Sensitive text from a user"
    app.text_area(key="sms").set_value(secret).run()
    app.button(key="analyze").click().run()
    assert "pending" in app.session_state
    app.button(key="family_access").click().run()
    assert "pending" not in app.session_state
    epoch = app.session_state.contact_epoch
    for language in LANGUAGES:
        app.selectbox(key="language").select(language).run()
        assert not app.exception
        component = next(c for c in app.get("bidi_component") if c.key == "trusted_book")
        payload = json.loads(component.proto.json)
        assert payload["visible"] and payload["epoch"] == epoch
        assert set(payload) == {"epoch", "visible", "labels", "topics"}
        assert payload["labels"]["trust_request"] == catalogue(language)["trust_request"]
        assert len(payload["topics"]) == 6 and secret not in component.proto.json
        assert all("1930" in topic["text"] for topic in payload["topics"])
    app.button(key="family_access").click().run()
    assert not app.session_state.contacts_open
    app.button(key="family_access").click().run()
    assert app.session_state.contact_epoch == epoch
    app.sidebar.button[0].click().run()
    assert "contact_epoch" not in app.session_state and not app.get("bidi_component")
    app.button(key="family_access").click().run()
    assert app.session_state.contact_epoch != epoch
    assert not app.session_state.work.activity.calls and not Settings().usage_db.exists()


def test_official_links_and_practice_are_distinct_from_voluntary_trends() -> None:
    app = _app()
    app.selectbox(key="language").select("Kannada").run()
    app.session_state.advisories = True
    app.run()
    assert not app.exception and not app.metric
    assert {notice.url for notice in public_notices()} <= {
        item.proto.url for item in app.get("link_button")
    }
    app.button(key="alert_PIB-2025970").click().run()
    state = app.session_state
    assert not app.exception and state.modes == tabs("Kannada")[1]
    assert state.scenario == "electricity"
    assert not state.work.training("Kannada", "electricity").drill.history
    assert not state.work.activity.calls and not Settings().usage_db.exists()


def test_difficulty_coaching_and_retry_require_fresh_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        return await preview_transport(
            "drill", "English", scenario="electricity"
        ).handle_async_request(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    app = _app()
    state = app.session_state
    labels = catalogue("English")
    app.selectbox(key="scenario").select("electricity").run()
    assert state.difficulty == "standard"
    app.chat_input(key="learner").set_value("First draft").run()
    assert "pending" in state
    app.selectbox(key="difficulty").select("guided").run()
    assert "pending" not in state and any(labels["coach"] in e.value for e in app.html)
    app.selectbox(key="difficulty").select("challenge").run()
    assert not any(labels["coach"] in e.value for e in app.html)
    view = state.work.training("English", "electricity", "challenge")
    app.chat_input(key="learner").set_value("My made-up OTP is 000000").run()
    assert not view.drill.history
    _approve(app)
    assert evaluate_session(view.drill).scam_survival_score == 75
    assert any(labels["feedback_otp"] in e.value for e in app.warning)
    assert any(labels["coach"] in e.value for e in app.html)
    app.selectbox(key="difficulty").select("standard").run()
    assert not state.work.training("English", "electricity").drill.history
    app.selectbox(key="difficulty").select("challenge").run()
    app.chat_input(key="learner").set_value("Another draft").run()
    assert "pending" in state
    calls = state.work.activity.calls
    app.button(key="retry_turn").click().run()
    assert not app.exception and "pending" not in state
    assert view.last_turn is None and not view.drill.history
    assert app.button(key="sample_drill").disabled and not app.get("audio")
    app.chat_input(key="learner").set_value("I will check directly").run()
    assert state.work.activity.calls == calls and "pending" in state
    _approve(app)
    assert view.drill.turn_count == 1 and evaluate_session(view.drill).scam_survival_score == 100
    assert not any(labels["coach"] in e.value for e in app.html)
    app.button(key="new_drill").click().run()
    app.button(key="sample_drill").click().run()
    assert "retry_turn" not in {button.key for button in app.button}
    assert state.work.training("English", "electricity", "challenge").sample


def test_shield_review_can_be_cancelled_replaced_or_cleared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SARVAM_API_KEY_LLM", "mock-test")
    requests: list[httpx.Request] = []

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return await preview_transport("shield", "English").handle_async_request(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    state = app.session_state
    work = state.work
    app.text_area(key="sms").set_value("OTP 123456").run()
    app.button(key="analyze").click().run()
    assert app.code[0].value == "OTP [SIX_DIGITS]"
    first_token = state.pending.token
    app.button(key="cancel_review").click().run()
    assert not app.exception and "pending" not in state
    app.button(key="analyze").click().run()
    assert state.pending.token != first_token
    app.text_area(key="sms").set_value("PIN 4321").run()
    assert "pending" not in state and not requests
    app.button(key="analyze").click().run()
    app.selectbox(key="language").select("Telugu").run()
    assert "pending" not in state and not requests
    app.selectbox(key="language").select("English").run()
    app.button(key="analyze").click().run()
    assert not requests and not work.budget.counters.spent()
    _approve(app)
    assert len(requests) == 2
    assert json.loads(requests[0].content)["state"] == "PIN [FOUR_DIGITS]"
    assert "4321" not in str([r.content for r in requests])
    assert work.shield("English").shield and work.cache and work.cache.lookups
    app.button(key="analyze").click().run()
    assert "pending" in state
    app.sidebar.button[0].click().run()
    assert not app.exception and "pending" not in state
    assert not work.views and not work.cache.lookups and not work.activity.calls
    assert not app.text_area(key="sms").value and len(requests) == 2


@pytest.mark.parametrize(
    ("composer", "context", "option"),
    [("learner", "scenario", "job_scam"), ("sender", "persona", "tech_novice_auntie")],
)
def test_chat_context_change_discards_consent(
    monkeypatch: pytest.MonkeyPatch,
    composer: str,
    context: str,
    option: str,
) -> None:
    monkeypatch.setenv("SARVAM_API_KEY_LLM", "fake-key")
    app = _app()
    app.chat_input(key=composer).set_value("My OTP is 876543").run()
    assert "876543" not in app.code[0].value
    assert "pending" in app.session_state
    app.selectbox(key=context).select(option).run()
    assert not app.exception and "pending" not in app.session_state
    assert not app.session_state.work.activity.calls and not Settings().usage_db.exists()


def test_operator_panel_rechecks_identity_without_exposing_shared_metrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert not _app().sidebar.get("progress")
    issuer = "https://sso.example/tenant"
    subject = "synthetic-operator"
    monkeypatch.setenv("ADMIN_ISSUER", issuer)
    monkeypatch.setenv("ADMIN_SUBJECT", subject)
    app = _app()
    app.session_state.operations = True
    app.user = {
        "is_logged_in": True,
        "iss": issuer,
        "sub": subject,
        "exp": int(time()) + 3600,
        "auth_time": int(time()),
        "amr": ["pwd"],
    }
    app.run()
    assert not app.exception and app.sidebar.warning
    assert not app.sidebar.json and not app.sidebar.get("progress")
    app.user["amr"] = ["pwd", "mfa"]
    app.run()
    assert not app.exception and app.sidebar.get("progress")
    assert "access_granted" in app.sidebar.json[0].value
    assert subject not in app.sidebar.json[0].value
    app.user["sub"] = "someone-else"
    app.run()
    assert not app.exception and not app.sidebar.json and not app.sidebar.get("progress")


def test_senior_choices_are_local_and_change_type_cancels_consent() -> None:
    """The recorder only mounts on request and speech prompts omit the user's text."""
    app = _app()
    app.toggle(key="senior").set_value(True).run()
    state = app.session_state
    actions = ("check_message", "upload_screenshot", "record_voice")
    for language in LANGUAGES:
        app.selectbox(key="language").select(language).run()
        assert not app.exception and not app.text_area and not app.file_uploader
        assert not app.get("audio_input") and not app.segmented_control
        prompt = next(item for item in app.get("bidi_component") if item.key == "listen_choices")
        spoken = json.loads(prompt.proto.json)
        assert spoken["lang"] == VOICES[language]
        for key in actions:
            assert app.button(key=key).label == catalogue(language)[key]
            assert catalogue(language)[key] in spoken["text"]
    app.button(key="check_message").click().run()
    app.text_area(key="sms").set_value("Do not read this personal message").run()
    app.button(key="analyze").click().run()
    assert "pending" in state
    assert not any("personal message" in c.proto.json for c in app.get("bidi_component"))
    app.button(key="change_type").click().run()
    assert "pending" not in state and "sms" not in state
    app.button(key="upload_screenshot").click().run()
    assert app.file_uploader(key="document") and not app.text_area
    app.button(key="change_type").click().run()
    app.button(key="record_voice").click().run()
    assert state.audio_source == "Record" and not state.recording
    app.radio(key="audio_source").set_value("Upload").run()
    assert app.file_uploader(key="voice") and not app.get("audio_input")
    app.sidebar.button[0].click().run()
    assert not app.exception and app.button(key="check_message")
    assert not state.work.activity.calls and not Settings().usage_db.exists()


def test_drill_sample_stays_on_selected_scenario_and_preserves_other_drills() -> None:
    app = _app()
    work = app.session_state.work
    for scenario in ("job_scam", "digital_arrest", "kyc_urgent", "upi_collect"):
        app.selectbox(key="scenario").select(scenario).run()
        assert not app.button(key="sample_drill").disabled
        app.button(key="sample_drill").click().run()
        assert not app.exception and not app.error
        assert app.selectbox(key="scenario").value == scenario
        assert app.button(key="sample_drill").disabled
        assert "learner" not in {e.key for e in app.chat_input}
        session = work.training("English", scenario).drill
        assert session.scenario == scenario and session.turn_count == 1
        assert session.history[0].user.message == catalogue("English")["sample_reply_" + scenario]
    app.button(key="new_drill").click().run()
    assert work.training("English", "upi_collect").drill.turn_count == 0
    assert work.training("English", "job_scam").drill.turn_count == 1
    assert app.chat_input(key="learner") and not work.activity.calls


def test_shield_drill_handoff_uses_selected_sample_even_with_live_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[httpx.Request] = []

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        mode: Mode = "shield" if len(calls) < 2 else "drill"
        calls.append(request)
        return await preview_transport(mode, "English", scenario="kyc_urgent").handle_async_request(
            request
        )

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    app.button(key="sample_shield").click().run()
    app.button(key="practice").click().run()
    app.button(key="sample_drill").click().run()
    training = app.session_state.work.training("English", "kyc_urgent")
    assert not app.exception and training.sample and not training.preview
    assert app.session_state.scenario == "kyc_urgent"
    payload = json.loads(json.loads(calls[2].content)["state"])
    assert payload["scenario"] == "kyc_urgent"
    assert payload["learner_reply"] == catalogue("English")["sample_reply_kyc_urgent"]
    assert "learner" not in {e.key for e in app.chat_input}
    app.button(key="new_drill").click().run()
    app.chat_input(key="learner").set_value("I refuse").run()
    _approve(app)
    assert app.button(key="sample_drill").disabled and not app.exception


def test_family_translation_is_opt_in_private_and_bound_to_the_current_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[httpx.Request] = []
    translated = "ನಕಲಿ ಸಂದೇಶವು ಖಾತೆ ಮುಚ್ಚುವ ಬೆದರಿಕೆ ಹಾಕಬಹುದು."

    async def endpoint(_: object, request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/translate":
            return httpx.Response(
                200, json={"source_language_code": "en-IN", "translated_text": translated}
            )
        return await preview_transport("shield", "English").handle_async_request(request)

    monkeypatch.setenv("SARVAM_API_KEY_LLM", "test-llm")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", endpoint)
    app = _app()
    app.text_area(key="sms").set_value("Private message, never translate me. OTP 654321").run()
    app.button(key="analyze").click().run()
    _approve(app)
    work = app.session_state.work
    view = work.shield("English")
    initial = view.shield
    assert initial and view.can_contribute
    assert not app.session_state.family_card
    app.session_state.family_card = True
    app.selectbox(key="family_target_en-IN").select("kn-IN").run()
    assert len(calls) == 2 and not app.exception
    app.button(key="translate_warning").click().run()
    assert len(calls) == 3 and calls[-1].url.path == "/translate"
    assert json.loads(calls[-1].content)["input"] == catalogue("English")["alert_kyc_phishing"]
    assert b"654321" not in calls[-1].content and b"Private message" not in calls[-1].content
    assert (
        view.shield is initial and view.can_contribute and app.session_state.language == "English"
    )
    assert work.activity.calls == work.budget.counters.spent() == 3
    assert work.activity.recent[0].name == "sarvam-translate:v1"
    assert not app.exception and not app.error
    assert app.session_state.family_card
    url = app.get("link_button")[0].proto.url
    message = parse_qs(urlsplit(url).query)["text"][0]
    image = json.loads(
        next(c for c in app.get("bidi_component") if c.key == "save_warning").proto.json
    )
    assert translated in image["tip"] and image["tip"] in message
    assert catalogue("Kannada")["tip_kyc_phishing"] in message
    assert "1930" in message and "cybercrime.gov.in" in message and "Private message" not in message
    app.selectbox(key="family_target_en-IN").select("ta-IN").run()
    assert (
        translated not in parse_qs(urlsplit(app.get("link_button")[0].proto.url).query)["text"][0]
    )
    app.text_area(key="sms").set_value("Different text").run()
    assert not app.get("link_button") and not work.shield("English").translation
    assert len(calls) == 3


def test_translation_failure_keeps_the_original_sample_shareable() -> None:
    app = _app()
    app.button(key="sample_shield").click().run()
    original = app.get("link_button")[0].proto.url
    view = app.session_state.work.shield("English")
    app.selectbox(key="family_target_en-IN").select("pa-IN").run()
    app.button(key="translate_warning").click().run()
    assert view.translation_error == "translate_error" and not view.translation
    assert app.warning and not app.error and not app.exception
    assert view.preview and view.shield and app.get("link_button")[0].proto.url == original
    app.selectbox(key="family_target_en-IN").select("hi-IN").run()
    assert not view.translation_error and not app.warning
    assert not app.session_state.work.activity.calls


@pytest.mark.parametrize("scenario", get_args(ScenarioId))
@pytest.mark.parametrize("language", LANGUAGES)
async def test_every_drill_sample_matches_its_scenario(
    language: Language, scenario: ScenarioId
) -> None:
    config = Settings()
    work = Workspace(config)
    view = work.training(language, scenario)
    await work.run("drill", view, config)
    assert view.preview and view.sample and view.drill and view.last_turn
    (exchange,) = view.drill.history
    labels = catalogue(language)
    assert exchange.user.message == mask_text(labels["sample_reply_" + scenario])
    assert exchange.assistant.message.endswith(labels["sample_caller_" + scenario])
    assert exchange.safe_actions == ("refused", "verified") and not exchange.mistakes
    with pytest.raises(ValueError):
        await work.run("drill", view, config, "A real reply")
    assert view.drill.turn_count == 1
