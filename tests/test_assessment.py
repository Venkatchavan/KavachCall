"""Shield withholding rules, fixed evidence labels and benchmark scoring."""

import json

import pytest

from app.config import Settings
from app.core.privacy import mask_text
from app.evaluate import CASES, Case, evaluate, outcome
from app.i18n import catalogue
from app.languages import LANGUAGES, SCRIPTS, Language, has_script
from app.models.schemas import (
    ChoiceAnswer,
    ScamAnalysisResult,
    ScamCategory,
    ShieldExplanation,
    ShieldRequest,
)
from app.modules.assessment import FLAG_KEYS, review_reason, risk_warning, signals
from app.modules.shield import Shield
from app.samples import SMS
from app.services.sarvam_client import SarvamClient
from tests.fakes import MockSarvam
from tests.test_shield import _audio_reply, _completion, _decisions, _warning


@pytest.mark.parametrize(
    ("score", "label", "confidence", "expected"),
    [
        (0.34, "safe", 0.8, None),
        (0.35, "safe", 0.8, "uncertain"),
        (0.699, "job_scam", 0.8, "uncertain"),
        (0.70, "job_scam", 0.8, None),
        (0.96, "safe", 0.8, "conflict"),
        (0.05, "upi_collect", 0.8, "conflict"),
        (0.08, "safe", 0.54, "uncertain"),
        (0.82, "kyc_phishing", 0.55, None),
    ],
)
def test_decision_thresholds(
    score: float, label: str, confidence: float, expected: str | None
) -> None:
    category = ChoiceAnswer(
        type="choice",
        choice=label,
        confidence=confidence,
        probabilities={"safe": 0.1, "other": 0.9},
    )
    warning = ShieldExplanation(
        red_flags=[], explanation="This needs context. Ask a trusted contact."
    )
    assert review_reason(score, category, warning) == expected


@pytest.mark.parametrize("language", LANGUAGES)
def test_each_high_risk_category_has_localized_advice_and_only_known_flags(
    language: Language,
) -> None:
    labels = catalogue(language)
    categories: tuple[ScamCategory, ...] = (
        "kyc_phishing",
        "upi_collect",
        "digital_arrest",
        "job_scam",
    )
    for category in categories:
        warning = risk_warning(category, [*FLAG_KEYS, "Open this link", "Urgency"], [], language)
        assert warning.red_flags == [labels[key] for key in FLAG_KEYS]
        assert warning.explanation == labels["tip_" + category]
        ShieldExplanation.model_validate(
            warning.model_dump(), context={"script": SCRIPTS[language], "language": language}
        )


@pytest.mark.parametrize("language", LANGUAGES)
def test_spoken_caution_is_valid_in_every_language(language: Language) -> None:
    labels = catalogue(language)
    for reason in ("unsafe_output", "uncertain", "conflict"):
        warning = ShieldExplanation(
            red_flags=[], explanation=f"{labels[reason]} {labels['verify_independently']}"
        )
        assert has_script(warning.explanation, SCRIPTS[language])


@pytest.mark.parametrize(
    "text",
    [
        "UPI payment today. Send OTP at https://example.org",
        "तुरंत पैसे और ओटीपी https://example.org",
        "ತಕ್ಷಣ ಪಾವತಿ ಒಟಿಪಿ https://example.org",
        "వెంటనే డబ్బు ఓటీపీ https://example.org",
        "உடனே பணம் ஓடிபி https://example.org",
        "ഉടൻ പണം ഒടിപി https://example.org",
        "તાત્કાલિક પૈસા ઓટીપી https://example.org",
        "এখনই টাকা ওটিপি https://example.org",
    ],
)
def test_matches_are_fixed_observations_without_user_text(text: str) -> None:
    assert signals(mask_text(text)) == ["has_link", "has_code", "has_payment", "has_deadline"]
    assert not signals("Appointment is confirmed.")


@pytest.mark.parametrize(
    ("label", "score", "message", "reason"),
    [
        ("safe", 0.02, "Please check this sender. Verify the claim.", "conflict"),
        ("job_scam", 0.61, "A fee is mentioned. Verify independently.", "uncertain"),
        (
            "job_scam",
            0.96,
            "See https://example.org/check now. Confirm this offer.",
            "unsafe_output",
        ),
        ("job_scam", 0.96, "Call 5555 for details. Confirm this offer.", "unsafe_output"),
    ],
)
async def test_only_fixed_safety_copy_reaches_speech_on_review(
    client: SarvamClient, api: MockSarvam, label: str, score: float, message: str, reason: str
) -> None:
    api.respond(_decisions(label, score))
    api.respond(_warning(message))
    api.respond(_audio_reply())
    request = ShieldRequest(source="Pay a fee today. Click https://example.org")
    shield = Shield(client)
    for _ in range(2):
        result = await shield.analyze(request)
        assert result.review_reason == reason and not result.red_flags
        assert (
            message not in result.explanation and catalogue("English")[reason] in result.explanation
        )
        assert result.signals == ["has_link", "has_payment", "has_deadline"]
        assert json.loads(api.requests[-1].content)["text"] == result.explanation
    assert len(api.requests) == 3


@pytest.mark.parametrize("flags", [[], ["Urgency", "Urgency", "सामान्य अपडेट"]])
async def test_high_risk_hindi_kyc_never_repeats_reassurance_in_text_or_speech(
    client: SarvamClient, api: MockSarvam, flags: list[str]
) -> None:
    misleading = "यह बैंक का सामान्य अपडेट लगता है। आप लिंक खोल सकते हैं।"
    api.respond(_decisions("kyc_phishing", 0.97))
    api.respond(_completion(json.dumps({"red_flags": flags, "explanation": misleading})))
    api.respond(_audio_reply())
    request = ShieldRequest(source=SMS, language_code="hi-IN")
    detector = Shield(client)
    for _ in range(2):
        result = await detector.analyze(request)
        assert result.risk_score == 0.97 and result.category == "kyc_phishing"
        assert result.explanation == catalogue("Hindi")["sample_warning"]
        assert "लिंक न खोलें" in result.explanation and "सामान्य" not in result.model_dump_json()
        assert result.red_flags == ([catalogue("Hindi")["Urgency"]] if flags else [])
        assert json.loads(api.requests[-1].content)["text"] == result.explanation
    assert len(api.requests) == 3


@pytest.mark.parametrize(
    ("expected", "received", "label"),
    [
        ("safe", "job_scam", "false_alarm"),
        ("job_scam", "safe", "missed_scam"),
        ("job_scam", "upi_collect", "wrong_category"),
        ("job_scam", "job_scam", "correct"),
    ],
)
def test_benchmark_keeps_reviews_separate(
    expected: ScamCategory, received: ScamCategory, label: str
) -> None:
    result = ScamAnalysisResult(
        category=received,
        risk_score=0.9,
        red_flags=[],
        explanation="One. Two.",
        audio_bytes=b"audio",
        latency_ms=1,
    )
    case = Case("demo", expected, "Fictional")
    assert outcome(case, result) == label
    result.review_reason = "uncertain"
    assert outcome(case, result) == "review"


async def test_evaluation_exercises_shield_without_sample_fallback(
    settings: Settings, api: MockSarvam
) -> None:
    for index, case in enumerate(CASES):
        api.respond(_decisions(case.expected, 0.02 if case.expected == "safe" else 0.90))
        if not index:
            api.respond({}, 403)
            continue
        api.respond(
            _completion(
                json.dumps(
                    {"red_flags": [], "explanation": catalogue(case.language)["sample_warning"]}
                )
            )
        )
    config = settings.model_copy(update={"enable_cache": False, "mock_tts": True})
    async with SarvamClient(config, transport=api) as client:
        results = await evaluate(Shield(client))
    assert len(api.requests) == len(CASES) * 2
    assert results[CASES[0].name] == "error"
    assert all(results[c.name] == "correct" for c in CASES[1:])
