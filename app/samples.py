"""Fixed examples for the judge walkthrough. Only preset buttons may use the preview transport."""

import json
from typing import Literal

import httpx

from app.models.schemas import ScamCategory, ShieldLanguage

Mode = Literal["shield", "drill", "honeypot"]
Language = Literal["English", "Hindi", "Kannada", "Tamil", "Hinglish"]
VOICES: dict[Language, ShieldLanguage] = {
    "English": "en-IN",
    "Hindi": "hi-IN",
    "Kannada": "kn-IN",
    "Tamil": "ta-IN",
    "Hinglish": "hi-IN",
}
SMS = (
    "Your bank KYC expires today. Your account will be frozen in 30 minutes. "
    "Verify your details at https://kyc-check.example/update"
)
UPI_REPLY = (
    "I won't approve a collect request to receive money. I'll check my bank app independently."
)
SCAMMER = (
    "This is Example Bank. Pay the verification fee immediately to helpdesk@sample "
    "or your account will be blocked. Visit https://pay.example/verify"
)

# These outcomes describe the three fixed messages only. Never classify user data with them.
_WARNINGS: dict[Language, tuple[str, str, str]] = {
    "English": (
        "Threat of an account freeze",
        "A link asking for banking details",
        "The message uses a short deadline to rush you into sharing bank details. "
        "Leave the link alone and check directly with your bank.",
    ),
    "Hindi": (
        "खाता बंद करने की धमकी",
        "बैंक की जानकारी माँगने वाला लिंक",
        "संदेश में समय का दबाव डालकर बैंक की जानकारी माँगी गई है। लिंक न खोलें और सीधे अपने बैंक से पुष्टि करें।",
    ),
    "Kannada": (
        "ಖಾತೆ ಮುಚ್ಚುವ ಬೆದರಿಕೆ",
        "ಬ್ಯಾಂಕ್ ವಿವರ ಕೇಳುವ ಲಿಂಕ್",
        "ಸಂದೇಶವು ತುರ್ತು ಒತ್ತಡ ಹೇರಿ ಬ್ಯಾಂಕ್ ವಿವರ ಕೇಳುತ್ತದೆ. ಲಿಂಕ್ ತೆರೆಯದೆ ನಿಮ್ಮ ಬ್ಯಾಂಕಿನಲ್ಲೇ ಪರಿಶೀಲಿಸಿ.",
    ),
    "Tamil": (
        "கணக்கு முடக்கப்படும் என்ற மிரட்டல்",
        "வங்கி விவரங்களைக் கேட்கும் இணைப்பு",
        "அவசரப்படுத்தி வங்கி விவரங்களைக் கேட்கிறார்கள். இணைப்பைத் திறக்காமல் வங்கியை நேரடியாகத் தொடர்பு கொள்ளுங்கள்.",
    ),
    "Hinglish": (
        "Account freeze करने की धमकी",
        "Bank details माँगने वाला link",
        "इस message में जल्दी करके bank details देने का दबाव है। Link न खोलें और अपने bank से सीधे verify करें।",
    ),
}
_CALLER: dict[Language, str] = {
    "English": "If you need that long to check, I might miss the pickup today!",
    "Hindi": "इतनी देर में तो आज सामान लेने का समय निकल जाएगा!",
    "Kannada": "ಇಷ್ಟು ಹೊತ್ತು ಕಾಯುತ್ತಿದ್ದರೆ ಇಂದು ವಸ್ತು ತೆಗೆದುಕೊಳ್ಳಲು ತಡವಾಗುತ್ತದೆ!",
    "Tamil": "இவ்வளவு நேரம் காத்திருந்தால் இன்று பொருளை வாங்க நேரம் போய்விடும்!",
    "Hinglish": "इतनी देर में तो आज का pickup miss हो जाएगा!",
}


def preview_transport(mode: Mode, language: Language) -> httpx.MockTransport:
    """Exercise the usual model validation and scoring with isolated sample responses."""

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
            flag, other, warning = _WARNINGS[language]
            text = json.dumps({"red_flags": [flag, other], "explanation": warning})
        elif mode == "drill":
            text = json.dumps({"reply": _CALLER[language], "tactics": ["Urgency"]})
        elif "response_format" in body:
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
        else:
            options = json.loads(body["messages"][-1]["content"])
            text = f"{options['delays'][0]} {options['follow_ups'][0]}"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            },
        )

    return httpx.MockTransport(respond)
