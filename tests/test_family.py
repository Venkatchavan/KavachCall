"""Family warning cards and live-transport contracts, using only fictional inputs."""

import json

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.usage import LimitReached
from app.family import FAMILY_LANGUAGES, PRACTICE, Warning
from app.i18n import catalogue
from app.languages import (
    LANGUAGES,
    TRANSLATION_SCRIPTS,
    VOICES,
    Language,
    TranslationCode,
    has_script,
)
from app.models.schemas import TranslationRequest, TranslationResult
from app.services.sarvam_client import SarvamClient, SarvamError
from app.ui_session import Workspace
from tests.fakes import MockSarvam, metrics

_KANNADA = "ನಕಲಿ ಸಂದೇಶವು ಖಾತೆ ಮುಚ್ಚುವ ಬೆದರಿಕೆ ಹಾಕಬಹುದು."


@pytest.mark.parametrize("language", LANGUAGES)
def test_only_prepared_alerts_go_to_translate(language: Language) -> None:
    """Neither a user message nor even the helpline number is a translation input."""
    for category in PRACTICE:
        warning = Warning(category, language)
        with pytest.raises(ValidationError):
            warning.request(VOICES[language])
        for target in FAMILY_LANGUAGES:
            if target == VOICES[language]:
                continue
            request = warning.request(target)
            assert request.input == catalogue(language)["alert_" + category]
            assert request.input in warning.message and "1930" not in request.input
            assert request.source_language_code == VOICES[language]
            assert request.target_language_code == target


@pytest.mark.parametrize("target", FAMILY_LANGUAGES)
def test_each_family_language_has_local_advice_and_fixed_contacts(target: TranslationCode) -> None:
    example = {
        "en-IN": "A warning.",
        "kn-IN": "ಎಚ್ಚರಿಕೆ.",
        "hi-IN": "चेतावनी।",
        "ml-IN": "മുന്നറിയിപ്പ്.",
        "ta-IN": "எச்சரிக்கை.",
        "te-IN": "హెచ్చరిక.",
        "gu-IN": "ચેતવણી.",
        "bn-IN": "সতর্কতা।",
        "mr-IN": "सूचना.",
        "od-IN": "ସତର୍କବାଣୀ।",
        "pa-IN": "ਚੇਤਾਵਨੀ।",
    }[target]
    result = TranslationResult(translated_text=example, target_language_code=target)
    for category in PRACTICE:
        card = Warning(category, "English", result)
        for key in (category, "tip_" + category, "fraud", "share"):
            assert has_script(card.labels[key], TRANSLATION_SCRIPTS[target])
        assert card.message.count("1930") == card.message.count("cybercrime.gov.in") == 1
        assert example in card.tip and card.tip in card.message
        with pytest.raises(ValueError):
            card.request("hi-IN")


async def test_translate_retries_caches_and_reports_only_usage(
    client: SarvamClient, api: MockSarvam, caplog: pytest.LogCaptureFixture
) -> None:
    request = Warning("kyc_phishing", "English").request("kn-IN")
    api.respond({}, 429)
    api.respond({"translated_text": _KANNADA, "source_language_code": "en-IN", "request_id": "abc"})
    response = await client.translate(request)
    assert response.translated_text == _KANNADA
    assert await client.translate(request) == response
    assert len(api.requests) == 2
    for sent in api.requests:
        assert sent.url.path == "/translate" and sent.method == "POST"
        assert sent.headers["api-subscription-key"] == "test-llm"
        assert json.loads(sent.content) == {
            "input": request.input,
            "source_language_code": "en-IN",
            "target_language_code": "kn-IN",
            "model": "sarvam-translate:v1",
            "mode": "formal",
        }
    first, cached = metrics(caplog)
    assert first.product == "sarvam-translate:v1" and first.attempts == 2
    assert (first.input_characters, first.output_characters) == (len(request.input), len(_KANNADA))
    assert cached.outcome == "cache_hit" and not cached.attempts
    assert request.input not in caplog.text and _KANNADA not in caplog.text
    api.respond({"translated_text": "सावधान।", "source_language_code": "en-IN"})
    assert (
        await client.translate(Warning("kyc_phishing", "English").request("hi-IN"))
    ).target_language_code == "hi-IN"
    assert len(api.requests) == 3


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"translated_text": _KANNADA, "source_language_code": "hi-IN"},
        {"translated_text": "English only", "source_language_code": "en-IN"},
        {"translated_text": _KANNADA + " fraud.example", "source_language_code": "en-IN"},
        {"translated_text": _KANNADA + " ೧೨೩", "source_language_code": "en-IN"},
        {"translated_text": _KANNADA + "\u202e", "source_language_code": "en-IN"},
        {"translated_text": _KANNADA + "<img>", "source_language_code": "en-IN"},
    ],
)
async def test_bad_translations_are_rejected_and_never_cached(
    bad: dict[str, object], client: SarvamClient, api: MockSarvam
) -> None:
    request = Warning("job_scam", "English").request("kn-IN")
    api.respond(bad)
    with pytest.raises(SarvamError):
        await client.translate(request)
    api.respond({"translated_text": _KANNADA, "source_language_code": "en-IN"})
    assert (await client.translate(request)).translated_text == _KANNADA
    assert len(api.requests) == 2


def test_translate_input_limit() -> None:
    with pytest.raises(ValidationError):
        TranslationRequest(
            input="a" * 2001, source_language_code="hi-IN", target_language_code="en-IN"
        )


async def test_translate_obeys_the_shared_daily_limit(settings: Settings) -> None:
    config = settings.model_copy(update={"daily_credit_limit": 0})
    work = Workspace(config)
    view = work.shield("Hindi")
    await work.run("shield", view, config)
    assert view.shield and view.preview
    with pytest.raises(LimitReached, match="daily"):
        await work.translate_warning(view, config, "pa-IN")
    work.activity.drain()
    assert not work.activity.calls and not view.translation and view.shield
