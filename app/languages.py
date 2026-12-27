"""A shared language registry for prompts, display text and spoken feedback."""

import unicodedata
from typing import Literal, get_args

Language = Literal[
    "English",
    "Kannada",
    "Hindi",
    "Telugu",
    "Tamil",
    "Malayalam",
    "Gujarati",
    "Bengali",
    "Kanglish",
    "Hinglish",
    "Telugu + English",
    "Tamil + English",
    "Malayalam + English",
    "Gujarati + English",
    "Bengali + English",
]
VoiceCode = Literal["en-IN", "kn-IN", "hi-IN", "te-IN", "ta-IN", "ml-IN", "gu-IN", "bn-IN"]
TranslationCode = Literal[VoiceCode, "mr-IN", "pa-IN", "od-IN"]
LANGUAGES: tuple[Language, ...] = get_args(Language)
MIXES: dict[Language, Language] = {
    "Kanglish": "Kannada",
    "Hinglish": "Hindi",
    "Telugu + English": "Telugu",
    "Tamil + English": "Tamil",
    "Malayalam + English": "Malayalam",
    "Gujarati + English": "Gujarati",
    "Bengali + English": "Bengali",
}
NAMES = {
    "English": "English",
    "Kannada": "ಕನ್ನಡ",
    "Hindi": "हिन्दी",
    "Telugu": "తెలుగు",
    "Tamil": "தமிழ்",
    "Malayalam": "മലയാളം",
    "Gujarati": "ગુજરાતી",
    "Bengali": "বাংলা",
}
CODES: dict[Language, VoiceCode] = {
    "English": "en-IN",
    "Kannada": "kn-IN",
    "Hindi": "hi-IN",
    "Telugu": "te-IN",
    "Tamil": "ta-IN",
    "Malayalam": "ml-IN",
    "Gujarati": "gu-IN",
    "Bengali": "bn-IN",
}
VOICES = {lang: CODES[MIXES.get(lang, lang)] for lang in LANGUAGES}
OUTPUT_LANGUAGES = {(voice, lang in MIXES): lang for lang, voice in VOICES.items()}
_BASE_SCRIPTS = {**{name: name for name in CODES}, "English": "Latin", "Hindi": "Devanagari"}
SCRIPTS = {lang: _BASE_SCRIPTS[MIXES.get(lang, lang)] for lang in LANGUAGES}
TRANSLATION_SCRIPTS: dict[TranslationCode, str] = {
    **{code: SCRIPTS[lang] for lang, code in CODES.items()},
    "mr-IN": "Devanagari",
    "pa-IN": "Gurmukhi",
    "od-IN": "Oriya",  # Unicode character names use the historical script name.
}

# Give the model an instruction in the target script even when the input is in English.
MIX_INSTRUCTIONS: dict[Language, str] = {
    "Kanglish": "ಕನ್ನಡದಲ್ಲಿ ಬರೆಯಿರಿ. ಪ್ರತಿ ವಾಕ್ಯದಲ್ಲೂ ಕೆಲವು English ಪದಗಳನ್ನು ಸೇರಿಸಿ.",
    "Hinglish": "हिंदी में लिखें। हर वाक्य में कुछ English शब्द मिलाएँ।",
    "Telugu + English": "తెలుగులో రాయండి. ప్రతి వాక్యంలో కొన్ని English పదాలు కలపండి.",
    "Tamil + English": "தமிழில் எழுதுங்கள். ஒவ்வொரு வாக்கியத்திலும் சில English சொற்களைக் கலக்கவும்.",
    "Malayalam + English": "മലയാളത്തിൽ എഴുതുക. ഓരോ വാക്യത്തിലും ചില English വാക്കുകൾ ചേർക്കുക.",
    "Gujarati + English": "ગુજરાતીમાં લખો. દરેક વાક્યમાં થોડા English શબ્દો ઉમેરો.",
    "Bengali + English": "বাংলায় লিখুন। প্রতিটি বাক্যে কিছু English শব্দ মেশান।",
}


def has_script(text: str, script: str) -> bool:
    """Look for letters of a requested script, including in mixed-language text."""
    prefix = script.upper() + " "
    return any(c.isalpha() and unicodedata.name(c, "").startswith(prefix) for c in text)


def display_name(language: Language) -> str:
    """Include the script so readers can switch languages from any interface."""
    base = MIXES.get(language, language)
    label = NAMES[base]
    if language == "English":
        return label
    if language in ("Hinglish", "Kanglish"):
        return f"{label} + English ({language})"
    return f"{label} · {language}"


def style(language: Language) -> str:
    """Describe exactly which script and spoken mix to use for a model prompt."""
    name, script = MIXES.get(language, language), SCRIPTS[language]
    if language == "English":
        return "conversational Indian English"
    if language in MIXES:
        return (
            f"{language}, primarily {name} in {script} script with a few "
            f"English words in Latin script per sentence"
        )
    return f"natural {name} in {script} script"
