"""Offline Shield corpus and an explicitly opt-in, rate-limited evaluation command."""

import argparse
import asyncio
import csv
import io
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, NamedTuple, Self, get_args

from pydantic import AwareDatetime, TypeAdapter, ValidationError, model_validator

from app.config import Settings
from app.core.cache import content_hash
from app.core.usage import LimitReached, SessionBudget
from app.languages import CODES, VOICES, Language
from app.models.schemas import ScamAnalysisResult, ScamCategory, ShieldRequest, StrictModel
from app.modules.shield import Shield
from app.services.sarvam_client import SarvamClient, SarvamError

_ASSETS = Path(__file__).with_name("assets")
_CORPUS = _ASSETS / "shield-cases.csv"
_REPORT = _ASSETS / "shield-results.json"
Outcome = Literal["correct", "missed_scam", "false_alarm", "wrong_category", "review", "error"]
OUTCOMES: tuple[Outcome, ...] = get_args(Outcome)


class Case(NamedTuple):
    """One invented message and the expected Shield category, assigned before testing."""

    name: str
    expected: ScamCategory
    text: str
    language: Language = "English"


def _load() -> tuple[Case, ...]:
    category = TypeAdapter(ScamCategory)
    language = TypeAdapter(Language)
    with _CORPUS.open(encoding="utf-8", newline="") as file:
        cases = tuple(
            Case(
                row["id"],
                category.validate_python(row["expected"]),
                row["message"],
                language.validate_python(row["language"]),
            )
            for row in csv.DictReader(file)
        )
    if not cases or len({c.name for c in cases}) != len(cases):
        raise ValueError("Each benchmark case needs a unique ID.")
    if any(c.language not in CODES or not c.text.strip() for c in cases):
        raise ValueError("Unsupported case language or empty message.")
    return cases


CASES = _load()
CORPUS_ID = content_hash("shield-benchmark:v1", {"cases": CASES})


class Report(StrictModel):
    """Reject stale, incomplete or inconsistent results before displaying any score."""

    corpus_id: str
    completed_at: AwareDatetime
    cases: dict[str, Outcome]

    @model_validator(mode="after")
    def validate_run(self) -> Self:
        """Match every result to the exact corpus, including text and labels."""
        if self.corpus_id != CORPUS_ID or self.cases.keys() != {case.name for case in CASES}:
            raise ValueError("Results do not match this benchmark.")
        for case in CASES:
            status = self.cases[case.name]
            if (case.expected == "safe" and status in ("missed_scam", "wrong_category")) or (
                case.expected != "safe" and status == "false_alarm"
            ):
                raise ValueError("Outcome contradicts the expected label.")
        return self

    def breakdown(self, cases: Sequence[Case]) -> Counter[Outcome]:
        """Count outcomes in the selected language and category only."""
        return Counter(self.cases[c.name] for c in cases)


def published_report(path: Path = _REPORT) -> Report | None:
    """Remain in corpus-only mode unless a compatible run was deliberately bundled."""
    try:
        return Report.model_validate_json(path.read_bytes())
    except (OSError, ValidationError):
        return None


def export_cases(cases: Sequence[Case], report: Report | None) -> bytes:
    """Export the selected fictional rows only, with results if available."""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["id", "language", "expected", "message"] + (["outcome"] if report else []))
    for case in cases:
        row = [case.name, case.language, case.expected, case.text]
        if report:
            row.append(report.cases[case.name])
        writer.writerow(row)
    return output.getvalue().encode("utf-8-sig")


def outcome(case: Case, result: ScamAnalysisResult) -> Outcome:
    """Count a withheld verdict separately from a correct answer or a classification error."""
    if result.review_reason:
        return "review"
    if case.expected == result.category:
        return "correct"
    if case.expected == "safe":
        return "false_alarm"
    if result.category == "safe":
        return "missed_scam"
    return "wrong_category"


async def evaluate(shield: Shield, *, budget: SessionBudget | None = None) -> dict[str, Outcome]:
    """Run each message through the usual masked path with no preview fallback."""
    results: dict[str, Outcome] = {}
    for case in CASES:
        if budget and (delay := budget.delay_for(2)):
            await asyncio.sleep(delay)
        try:
            result = await shield.analyze(
                ShieldRequest(source=case.text, language_code=VOICES[case.language])
            )
        except (SarvamError, ValueError, TimeoutError):
            results[case.name] = "error"
        else:
            results[case.name] = outcome(case, result)
    return results


async def _live(output: Path | None) -> None:
    settings = Settings().model_copy(update={"mock_tts": True, "enable_cache": False})
    if not settings.sarvam_api_key_llm:
        raise SystemExit("SARVAM_API_KEY_LLM is required for --live.")
    budget = SessionBudget(settings)
    try:
        remaining = budget.limit - budget.counters.spent()
        if settings.requests_per_minute < 2 or remaining < 2 * len(CASES):
            raise SystemExit("Insufficient local request budget for the full benchmark.")
        async with SarvamClient(settings, budget=budget) as client:
            results = await evaluate(Shield(client), budget=budget)
    except LimitReached as exc:
        raise SystemExit(f"Stopped at the {exc.reason} limit. No report written.") from None
    report = Report(corpus_id=CORPUS_ID, completed_at=datetime.now(UTC), cases=results)
    if output:
        await asyncio.to_thread(
            output.write_text, report.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
    print(report.model_dump_json(indent=2))
    if "error" in results.values():
        raise SystemExit("Some requests failed. Check service availability and credit limits.")


def main() -> None:
    """List the corpus offline unless the operator explicitly requests paid model calls."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send the fixed cases to Sarvam.")
    parser.add_argument("--output", type=Path, help="Save a completed --live report as JSON.")
    args = parser.parse_args()
    if args.live:
        asyncio.run(_live(args.output))
    elif args.output:
        parser.error("--output requires --live")
    else:
        print(f"{len(CASES)} fictional cases. No model requests or accuracy score.")
        for case in CASES:
            print(case.name, case.language, case.expected, case.text)


if __name__ == "__main__":
    main()
