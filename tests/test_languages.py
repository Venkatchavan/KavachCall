"""Check language coverage, script selection, sharing boundaries and mock voice routing."""

import json
from string import Formatter
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import ValidationError

from app.community import PRACTICE, Warning
from app.i18n import catalogue, tabs
from app.languages import (
    LANGUAGES,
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
from tests.test_shield import _audio_reply, _decisions, _warning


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
    api.respond(_warning(statement))
    api.respond(_audio_reply())
    result = await Shield(client).analyze(
        ShieldRequest(source=SMS, language_code=VOICES[language], mix_english=language in MIXES)
    )
    assert result.explanation == statement
    _, chat, voice = api.requests
    assert style(language) in json.loads(chat.content)["messages"][0]["content"]
    payload = json.loads(voice.content)
    assert payload["text"] == statement and payload["language_code"] == VOICES[language]


async def test_mixed_language_verification_before_speech(
    client: SarvamClient, api: MockSarvam
) -> None:
    api.respond(_decisions())
    api.respond(_warning(catalogue("Telugu")["sample_warning"]))
    with pytest.raises(SarvamError):
        await Shield(client).analyze(
            ShieldRequest(source=SMS, language_code="te-IN", mix_english=True)
        )
    assert len(api.requests) == 2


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
