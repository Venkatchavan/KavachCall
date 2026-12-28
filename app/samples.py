"""Fixed examples for the judge walkthrough. Only preset buttons may use the preview transport."""

import json
from enum import Enum
from pathlib import Path
from typing import Literal

import httpx

from app.i18n import catalogue
from app.languages import VOICES as VOICES
from app.languages import Language as Language
from app.models.schemas import DocumentRequest, ScamCategory, TranscriptionRequest
from app.prompts.scenarios import ScenarioId

Mode = Literal["shield", "drill", "honeypot"]
SMS = (
    "Your bank KYC expires today. Your account will be frozen in 30 minutes. "
    "Verify your details at https://kyc-check.example/update"
)
VOICE_TRANSCRIPT = (
    "I got a message saying my bank account will be frozen in thirty minutes "
    "unless I open a link and enter my KYC details. Could this be a scam?"
)
UPI_REPLY = catalogue("English")["sample_reply_upi_collect"]
SCAMMER = (
    "This is Example Bank. Pay the verification fee immediately to helpdesk@sample "
    "or your account will be blocked. Visit https://pay.example/verify"
)


class MediaSample(Enum):
    """Trusted fixtures only. A user-provided string can never select a sample."""

    DOCUMENT = "Image or PDF"
    VOICE = "Voice note"

    def source(self) -> DocumentRequest | TranscriptionRequest:
        """Load exactly the media displayed beside the sample assessment."""
        assets = Path(__file__).parent / "assets"
        if self is MediaSample.DOCUMENT:
            return DocumentRequest(
                document=(assets / "kyc-example.png").read_bytes(), file_format="png"
            )
        return TranscriptionRequest(
            audio=(assets / "kyc-example.mp3").read_bytes(), audio_format="mp3"
        )


def preview_transport(
    mode: Mode, language: Language, *, scenario: ScenarioId | None = None
) -> httpx.MockTransport:
    """Exercise the usual model validation and scoring with isolated sample responses."""

    sample = catalogue(language)

    def respond(request: httpx.Request) -> httpx.Response:
        if mode == "shield":
            if request.url.path == "/speech-to-text":
                return httpx.Response(
                    200, json={"transcript": VOICE_TRANSCRIPT, "language_code": "en-IN"}
                )
            job = {"job_id": "example", "status": "completed"}
            if request.url.path == "/doc-ai/v1/job/parse":
                return httpx.Response(201, json=job)
            if request.url.path == "/doc-ai/v1/job/example/results":
                page = {"page_num": 1, "blocks": [{"reading_order": 1, "text": SMS}]}
                return httpx.Response(200, json={**job, "documents": [{"pages": [page]}]})
        body = json.loads(request.content)
        if request.url.path == "/v2/systemone":
            if mode == "shield":
                category: ScamCategory = "kyc_phishing"
                choices = body["questions"]["category"]["criteria"]
                answers = {
                    "is_scam": {"type": "noul", "noul": 0.96},
                    "category": {
                        "type": "choice",
                        "choice": category,
                        "confidence": 0.96,
                        "probabilities": {k: 0.96 if k == category else 0.01 for k in choices},
                    },
                }
            else:
                answers = {
                    key: {"type": "noul", "noul": 0.99 if key in {"refused", "verified"} else 0.01}
                    for key in body["questions"]
                }
            return httpx.Response(
                200, json={"answers": answers, "usage": {"input_tokens": 0, "output_tokens": 0}}
            )
        if request.url.path != "/v2/chat/completions":
            return httpx.Response(400)
        if mode == "shield":
            text = json.dumps(
                {
                    "red_flags": ["flag_freeze", "flag_link"],
                    "explanation": sample["sample_warning"],
                }
            )
        elif mode == "drill":
            text = json.dumps(
                {"reply": sample[f"sample_caller_{scenario}"], "tactics": ["Urgency"]}
            )
        elif body["response_format"]["json_schema"]["name"] == "_DraftChoice":
            text = json.dumps({"delay_index": 0, "follow_up_index": 0})
        else:
            text = json.dumps(
                {
                    "numbers": [],
                    "claimed_organizations": ["Example Bank"],
                    "tactics": [
                        {"name": "Impersonation", "quote": "This is Example Bank"},
                        {"name": "Urgency", "quote": "immediately"},
                        {"name": "Payment request", "quote": "Pay the verification fee"},
                    ],
                }
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            },
        )

    return httpx.MockTransport(respond)
