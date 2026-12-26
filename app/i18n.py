"""Load bundled interface strings and approved role-play phrases without network calls."""

import json
from functools import cache
from pathlib import Path

from app.languages import LANGUAGES, MIXES, Language


@cache
def catalogue(language: Language) -> dict[str, str]:
    """Load native text plus any overrides for the chosen English mix."""
    if language not in LANGUAGES:
        raise ValueError("Unknown language")
    slug = language.lower().replace(" + english", "_english")
    path = Path(__file__).parent / "locales" / f"{slug}.json"
    labels: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
    if language in MIXES:
        return {**catalogue(MIXES[language]), **labels}
    return labels


def translate(language: Language, key: str) -> str:
    """Return the fixed copy for a known key."""
    return catalogue(language)[key]


def tabs(language: Language) -> list[str]:
    """Map stable mode IDs to visible tab labels."""
    return [translate(language, key) for key in ("shield", "drill", "honeypot")]
