"""Check language coverage, script selection, sharing boundaries and mock voice routing."""

import json
import re
from string import Formatter
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import ValidationError

from app.community import PRACTICE, Warning
from app.i18n import catalogue, tabs
from app.languages import (
    LANGUAGES,
    MIX_INSTRUCTIONS,
    MIXES,
    SCRIPTS,
    VOICES,
    Language,
    display_name,
    has_script,
    style,
)
from app.models.schemas import ShieldRequest
from app.modules.drill import DrillSession
from app.modules.honeypot import Honeypot
from app.modules.shield import Shield
from app.samples import SCAMMER, SMS
from app.services.sarvam_client import SarvamClient, SarvamError
from tests.fakes import MockSarvam
from tests.test_shield import _audio_reply, _completion, _decisions, _warning


def test_language_menu_and_scenario_coverage() -> None:
    assert len(LANGUAGES) == len({display_name(lang) for lang in LANGUAGES}) == 15
    assert set(LANGUAGES) - set(MIXES) == {
        "English",
        "Kannada",
        "Hindi",
        "Telugu",
        "Tamil",
        "Malayalam",
        "Gujarati",
        "Bengali",
    }
    assert set(MIXES.values()) == set(LANGUAGES) - set(MIXES) - {"English"}
    assert set(VOICES.values()) == {
        "en-IN",
        "kn-IN",
        "hi-IN",
        "te-IN",
        "ta-IN",
        "ml-IN",
        "gu-IN",
        "bn-IN",
    }
    assert PRACTICE == {
        "digital_arrest": "digital_arrest",
        "kyc_phishing": "kyc_urgent",
        "upi_collect": "upi_collect",
        "job_scam": "job_scam",
    }
    with pytest.raises(ValueError):
        Warning("safe", "English")
    with pytest.raises(ValidationError):
        ShieldRequest(source=SMS, language_code="en-IN", mix_english=True)


def _fields(value: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(value) if name}


def _mixed_warning(observation: str, advice: str) -> dict[str, object]:
    return _completion(
        json.dumps({"red_flags": [], "explanation": {"observation": observation, "advice": advice}})
    )


@pytest.mark.parametrize("language", LANGUAGES)
def test_translations_and_family_cards(language: Language) -> None:
    labels = catalogue(language)
    reference = catalogue("English")
    assert labels.keys() == reference.keys()
    assert len(set(tabs(language))) == 3
    for key, text in labels.items():
        assert text.strip() and _fields(text) == _fields(reference[key])
        if language not in MIXES:
            assert has_script(text, SCRIPTS[language]), key
    if language in MIXES:
        base = MIXES[language]
        assert has_script(MIX_INSTRUCTIONS[language], SCRIPTS[language])
        assert VOICES[language] == VOICES[base]
        assert labels["sample_warning"] != catalogue(base)["sample_warning"]
        assert has_script(labels["sample_warning"], "Latin")
    for category, scenario in PRACTICE.items():
        drill = DrillSession(scenario=scenario, language=language)
        assert has_script(drill.opening, SCRIPTS[language]) and SMS not in drill.opening
        card = Warning(category, language)
        url = urlsplit(card.whatsapp)
        assert url.netloc == "wa.me" and url.scheme == "https" and url.path == "/"
        assert parse_qs(url.query) == {"text": [card.message]}
        assert labels["tip_" + category] in card.message and "1930" in card.message
        assert SMS not in card.message and SCAMMER not in card.message
        assert has_script(card.message, SCRIPTS[language])


@pytest.mark.parametrize("language", LANGUAGES)
async def test_shield_speech_receives_selected_language(
    language: Language, client: SarvamClient, api: MockSarvam
) -> None:
    statement = catalogue(language)["sample_warning"]
    api.respond(_decisions("kyc_phishing"))
    if language in MIXES:
        observation, advice = re.split(r"(?<=[.।]) ", statement, maxsplit=1)
        api.respond(_mixed_warning(observation, advice))
    else:
        api.respond(_warning(statement))
    api.respond(_audio_reply())
    result = await Shield(client).analyze(
        ShieldRequest(source=SMS, language_code=VOICES[language], mix_english=language in MIXES)
    )
    assert result.explanation == statement
    _, chat, voice = api.requests
    body = json.loads(chat.content)
    assert style(language) in body["messages"][0]["content"]
    if language in MIXES:
        assert MIX_INSTRUCTIONS[language] in body["messages"][1]["content"]
        schema = body["response_format"]["json_schema"]["schema"]
        assert set(schema["$defs"]["_Sentences"]["required"]) == {"observation", "advice"}
    payload = json.loads(voice.content)
    assert payload["text"] == statement and payload["language_code"] == VOICES[language]


async def test_mixed_language_verification_before_speech(
    client: SarvamClient, api: MockSarvam
) -> None:
    api.respond(_decisions())
    api.respond(_mixed_warning("గడువు తక్కువగా ఉంది.", "సరిచూసుకోండి."))
    api.respond(_mixed_warning("This message seems rushed.", "Verify it separately."))
    with pytest.raises(SarvamError):
        await Shield(client).analyze(
            ShieldRequest(source=SMS, language_code="te-IN", mix_english=True)
        )
    assert [r.url.path for r in api.requests] == [
        "/v2/systemone",
        "/v2/chat/completions",
        "/v2/chat/completions",
    ]


async def test_mixed_warning_retry_validates_before_caching_or_playback(
    client: SarvamClient, api: MockSarvam
) -> None:
    bad = "A single English sentence."
    valid = catalogue("Telugu + English")["sample_warning"]
    api.respond(_decisions("kyc_phishing"))
    api.respond(_warning(bad))
    observation, advice = valid.split(". ", 1)
    api.respond(_mixed_warning(observation, advice.rstrip(".")))
    api.respond(_audio_reply())
    request = ShieldRequest(source=SMS, language_code="te-IN", mix_english=True)
    detector = Shield(client)
    for _ in range(2):
        assert (await detector.analyze(request)).explanation == valid
    _, first, retry, voice = api.requests
    original = json.loads(first.content)["messages"]
    repeated = json.loads(retry.content)["messages"]
    assert repeated[1] == original[1] and repeated[0] != original[0]
    assert bad not in retry.content.decode()
    assert json.loads(voice.content)["text"] == valid


@pytest.mark.parametrize(
    ("language", "label"),
    [("Telugu", "ఓటీపీ"), ("Malayalam", "ഒടിപി"), ("Bengali", "ওটিপি"), ("Gujarati", "ઓટીપી")],
)
async def test_native_code_labels_masked_in_localized_reports(
    language: Language, label: str, client: SarvamClient, api: MockSarvam
) -> None:
    api.respond({}, 403)
    api.respond({}, 403)
    agent = Honeypot(language=language)
    turn = await agent.process_turn(f"{label} 123456", client)
    assert "123456" not in turn.message and all(b"123456" not in r.content for r in api.requests)
    labels = catalogue(language)
    report = agent.generate_1930_report(labels=labels)
    assert labels["portal"] in report and labels["transcript"] in report
    assert "123456" not in report and "[REDACTED]" in report
    assert labels["none"] in report
    assert len(agent.generate_1930_report(brief=True, labels=labels)) <= 500
