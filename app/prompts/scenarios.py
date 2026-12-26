"""Fictional practice situations, language settings, and family safety cards."""

from dataclasses import dataclass
from typing import Literal

from app.i18n import catalogue
from app.languages import LANGUAGES as SUPPORTED
from app.languages import SCRIPTS, VOICES, style
from app.languages import Language as SupportedLanguage
from app.languages import VoiceCode as VoiceCode

DrillLanguage = SupportedLanguage

ScenarioId = Literal["digital_arrest", "upi_collect", "kyc_urgent", "job_scam"]
Tactic = Literal["Urgency", "Authority", "Fear"]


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
        persona="A fictional recruiter offering a job with a suspicious advance fee.",
        tactics=("Urgency", "Authority", "Fear"),
        opening_tactics=("Urgency",),
        openings={lang: catalogue(lang)["opening_job_scam"] for lang in SUPPORTED},
    ),
    "digital_arrest": Scenario(
        persona=(
            "A fictional police or CBI impersonator claiming a parcel of illegal goods was seized."
        ),
        tactics=("Authority", "Fear", "Urgency"),
        opening_tactics=("Authority", "Fear"),
        openings={lang: catalogue(lang)["opening_digital_arrest"] for lang in SUPPORTED},
    ),
    "upi_collect": Scenario(
        persona=(
            "A fictional OLX buyer misrepresenting a QR or UPI collect request as incoming money."
        ),
        tactics=("Urgency", "Fear"),
        opening_tactics=("Urgency",),
        openings={lang: catalogue(lang)["opening_upi_collect"] for lang in SUPPORTED},
    ),
    "kyc_urgent": Scenario(
        persona=(
            "A fictional bank manager falsely linking a KYC account freeze to disclosing an OTP."
        ),
        tactics=("Authority", "Urgency", "Fear"),
        opening_tactics=("Authority", "Fear"),
        openings={lang: catalogue(lang)["opening_kyc_urgent"] for lang in SUPPORTED},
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
