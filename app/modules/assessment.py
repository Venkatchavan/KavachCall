"""Explain observable cues and defer conflicting predictions to independent checks."""

import re

from app.core.privacy import mask_text
from app.i18n import catalogue
from app.languages import Language
from app.models.schemas import ChoiceAnswer, ReviewReason, ScamCategory, ShieldExplanation, Signal

# The model selects signs. Only the app's translations of these keys can be shown.
FLAG_KEYS = (
    "Urgency",
    "Threats",
    "Impersonation",
    "Secrecy",
    "Payment request",
    "Credential request",
    "Phishing link",
    "Remote access",
    "Reward lure",
    "flag_freeze",
    "flag_link",
)

# Labels describe terms in masked evidence, never a conclusion about the sender.
_TERMS: dict[Signal, re.Pattern[str]] = {
    "has_link": re.compile(r"\[LINK\]"),
    "has_code": re.compile(
        r"\b(?:otp|pin)\b|one[- ]time (?:password|code)|ओटीपी|पिन|ಒಟಿಪಿ|ಪಿನ್|ఓటీపీ|పిన్|"
        r"ஓடிபி|பின் எண்|ഒടിപി|പിൻ നമ്പർ|ઓટીપી|પિન|ওটিপি|পিন",
        re.I,
    ),
    "has_payment": re.compile(
        r"\b(?:upi|pay|payment|transfer|fees?|deposit)\b|₹|भुगतान|पैसे|ಹಣ|ಪಾವತಿ|చెల్లి|డబ్బు|"
        r"பணம்|கட்டணம்|പണം|പേയ്മെന്റ്|ચૂકવ|પૈસા|টাকা|পেমেন্ট",
        re.I,
    ),
    "has_deadline": re.compile(
        r"\b(?:urgent|immediately|today|expires?|minutes?)\b|तुरंत|आज ही|ನಿಮಿಷ|ತಕ್ಷಣ|వెంటనే|"
        r"నిమిష|உடனே|நிமிட|ഉടൻ|മിനിറ്റ്|તાત્કાલિક|મિનિટ|এখনই|মিনিট",
        re.I,
    ),
}
_CONTACT = re.compile(
    r"\[(?:LINK|HANDLE|REDACTED|FOUR_DIGITS|SIX_DIGITS|TWELVE_DIGITS|SPOKEN_CODE)\]"
    r"|(?:\d[\s().-]*){4}|[<>@]|[\u202a-\u202e\u2066-\u2069]"
)


def signals(text: str) -> list[Signal]:
    """Extract only fixed labels, in a stable order, without retaining passages."""
    return [name for name, pattern in _TERMS.items() if pattern.search(text)]


def risk_warning(
    category: ScamCategory, flags: list[str], clues: list[Signal], language: Language
) -> ShieldExplanation:
    """Use reviewed wording for high risk, even if the independent writer reassures.

    Choose the more specific KYC warning only when the input itself contains
    both a link and a deadline. Do not render arbitrary flag text as a second
    channel for instructions or reassurance.
    """
    labels = catalogue(language)
    key = "tip_" + category
    if category == "kyc_phishing" and "has_link" in clues and "has_deadline" in clues:
        key = "sample_warning"
    return ShieldExplanation(
        explanation=labels[key],
        red_flags=[labels[name] for name in dict.fromkeys(flags) if name in FLAG_KEYS],
    )


def review_reason(
    score: float, category: ChoiceAnswer, warning: ShieldExplanation
) -> ReviewReason | None:
    """Decide when to withhold a verdict, separately from the provider's raw score."""
    for text in (warning.explanation, *warning.red_flags):
        if _CONTACT.search(text) or _CONTACT.search(mask_text(text)):
            return "unsafe_output"
    if 0.35 <= score < 0.70:
        return "uncertain"
    if (category.choice == "safe") != (score < 0.35):
        return "conflict"
    if category.choice == "safe" and warning.red_flags:
        return "conflict"
    if category.confidence < 0.55:
        return "uncertain"
    return None
