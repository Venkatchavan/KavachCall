"""Browser-only trusted contacts. This renderer accepts no user or case data."""

from pathlib import Path
from typing import get_args

from streamlit.components.v2 import component

from app.i18n import catalogue
from app.languages import Language
from app.prompts.scenarios import ScenarioId, advice_key

_ROOT = Path(__file__).parent
_book = component(
    "kavach_contacts",
    html='<section class="book"></section>',
    css=(_ROOT / "trusted.css").read_text(encoding="utf-8"),
    js=(_ROOT / "trusted.js").read_text(encoding="utf-8"),
)


def trusted_contacts(language: Language, *, visible: bool, epoch: str) -> None:
    """Send fixed, translated drafts only. The component never returns contact data."""
    labels = catalogue(language)
    _book(
        key="trusted_book",
        data={
            "visible": visible,
            "epoch": epoch,
            "labels": {
                name: value
                for name, value in labels.items()
                if name.startswith("trust_") or name in ("category", "draft", "cancel")
            },
            "topics": [
                {
                    "title": labels[topic],
                    "text": f"Kavach AI · {labels[topic]}\n\n{labels[advice_key(topic)]}\n\n"
                    f"{labels['fraud']} · 1930 · cybercrime.gov.in",
                }
                for topic in get_args(ScenarioId)
            ],
        },
    )
