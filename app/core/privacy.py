"""Best-effort masking on the Kavach host before calling a language model."""

import re
import unicodedata

# Preserve evidence of a possible disclosure without copying its value into the chat.
_HANDLE = re.compile(r"(?<![\w.+-])[\w.+-]+\s*@\s*[\w.-]+")
_NUMBER = re.compile(r"\d(?:[\s.,_()\u2010-\u2015-]*\d)*")
_DIGIT_WORDS = re.compile(
    r"(?<!\w)(?:(?:zero|one|two|three|four|five|six|seven|eight|nine|"
    r"शून्य|एक|दो|तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|"
    r"ಸೊನ್ನೆ|ಒಂದು|ಎರಡು|ಮೂರು|ನಾಲ್ಕು|ಐದು|ಆರು|ಏಳು|ಎಂಟು|ಒಂಬತ್ತು|"
    r"பூஜ்ஜியம்|ஒன்று|இரண்டு|மூன்று|நான்கு|ஐந்து|ஆறு|ஏழு|எட்டு|ஒன்பது|"
    r"సున్నా|ఒకటి|రెండు|మూడు|నాలుగు|ఐదు|ఆరు|ఏడు|ఎనిమిది|తొమ్మిది|"
    r"പൂജ്യം|ഒന്ന്|രണ്ട്|മൂന്ന്|നാല്|അഞ്ച്|ആറ്|ഏഴ്|എട്ട്|ഒമ്പത്|"
    r"શૂન્ય|એક|બે|ત્રણ|ચાર|પાંચ|છ|સાત|આઠ|નવ|"
    r"শূন্য|এক|দুই|তিন|চার|পাঁচ|ছয়|সাত|আট|নয়)"
    r"(?!\w)[\s,-]*){3,}",
    re.IGNORECASE,
)
# Include a URL's path and query. Reset links often carry a private token.
_LINK = re.compile(
    r"""(?i)(?:https?://|upi://|www\.)[^\s<>"'।]+"""
    r"""|(?<![\w@.-])(?:[a-zA-Z0-9-]{1,63}\.)+[a-zA-Z]{2,63}(?![\w@-])(?:[/?#][^\s<>"'।]*)?"""
)
_IDENTIFIER = re.compile(
    r"(?i)(?<![a-z0-9])(?:[a-z]{4}0[a-z0-9]{6}|[a-z]{5}\d{4}[a-z]|sk_[a-z0-9_-]{12,})"
    r"(?![a-z0-9])"
)
_INVISIBLE = re.compile(r"[\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def _number(match: re.Match[str]) -> str:
    """Keep coarse context useful to the Drill classifier without sending the digits."""
    length = sum(char.isdecimal() for char in match.group())
    return {4: "[FOUR_DIGITS]", 6: "[SIX_DIGITS]", 12: "[TWELVE_DIGITS]"}.get(length, "[NUMBER]")


def mask_text(text: str) -> str:
    """Hide likely identifiers, links and codes while preserving a reviewable message."""
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
    text = _LINK.sub("[LINK]", text)
    text = _HANDLE.sub("[HANDLE]", text)
    text = _IDENTIFIER.sub("[REDACTED]", text)
    text = _DIGIT_WORDS.sub("[SPOKEN_CODE] ", text)
    return _NUMBER.sub(_number, text)
