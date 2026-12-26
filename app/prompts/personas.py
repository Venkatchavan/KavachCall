"""Localized dialogue for composing counter-scam drafts without copying sender data."""

from dataclasses import dataclass
from typing import Literal

from app.i18n import catalogue
from app.languages import LANGUAGES
from app.languages import Language as SupportedLanguage

HoneypotLanguage = SupportedLanguage

PersonaId = Literal["confused_uncle", "tech_novice_auntie"]


@dataclass(frozen=True)
class Lines:
    """Combine a delay with a follow-up, referring only to details already mentioned."""

    delays: tuple[str, ...]
    follow_ups: tuple[str, ...]
    repeat_upi: str | None = None
    repeat_account: str | None = None


@dataclass(frozen=True)
class Persona:
    """Describe the speaker and the phrases available in each language."""

    character: str
    dialogue: dict[HoneypotLanguage, Lines]


def _lines(persona: PersonaId, language: HoneypotLanguage) -> Lines:
    """Use only the selected persona's approved phrases."""
    phrases = catalogue(language)
    uncle = persona == "confused_uncle"
    return Lines(
        delays=tuple(phrases[f"{persona}_delay_{i}"] for i in range(3)),
        follow_ups=tuple(phrases[f"{persona}_follow_{i}"] for i in range(2 if uncle else 3)),
        repeat_upi=phrases["repeat_upi"] if uncle else None,
        repeat_account=phrases["repeat_account"] if uncle else None,
    )


PERSONAS: dict[PersonaId, Persona] = {
    "confused_uncle": Persona(
        character=(
            "You are a chatty, polite retired uncle. You are a little hard of hearing "
            "and often write digits in the wrong order. If payment details came up, "
            "ask for the UPI ID or bank account number to be repeated slowly."
        ),
        dialogue={lang: _lines("confused_uncle", lang) for lang in LANGUAGES},
    ),
    "tech_novice_auntie": Persona(
        character=(
            "You are an auntie unfamiliar with payment apps. You appear to be looking "
            "for the payment screen but the milk boils over or the doorbell rings. "
            "Ask for time without promising or confirming a payment."
        ),
        dialogue={lang: _lines("tech_novice_auntie", lang) for lang in LANGUAGES},
    ),
}
