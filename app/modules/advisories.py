"""Public, read-only sources for protective tips. Never read discovery drafts here."""

import re
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, field_validator

from app.core.usage import today
from app.prompts.scenarios import ScenarioId

REVIEWED = Path(__file__).resolve().parents[1] / "assets" / "reviewed-advisories.json"
WINDOW = timedelta(days=90)
# Only direct publication pages, never homepages, redirects, arbitrary query parameters,
# URL credentials or free text from the search model. IDs also deduplicate language variants.
_SOURCES = {
    "PIB": re.compile(
        r"https://(?:www\.)?pib\.gov\.in/Press(?:ReleasePage|ReleaseIframePage|ReleseDetailm)"
        r"\.aspx\?PRID=([1-9][0-9]{5,7})(?:&(?:lang=[0-9]{1,2}(?:&reg=[0-9]{1,3})?"
        r"|reg=[0-9]{1,3}(?:&lang=[0-9]{1,2})?))?",
        re.ASCII | re.IGNORECASE,
    ),
    "RBI": re.compile(
        r"https://(?:www\.)?rbi\.org\.in/Scripts/BS_PressReleaseDisplay\.aspx\?prid=([1-9][0-9]{3,6})",
        re.ASCII | re.IGNORECASE,
    ),
    "CERT-In": re.compile(
        r"https://www\.cert-in\.org\.in/s2cMainServlet\?VLCODE=(CIAD-20[0-9]{2}-[0-9]{4})"
        r"&pageid=PUBVLNOTES02"
    ),
}


def _source(url: str) -> tuple[str, str]:
    for publisher, pattern in _SOURCES.items():
        if match := pattern.fullmatch(url):
            return publisher, match[1]
    raise ValueError("Expected an official publication link")


class Notice(BaseModel):
    """Only an existing topic, the agency publication date and a direct source URL."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)
    scenario: ScenarioId
    published: date
    url: str

    @field_validator("url")
    @classmethod
    def validate_source(cls, url: str) -> str:
        """Reject unsupported links before they reach even the review prompt."""
        _source(url)
        return url

    @property
    def publisher(self) -> str:
        """Derive attribution from the validated link."""
        return _source(self.url)[0]

    @property
    def key(self) -> str:
        """Return a stable publisher-specific ID for deduplication."""
        return "-".join(_source(self.url))

    def recent(self, day: date) -> bool:
        """Apply the discovery window to both drafts and published alerts."""
        return day - WINDOW < self.published <= day


class ReviewedNotice(Notice):
    """A maintainer has checked the original notice, date and assigned topic."""

    approved_on: date


# Direct educational references, independent of the optional search and approval pipeline.
REFERENCES = (
    Notice(
        scenario="digital_arrest",
        published=date(2026, 12, 27),
        url="https://www.pib.gov.in/PressReleseDetailm.aspx?PRID=2355644&lang=1&reg=3",
    ),
    Notice(
        scenario="electricity",
        published=date(2024, 6, 17),
        url="https://www.pib.gov.in/PressReleasePage.aspx?PRID=2025970&lang=2&reg=48",
    ),
    Notice(
        scenario="kyc_urgent",
        published=date(2024, 2, 2),
        url="https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=57244",
    ),
)
REVIEWED_LIST = TypeAdapter(list[ReviewedNotice])


def public_notices(path: Path = REVIEWED) -> list[Notice]:
    """Fail closed to direct sources if the reviewed artifact is absent or invalid."""
    day = today()
    notices = {item.key: item for item in REFERENCES if item.published <= day}
    try:
        reviewed = REVIEWED_LIST.validate_json(path.read_bytes())
    except (OSError, ValidationError):
        reviewed = []
    for item in reviewed:
        if item.recent(day) and item.published <= item.approved_on <= day:
            notices.setdefault(item.key, item)
    return sorted(notices.values(), key=lambda item: item.published, reverse=True)
