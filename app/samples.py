"""Fixed examples for the judge walkthrough. Only preset buttons may use the preview transport."""

import json
from typing import Literal

import httpx

from app.i18n import catalogue
from app.languages import VOICES as VOICES
from app.languages import Language as Language
from app.models.schemas import ScamCategory
from app.prompts.scenarios import ScenarioId

Mode = Literal["shield", "drill", "honeypot"]
SMS = (
    "Your bank KYC expires today. Your account will be frozen in 30 minutes. "
    "Verify your details at https://kyc-check.example/update"
)
UPI_REPLY = catalogue("English")["sample_reply_upi_collect"]
SCAMMER = (
    "This is Example Bank. Pay the verification fee immediately to helpdesk@sample "
    "or your account will be blocked. Visit https://pay.example/verify"
)


def preview_transport(
    mode: Mode, language: Language, *, scenario: ScenarioId | None = None
) -> httpx.MockTransport:
    """Exercise the usual model validation and scoring with isolated sample responses."""

    sample = catalogue(language)

    def respond(request: httpx.Request) -> httpx.Response:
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
                    "red_flags": [sample["flag_freeze"], sample["flag_link"]],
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
