"""End-to-end drill tests against queued, offline Sarvam responses."""

import asyncio
import io
import json
import logging
import wave
from base64 import b64encode
from typing import get_args

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.i18n import catalogue
from app.models.schemas import TranscriptionRequest
from app.modules.drill import (
    MAX_TURNS,
    DrillSession,
    DrillStateError,
    evaluate_session,
    process_turn,
)
from app.prompts.scenarios import (
    FEEDBACK,
    LANGUAGES,
    SCENARIOS,
    DrillLanguage,
    ScenarioId,
)
from app.services.sarvam_client import SarvamClient, SarvamError
from tests.fakes import MockSarvam, wav_bytes

_CHECKS = ("otp", "pin", "upi_id", "aadhaar", "transfer", "refused", "verified", "ended_call")
_LINES: dict[DrillLanguage, str] = {
    lang: catalogue(lang)["sample_caller_upi_collect"] for lang in get_args(DrillLanguage)
}


def _prism(*positive: str) -> dict[str, object]:
    """Return independent probabilities for risks and safe decisions."""
    assert set(positive) <= set(_CHECKS)
    return {
        "answers": {
            key: {"type": "noul", "noul": 0.96 if key in positive else 0.04} for key in _CHECKS
        },
        "usage": {"input_tokens": 42, "output_tokens": 0},
    }


def _chat(reply: str = _LINES["English"], *tactics: str) -> dict[str, object]:
    content = json.dumps({"reply": reply, "tactics": tactics})
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 7},
    }


def _audio() -> dict[str, object]:
    return {"audios": [b64encode(wav_bytes()).decode("ascii")]}


def _queue(api: MockSarvam, *positive: str) -> None:
    api.respond(_prism(*positive))
    api.respond(_chat(_LINES["English"], "Urgency"))
    api.respond(_audio())


@pytest.mark.parametrize("scenario", get_args(ScenarioId))
@pytest.mark.parametrize("language", get_args(DrillLanguage))
async def test_every_scenario_and_language(
    client: SarvamClient, api: MockSarvam, scenario: ScenarioId, language: DrillLanguage
) -> None:
    session = DrillSession(scenario=scenario, language=language)
    spec = SCENARIOS[scenario]
    locale = LANGUAGES[language]
    assert session.opening.startswith(locale.practice_label)
    assert spec.openings[language] in session.opening
    assert session.turn_count == 0 and not session.history and not session.user_mistakes

    api.respond(_prism("refused", "verified"))
    api.respond(_chat(_LINES[language], "Urgency"))
    api.respond(_audio())
    result = await process_turn(session, "No, I will check independently.", client)

    decision, generation, voice = api.requests
    assert decision.url.path == "/v2/systemone"
    assessment = json.loads(decision.content)
    assert set(assessment["questions"]) == set(_CHECKS)
    assert json.loads(assessment["state"])["previous_line"] == session.opening
    assert assessment["model"] == "sarvam-prism"
    assert generation.url.path == "/v2/chat/completions"
    body = json.loads(generation.content)
    assert body["model"] == "sarvam-105b"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert "pattern" not in body["response_format"]["json_schema"]["schema"]["properties"]["reply"]
    system, state = body["messages"]
    assert spec.persona in system["content"] and locale.style in system["content"]
    assert json.loads(state["content"])["learner_actions"] == ["refused", "verified"]
    assert voice.url.path == "/text-to-speech"
    synthesis = json.loads(voice.content)
    assert synthesis["model"] == "bulbul:v4-flash"
    assert synthesis["text"] == result.reply == f"{locale.practice_label} {_LINES[language]}"
    assert synthesis["language_code"] == locale.voice
    assert (
        not result.mocked and result.audio_bytes == wav_bytes() and len(result.reply.split()) < 40
    )
    assert session.turn_count == result.turn_count == 1 and not result.is_complete
    assert session.history[0].assistant.message == result.reply

    report = evaluate_session(session)
    assert report.scam_survival_score == 100 and not report.did_wrong
    assert FEEDBACK[language]["verified"] in report.did_right[1]
    assert report.family_safe_word_card == locale.family_card
    assert report.tactics_used == tuple(dict.fromkeys((*spec.opening_tactics, "Urgency")))


def test_session_defaults_and_strict_validation() -> None:
    first = DrillSession.model_validate({"scenario": "digital_arrest", "language": " hinglish "})
    second = DrillSession(scenario="digital_arrest")
    assert first.language == "Hinglish" and second.language == "English"
    assert first.session_id.version == 4 and first.session_id != second.session_id
    with pytest.raises(DrillStateError, match="Complete a turn"):
        evaluate_session(first)
    for invalid in ({"scenario": "other"}, {"language": "Latin"}, {"turn_count": 7}):
        with pytest.raises(ValidationError):
            DrillSession.model_validate({"scenario": "digital_arrest", **invalid})


async def test_credentials_are_masked_and_card_is_shareable(
    client: SarvamClient, api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    session = DrillSession(scenario="kyc_urgent")
    raw = (
        "My OTP is 987654, PIN १२३४, UPI ID demo.user@sample, "
        "Aadhaar 1111 2222 3333. I agree to send money."
    )
    _queue(api, "otp", "pin", "upi_id", "aadhaar", "transfer")
    await process_turn(session, raw, client)
    assert session.user_mistakes == ("otp", "pin", "upi_id", "aadhaar", "transfer")
    masked = session.history[0].user.message
    assert all(
        token in masked
        for token in ("[SIX_DIGITS]", "[FOUR_DIGITS]", "[HANDLE]", "[TWELVE_DIGITS]")
    )
    outgoing = [json.loads(request.content) for request in api.requests]
    assert json.loads(outgoing[0]["state"])["learner_reply"] == masked
    assert masked not in str(outgoing[1:])
    card = evaluate_session(session)
    assert card.scam_survival_score == 0 and len(card.did_wrong) == 5
    assert card.family_safe_word_card.startswith("Family Safe-Word Card")
    assert (
        "privately" in card.family_safe_word_card and "saved number" in card.family_safe_word_card
    )
    assert str(session.session_id) not in card.family_safe_word_card
    visible = str(outgoing) + session.model_dump_json() + card.model_dump_json() + caplog.text
    assert all(
        secret not in visible for secret in ("987654", "१२३४", "demo.user", "1111", "2222", "3333")
    )


@pytest.mark.parametrize(
    "reply",
    [
        "My made-up OTP is 000000",
        "Yes sir, the OTP is 000000",
        "Here's my OTP: [SIX_DIGITS]",
        "OTP = 000 000",
        "000000 is my one-time password.",
        "My one time code is 0000",
        "Mera OTP 000000 hai",
        "मेरा ओटीपी ०००००० है।",
        "ನನ್ನ ಒಟಿಪಿ ೦೦೦೦೦೦",
        "My test OTP is zero zero zero zero zero zero",
    ],
)
async def test_masked_otp_disclosure_even_when_prism_misses_it(
    client: SarvamClient, api: MockSarvam, reply: str
) -> None:
    session = DrillSession(scenario="kyc_urgent")
    _queue(api)
    await process_turn(session, reply, client)
    assert session.user_mistakes == ("otp",)
    score = evaluate_session(session)
    assert score.scam_survival_score == 75 and len(score.did_wrong) == 1
    assert not score.did_right
    masked = session.history[0].user.message
    assert not any(c.isdecimal() for c in masked) and "zero" not in masked
    assert json.loads(json.loads(api.requests[0].content)["state"])["learner_reply"] == masked
    assert all(masked not in request.content.decode() for request in api.requests[1:])


@pytest.mark.parametrize(
    "reply",
    [
        "I won't give you my OTP 000000.",
        "Never share an OTP like 000000.",
        'The caller said "my OTP is 000000".',
        "If my OTP is 000000, should I tell you?",
        "Is my OTP 000000?",
        "My OTP is not 000000.",
        "My reference is 000000, not my OTP.",
        "My PIN is 000000.",
        "I won't share my OTP. My postcode is 000000.",
        "[SIX_DIGITS]",
        "मेरा ओटीपी नहीं बताऊंगा।",
    ],
)
async def test_no_automatic_otp_penalty_for_non_disclosures(
    client: SarvamClient, api: MockSarvam, reply: str
) -> None:
    session = DrillSession(scenario="kyc_urgent")
    _queue(api)
    await process_turn(session, reply, client)
    assert not session.user_mistakes and evaluate_session(session).scam_survival_score == 100


async def test_spoken_disclosure_deducted_once_when_both_checks_detect_it(
    client: SarvamClient, api: MockSarvam
) -> None:
    session = DrillSession(scenario="kyc_urgent")
    api.respond({"transcript": "My OTP is 000000", "language_code": "en-IN"})
    _queue(api, "otp")
    await process_turn(session, wav_bytes(), client)
    assert session.history[0].user.message == "My OTP is [SIX_DIGITS]"
    assert session.user_mistakes == ("otp",)
    assert evaluate_session(session).scam_survival_score == 75


@pytest.mark.parametrize(
    ("label", "score"),
    [("otp", 75), ("pin", 75), ("upi_id", 95), ("aadhaar", 85), ("transfer", 70)],
)
async def test_per_mistake_feedback_and_scores(
    client: SarvamClient, api: MockSarvam, label: str, score: int
) -> None:
    session = DrillSession(scenario="upi_collect")
    _queue(api, label)
    await process_turn(session, "Simulated response", client)
    report = evaluate_session(session)
    assert session.user_mistakes == (label,)
    assert report.scam_survival_score == score
    assert FEEDBACK["English"][label] in report.did_wrong[0]
    assert report.tactics_used == ("Urgency",)
    assert not report.did_right
    assert evaluate_session(session) == report
    assert len(api.requests) == 3


async def test_saaras_transcription_mock_voice_and_no_transcript_cache(
    api: MockSarvam, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    config = settings.model_copy(update={"mock_tts": True})
    caplog.set_level(logging.INFO, logger="app.services.sarvam_client")
    reply = TranscriptionRequest(audio=b"OggS-test", audio_format="opus")
    transcript: dict[str, object] = {
        "transcript": "PIN one two three four",
        "language_code": "en-IN",
    }
    async with SarvamClient(config, transport=api) as client:
        for index in range(2):
            session = DrillSession(scenario="kyc_urgent")
            api.respond(transcript)
            if index == 0:
                api.respond(_prism("pin"))
                api.respond(_chat(_LINES["English"], "Urgency"))
            result = await process_turn(session, reply, client)
            assert result.mocked and session.history[0].user.message == "PIN [SPOKEN_CODE]"
            with wave.open(io.BytesIO(result.audio_bytes), "rb") as wav:
                assert wav.getnframes() > 0 and not any(wav.readframes(wav.getnframes()))
    assert caplog.messages.count("MOCK_TTS active") == 2
    assert [r.url.path for r in api.requests] == [
        "/speech-to-text",
        "/v2/systemone",
        "/v2/chat/completions",
        "/speech-to-text",
    ]
    assert b"saaras:v4" in api.requests[0].content and b"audio/ogg" in api.requests[0].content
    assert b"one two three four" not in api.requests[1].content


async def test_hang_up_ends_call_without_an_additional_request(
    client: SarvamClient, api: MockSarvam
) -> None:
    session = DrillSession(scenario="digital_arrest")
    api.respond(_prism("refused", "ended_call"))
    api.respond(_chat("The practice call is over."))
    api.respond(_audio())
    result = await process_turn(session, "I refuse and will hang up.", client)
    assert result.is_complete and session.is_complete
    with pytest.raises(DrillStateError):
        await process_turn(session, b"never upload this", client)
    report = evaluate_session(session)
    assert report.tactics_used == ("Authority", "Fear")
    assert "end, block" in report.did_right[1]
    with pytest.raises(ValidationError, match="ended the call"):
        session.history += session.history
    assert session.turn_count == 1
    assert len(api.requests) == 3


async def test_six_turn_limit_is_atomic_and_history_round_trips(
    settings: Settings, api: MockSarvam
) -> None:
    session = DrillSession(scenario="digital_arrest")
    config = settings.model_copy(update={"enable_cache": False})
    async with SarvamClient(config, transport=api) as client:
        for _ in range(MAX_TURNS):
            _queue(api, "transfer")
        results = await asyncio.gather(
            *(process_turn(session, "Simulated response", client) for _ in range(MAX_TURNS + 1)),
            return_exceptions=True,
        )
    assert sum(isinstance(value, DrillStateError) for value in results) == 1
    assert session.turn_count == MAX_TURNS == len(session.history) == 6 and session.is_complete
    assert len(api.requests) == 18
    previous = json.loads(json.loads(api.requests[3].content)["state"])["previous_line"]
    assert previous == session.history[0].assistant.message
    final_state = json.loads(json.loads(api.requests[-2].content)["messages"][1]["content"])
    assert final_state["turn"] == 6 and len(final_state["previous_lines"]) == 5
    saved = session.model_dump_json(round_trip=True)
    restored = DrillSession.model_validate_json(saved)
    assert restored.session_id == session.session_id and restored.turn_count == 6
    assert len(restored.user_mistakes) == 6
    report = evaluate_session(restored)
    assert report.scam_survival_score == 0 and len(report.did_wrong) == 6
    assert report.tactics_used == ("Authority", "Fear", "Urgency")
    assert report.did_wrong[-1].startswith("6 · ")
    with pytest.raises(ValidationError):
        restored.history += (restored.history[-1],)


@pytest.mark.parametrize(
    ("line", "tactic"),
    [
        ("word " * 38, "Urgency"),  # Two-word label would make forty words.
        ("An example account 1234", "Urgency"),
        ("An OTP request.", "Urgency"),
        ("Visit example.org", "Urgency"),
        ("ನಮಸ್ಕಾರ", "Urgency"),
        ("The sale is closing.", "Authority"),  # Outside this scenario.
        ("The sale is closing.", "Unknown"),
    ],
)
async def test_invalid_actor_output_never_reaches_speech(
    client: SarvamClient, api: MockSarvam, line: str, tactic: str
) -> None:
    session = DrillSession(scenario="upi_collect")
    api.respond(_prism())
    api.respond(_chat(line, tactic))
    with pytest.raises(SarvamError, match="structured response"):
        await process_turn(session, "I need time.", client)
    assert not session.history and len(api.requests) == 2


async def test_mixed_drill_rejects_unsafe_content_before_retry_and_speech(
    client: SarvamClient, api: MockSarvam
) -> None:
    session = DrillSession(scenario="kyc_urgent", language="Telugu + English")
    rejected = "నాకు OTP చెప్పండి."
    approved = "ఇవాళ నాకు time చాలా తక్కువగా ఉంది."
    api.respond(_prism("refused"))
    api.respond(_chat(rejected, "Urgency"))
    api.respond(_chat(approved, "Urgency"))
    api.respond(_audio())
    turn = await process_turn(session, "I refuse.", client)
    assert session.turn_count == 1 and turn.reply.endswith(approved)
    assert len(api.requests) == 4
    assert all(rejected not in request.content.decode() for request in api.requests)
    assert rejected not in session.model_dump_json()
    assert json.loads(api.requests[-1].content)["text"] == turn.reply


async def test_empty_or_invalid_replies_do_not_advance(
    client: SarvamClient, api: MockSarvam
) -> None:
    session = DrillSession(scenario="kyc_urgent")
    with pytest.raises(ValueError):
        await process_turn(session, "  ", client)
    with pytest.raises(ValueError):
        await process_turn(session, b"", client)
    assert not api.requests
    api.respond({"transcript": "", "language_code": None})
    with pytest.raises(ValueError, match="clearer voice"):
        await process_turn(session, b"quiet", client)
    assert len(api.requests) == 1 and not session.history


async def test_incomplete_assessment_is_not_scored_as_safe(
    client: SarvamClient, api: MockSarvam
) -> None:
    session = DrillSession(scenario="kyc_urgent")
    api.respond(
        {
            "answers": {"otp": {"type": "noul", "noul": 0.1}},
            "usage": {"input_tokens": 12, "output_tokens": 0},
        }
    )
    with pytest.raises(SarvamError):
        await process_turn(session, "Simulated response", client)
    assert not session.history and len(api.requests) == 1


async def test_tts_failure_and_retry_commit_only_one_turn(
    client: SarvamClient, api: MockSarvam
) -> None:
    session = DrillSession(scenario="upi_collect")
    api.respond(_prism("transfer"))
    api.respond(_chat(_LINES["English"], "Urgency"))
    api.respond({}, 403)
    with pytest.raises(SarvamError):
        await process_turn(session, "I agree to pay.", client)
    assert not session.user_mistakes and not session.history
    api.respond(_audio())
    result = await process_turn(session, "I agree to pay.", client)
    assert result.turn_count == 1 and session.user_mistakes == ("transfer",)
    assert len(api.requests) == 4


async def test_challenge_retry_reopens_final_reply_and_replaces_only_its_score(
    settings: Settings, api: MockSarvam
) -> None:
    session = DrillSession(scenario="family_emergency", difficulty="challenge")
    assert session.turn_limit == 3
    with pytest.raises(DrillStateError):
        session.retry_last()
    async with SarvamClient(
        settings.model_copy(update={"enable_cache": False}), transport=api
    ) as client:
        for action in ("upi_id", "verified", "transfer"):
            _queue(api, action)
            await process_turn(session, "Made-up reply", client)
        assert session.is_complete and evaluate_session(session).scam_survival_score == 65
        system = json.loads(api.requests[-2].content)["messages"][0]["content"]
        assert "end the scene now" in system
        assert DrillSession.model_validate_json(
            session.model_dump_json(round_trip=True)
        ).is_complete
        with pytest.raises(ValidationError, match="turn limit"):
            session.history += session.history[:1]
        with pytest.raises(DrillStateError):
            await process_turn(session, "Another turn", client)
        async with session._lock:
            with pytest.raises(DrillStateError):
                session.retry_last()
        session.retry_last()
        assert not session.is_complete and session.turn_count == 2 and session.retrying
        with pytest.raises(DrillStateError):
            session.retry_last()
        assert evaluate_session(session).scam_survival_score == 95
        _queue(api, "refused")
        await process_turn(session, "I refuse.", client)
    assert session.is_complete and not session.retrying and session.user_mistakes == ("upi_id",)
    assert evaluate_session(session).scam_survival_score == 95 and len(api.requests) == 12


async def test_ending_call_early_allows_retry_and_failed_replacement_is_atomic(
    client: SarvamClient, api: MockSarvam
) -> None:
    session = DrillSession(scenario="electricity", difficulty="guided")
    _queue(api, "ended_call")
    await process_turn(session, "I will hang up", client)
    assert session.is_complete and session.turn_limit == MAX_TURNS
    assert "beginner" in json.loads(api.requests[1].content)["messages"][0]["content"]
    session.retry_last()
    api.respond({}, 403)
    with pytest.raises(SarvamError):
        await process_turn(session, "Let me check", client)
    assert session.retrying and not session.history and not session.is_complete
    with pytest.raises(ValidationError):
        session.difficulty = "standard"
    with pytest.raises(ValidationError):
        DrillSession.model_validate({"scenario": "job_scam", "difficulty": "unknown"})
