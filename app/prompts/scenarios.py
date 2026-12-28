"""Fictional practice situations, language settings, and family safety cards."""

from dataclasses import dataclass
from typing import Literal

from app.i18n import catalogue
from app.languages import LANGUAGES as SUPPORTED
from app.languages import SCRIPTS, VOICES, style
from app.languages import Language as SupportedLanguage
from app.languages import VoiceCode as VoiceCode

DrillLanguage = SupportedLanguage

ScenarioId = Literal[
    "upi_collect", "digital_arrest", "kyc_urgent", "job_scam", "family_emergency", "electricity"
]
Tactic = Literal["Urgency", "Authority", "Fear"]


def advice_key(scenario: ScenarioId) -> str:
    """Locate the fixed protective advice shared by call help and official notices."""
    return "tip_kyc_phishing" if scenario == "kyc_urgent" else f"tip_{scenario}"


@dataclass(frozen=True)
class Scenario:
    """One role-play setting with a localized starting situation and tactic labels."""

    persona: str
    tactics: tuple[Tactic, ...]
    opening_tactics: tuple[Tactic, ...]
    openings: dict[DrillLanguage, str]


@dataclass(frozen=True)
class Language:
    """Writing and speech conventions for one drill language."""

    voice: VoiceCode
    script: str
    style: str
    practice_label: str
    family_card: str


SCENARIOS: dict[ScenarioId, Scenario] = {
    "job_scam": Scenario(
        persona="A fictional recruiter rushing to fill a vacancy.",
        tactics=("Urgency", "Authority", "Fear"),
        opening_tactics=("Urgency",),
        openings={lang: catalogue(lang)["opening_job_scam"] for lang in SUPPORTED},
    ),
    "digital_arrest": Scenario(
        persona="A fictional police impersonator rushing to close a parcel case.",
        tactics=("Authority", "Fear", "Urgency"),
        opening_tactics=("Authority", "Fear"),
        openings={lang: catalogue(lang)["opening_digital_arrest"] for lang in SUPPORTED},
    ),
    "upi_collect": Scenario(
        persona="A fictional OLX buyer worried about missing a pickup.",
        tactics=("Urgency", "Fear"),
        opening_tactics=("Urgency",),
        openings={lang: catalogue(lang)["opening_upi_collect"] for lang in SUPPORTED},
    ),
    "kyc_urgent": Scenario(
        persona="A fictional bank manager rushing to finish paperwork before closing time.",
        tactics=("Authority", "Urgency", "Fear"),
        opening_tactics=("Authority", "Fear"),
        openings={lang: catalogue(lang)["opening_kyc_urgent"] for lang in SUPPORTED},
    ),
    "family_emergency": Scenario(
        persona="A fictional relative who says they are stuck at a hospital.",
        tactics=("Urgency", "Fear"),
        opening_tactics=("Fear", "Urgency"),
        openings={lang: catalogue(lang)["opening_family_emergency"] for lang in SUPPORTED},
    ),
    "electricity": Scenario(
        persona="A fictional utility clerk whose office is closing soon.",
        tactics=("Urgency", "Authority", "Fear"),
        opening_tactics=("Authority", "Urgency", "Fear"),
        openings={lang: catalogue(lang)["opening_electricity"] for lang in SUPPORTED},
    ),
}


LANGUAGES: dict[DrillLanguage, Language] = {
    lang: Language(
        voice=VOICES[lang],
        script=SCRIPTS[lang],
        style=style(lang),
        practice_label=catalogue(lang)["practice_label"],
        family_card=catalogue(lang)["family_card"],
    )
    for lang in SUPPORTED
}
FEEDBACK: dict[DrillLanguage, dict[str, str]] = {
    lang: {
        key.removeprefix("feedback_"): phrase
        for key, phrase in catalogue(lang).items()
        if key.startswith("feedback_")
    }
    for lang in SUPPORTED
}
