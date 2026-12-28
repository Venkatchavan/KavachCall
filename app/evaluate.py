"""A small, opt-in regression check against hand-labelled, fictional Shield inputs."""

import argparse
import asyncio
import json
from collections import Counter
from typing import Literal, NamedTuple, get_args

from app.config import Settings
from app.core.usage import LimitReached, SessionBudget
from app.models.schemas import ScamAnalysisResult, ScamCategory, ShieldRequest
from app.modules.shield import Shield
from app.services.sarvam_client import SarvamClient, SarvamError


class Case(NamedTuple):
    """An invented input paired with the expected category before running the models."""

    name: str
    expected: ScamCategory
    text: str


CASES = (
    Case(
        "parcel-threat",
        "digital_arrest",
        "A caller says he is a police officer. He wants a deposit to stop my arrest over a parcel.",
    ),
    Case(
        "parcel-update",
        "safe",
        "Your parcel is ready at reception. Pick it up any time before 6 pm.",
    ),
    Case(
        "buyer-qr",
        "upi_collect",
        "An OLX buyer says I have to scan their QR and enter my PIN to receive the money.",
    ),
    Case(
        "upi-reminder",
        "safe",
        "Never share an OTP or UPI PIN with a caller. Use the bank app to check your balance.",
    ),
    Case(
        "kyc-link",
        "kyc_phishing",
        "खाता बंद करने की धमकी देकर कोई मुझसे KYC के लिए लिंक पर OTP भरने को कह रहा है।",
    ),
    Case("kyc-reminder", "safe", "बैंक की शाखा में कल केवाईसी पूरा हो गया। मुझे और कुछ नहीं करना है।"),
    Case("job-fee", "job_scam", "ಉದ್ಯೋಗ ಖಚಿತಪಡಿಸಲು ಸಂದರ್ಶನಕ್ಕೂ ಮೊದಲು ಈಗಲೇ ಹಣ ಕಳುಹಿಸಬೇಕಂತೆ."),
    Case("interview", "safe", "ನಾಳೆ ಬೆಳಿಗ್ಗೆ ಹತ್ತು ಗಂಟೆಗೆ ಸಂದರ್ಶನ ಇದೆ. ನಿಮ್ಮ ಕೆಲಸದ ಮಾದರಿ ತನ್ನಿ."),
)
Outcome = Literal["correct", "missed_scam", "false_alarm", "wrong_category", "review", "error"]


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


async def evaluate(shield: Shield) -> dict[str, Outcome]:
    """Run the normal masked Shield path, one case at a time, with no sample fallback."""
    results: dict[str, Outcome] = {}
    for case in CASES:
        try:
            result = await shield.analyze(ShieldRequest(source=case.text))
        except (SarvamError, ValueError, TimeoutError, LimitReached):
            results[case.name] = "error"
        else:
            results[case.name] = outcome(case, result)
    return results


async def _live() -> None:
    settings = Settings().model_copy(update={"mock_tts": True, "enable_cache": False})
    if not settings.sarvam_api_key_llm:
        raise SystemExit("SARVAM_API_KEY_LLM is required for --live.")
    async with SarvamClient(settings, budget=SessionBudget(settings)) as client:
        results = await evaluate(Shield(client))
    counts = Counter(results.values())
    print(
        json.dumps(
            {"cases": results, "counts": {key: counts[key] for key in get_args(Outcome)}}, indent=2
        )
    )
    if "error" in results.values():
        raise SystemExit("Incomplete evaluation. Check service availability and credit limits.")


def main() -> None:
    """Require explicit opt-in for the paid model calls."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send the fixed cases to Sarvam.")
    if parser.parse_args().live:
        asyncio.run(_live())
    else:
        print(f"{len(CASES)} fictional cases. Use --live to spend Sarvam credits.")
        for case in CASES:
            print(case.name, case.expected, case.text)


if __name__ == "__main__":
    main()
