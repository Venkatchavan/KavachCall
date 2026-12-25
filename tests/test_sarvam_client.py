"""Mocked HTTP contract, caching, routing, and recovery tests."""

import asyncio
import io
import json
import wave
from base64 import b64encode

import httpx
import pytest

from app.config import Settings
from app.models.schemas import (
    BinaryAnswer,
    BinaryQuestion,
    ChatMessage,
    ChatRequest,
    ChoiceQuestion,
    PrismRequest,
    ScoreQuestion,
    SpeechRequest,
    TranscriptionRequest,
)
from app.services.sarvam_client import SarvamClient, SarvamError
from tests.fakes import MockSarvam, metrics, wav_bytes

CHAT = ChatRequest(messages=[ChatMessage(role="user", content="नमस्ते")])
COMPLETION: dict[str, object] = {
    "id": "example",
    "choices": [{"message": {"role": "assistant", "content": "नमस्कार"}}],
    "usage": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16},
}
SPEECH = SpeechRequest(text="வணக்கம்", language_code="ta-IN")


async def test_chat_deduplicates_concurrent_requests(
    client: SarvamClient, api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    api.respond(COMPLETION)
    replies = await asyncio.gather(*(client.chat(CHAT) for _ in range(5)))
    assert all(reply.text == "नमस्कार" for reply in replies)
    (request,) = api.requests
    assert request.method == "POST"
    assert request.url == "https://api.sarvam.ai/v2/chat/completions"
    assert request.headers["api-subscription-key"] == "test-llm"
    assert json.loads(request.content) == {
        "model": "sarvam-105b",
        "messages": [{"role": "user", "content": "नमस्ते"}],
        "max_tokens": 1024,
    }
    first, *hits = metrics(caplog)
    assert first.product == "sarvam-105b" and first.attempts == 1
    assert first.input_tokens == 12 and first.output_tokens == 4
    assert len(hits) == 4
    assert all(m.outcome == "cache_hit" and m.attempts == 0 for m in hits)
    assert all(m.input_tokens == m.output_tokens == 0 for m in hits)
    assert all(secret not in caplog.text for secret in ("नमस्ते", "नमस्कार", "test-llm"))


async def test_cache_respects_generation_options(client: SarvamClient, api: MockSarvam) -> None:
    api.respond(COMPLETION)
    api.respond(COMPLETION)
    await client.chat(CHAT)
    await client.chat(ChatRequest(messages=CHAT.messages, max_tokens=50))
    assert len(api.requests) == 2


async def test_cache_can_be_disabled(settings: Settings, api: MockSarvam) -> None:
    config = settings.model_copy(update={"enable_cache": False})
    async with SarvamClient(config, transport=api) as client:
        for _ in range(2):
            api.respond(COMPLETION)
            await client.chat(CHAT)
    assert len(api.requests) == 2


async def test_prism_uses_decisions_not_chat(
    client: SarvamClient, api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    request = PrismRequest(
        state="A support message",
        questions={
            "urgent": BinaryQuestion(instructions="Is this urgent?"),
            "intent": ChoiceQuestion(
                instructions="Identify the topic", criteria={"help": "Help", "other": "Other"}
            ),
            "level": ScoreQuestion(instructions="Rate urgency", criteria=["low", "high"]),
        },
    )
    api.respond(
        {
            "model": "sarvam-prism",
            "answers": {
                "urgent": {"type": "noul", "noul": 0.1},
                "intent": {
                    "type": "choice",
                    "choice": "help",
                    "confidence": 0.8,
                    "probabilities": {"help": 0.9, "other": 0.1},
                },
                "level": {
                    "type": "score",
                    "score": 0.1,
                    "confidence": 0.8,
                    "probabilities": {"0": 0.9, "1": 0.1},
                    "legend": {"0": "low", "1": "high"},
                },
            },
            "usage": {"input_tokens": 20, "output_tokens": 0},
        }
    )
    result = await client.decide(request)
    assert result.answers["urgent"] == BinaryAnswer(type="noul", noul=0.1)
    assert result == await client.decide(request)
    (sent,) = api.requests
    assert sent.url.path == "/v2/systemone"
    assert sent.headers["api-subscription-key"] == "test-llm"
    assert json.loads(sent.content) == {"model": "sarvam-prism", **request.model_dump()}
    assert metrics(caplog)[0].input_tokens == 20


async def test_transcription_includes_audio_in_cache_key(
    client: SarvamClient, api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    for clip, transcript in [(b"clip-one", "हैलो"), (b"clip-two", "नमस्ते")]:
        api.respond({"transcript": transcript, "language_code": "hi-IN", "request_id": "abc"})
        request = TranscriptionRequest(audio=clip, language_code="hi-IN", mode="codemix")
        result = await client.speech_to_text(request)
        assert result.transcript == transcript
        assert await client.speech_to_text(request) == result
        sent = api.requests[-1]
        assert sent.url.path == "/speech-to-text"
        assert sent.headers["api-subscription-key"] == "test-voice"
        assert sent.headers["content-type"].startswith("multipart/form-data")
        assert all(value in sent.content for value in (b"saaras:v4", b"codemix", b"hi-IN", clip))
    assert len(api.requests) == 2
    assert metrics(caplog)[0].output_characters == len("हैलो")


async def test_synthesis_decodes_and_caches_binary_audio(
    client: SarvamClient, api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    audio = wav_bytes()
    api.respond({"audios": [b64encode(audio).decode("ascii")]})
    result = await client.text_to_speech(SPEECH)
    assert not result.mocked and result.audio == audio
    assert await client.text_to_speech(SPEECH) == result
    (sent,) = api.requests
    assert sent.url.path == "/text-to-speech"
    assert sent.headers["api-subscription-key"] == "test-voice"
    assert json.loads(sent.content) == {
        "model": "bulbul:v4-flash",
        "text": "வணக்கம்",
        "language_code": "ta-IN",
        "speaker": "shubh_enhi_ads",
        "output_audio_codec": "wav",
    }
    live, hit = metrics(caplog)
    assert live.input_characters == len(SPEECH.text)
    assert hit.input_characters == 0 and hit.outcome == "cache_hit"


async def test_mock_speech_is_playable_without_any_key(
    api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    async with SarvamClient(Settings(), transport=api) as client:
        result = await client.text_to_speech(SPEECH)
    assert result.mocked and not api.requests
    with wave.open(io.BytesIO(result.audio), "rb") as wav:
        assert wav.getnframes() > 0
        assert not any(wav.readframes(wav.getnframes()))
    (entry,) = metrics(caplog)
    assert entry.outcome == "mock" and entry.input_characters == 0


async def test_missing_credentials_are_product_specific(api: MockSarvam) -> None:
    async with SarvamClient(Settings(), transport=api) as client:
        with pytest.raises(SarvamError, match="SARVAM_API_KEY_LLM"):
            await client.chat(CHAT)
        with pytest.raises(SarvamError, match="SARVAM_API_KEY_VOICE"):
            await client.speech_to_text(TranscriptionRequest(audio=b"audio"))
    assert not api.requests


async def test_retry_then_success(
    client: SarvamClient, api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    api.respond({}, 429)
    api.respond({}, 502)
    api.respond(COMPLETION)
    reply = await client.chat(CHAT)
    assert reply.text == "नमस्कार"
    assert len(api.requests) == 3
    (entry,) = metrics(caplog)
    assert entry.attempts == 3 and entry.status_code == 200 and entry.outcome == "success"


@pytest.mark.parametrize(
    ("status", "attempts"), [(429, 3), (500, 3), (503, 3), (400, 1), (403, 1), (422, 1)]
)
async def test_safe_fallback_and_failures_are_never_cached(
    client: SarvamClient,
    api: MockSarvam,
    caplog: pytest.LogCaptureFixture,
    status: int,
    attempts: int,
) -> None:
    for _ in range(attempts):
        api.respond({"error": "private server details"}, status)
    with pytest.raises(SarvamError) as caught:
        await client.chat(CHAT)
    assert caught.value.status_code == status
    assert "private" not in str(caught.value) + caplog.text
    assert len(api.requests) == attempts
    (entry,) = metrics(caplog)
    assert entry.outcome == "error" and entry.attempts == attempts
    api.respond(COMPLETION)
    assert (await client.chat(CHAT)).text == "नमस्कार"


async def test_invalid_response_and_transport_error(client: SarvamClient, api: MockSarvam) -> None:
    api.responses.append(httpx.ReadTimeout("private details"))
    with pytest.raises(SarvamError, match="Could not reach"):
        await client.chat(CHAT)
    api.respond({"choices": []})
    with pytest.raises(SarvamError, match="invalid response"):
        await client.chat(CHAT)
    api.respond({"audios": ["%%invalid%%"]})
    with pytest.raises(SarvamError, match="invalid response"):
        await client.text_to_speech(SPEECH)
    assert len(api.requests) == 3
