"""Strict application contracts, independent of Sarvam's HTTP response envelopes."""

import re
import unicodedata
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.languages import MIXES, TRANSLATION_SCRIPTS, TranslationCode, VoiceCode, has_script

ShieldLanguage = VoiceCode

Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
LanguageCode = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}-[A-Z]{2}$")]
Probability = Annotated[float, Field(ge=0, le=1)]
Product = Literal[
    "sarvam-105b",
    "sarvam-prism",
    "saaras:v4",
    "bulbul:v4-flash",
    "document-ai",
    "sarvam-translate:v1",
]

ScamCategory = Literal["digital_arrest", "upi_collect", "kyc_phishing", "job_scam", "safe"]
ReviewReason = Literal["uncertain", "conflict", "unsafe_output"]
Signal = Literal["has_link", "has_code", "has_payment", "has_deadline"]


class StrictModel(BaseModel):
    """Reject unknown fields, coercion, and non-finite values at app boundaries."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        allow_inf_nan=False,
        hide_input_in_errors=True,
        validate_assignment=True,
        ser_json_bytes="base64",
        val_json_bytes="base64",
    )


class ShieldExplanation(StrictModel):
    """Only these two fields can be authored by the explanation model."""

    red_flags: list[Text]
    explanation: Text = Field(max_length=2500)

    @field_validator("explanation")
    @classmethod
    def two_sentences(cls, value: str, info: ValidationInfo) -> str:
        """Check sentence boundaries and the requested script before synthesis."""
        value = value.strip()
        parts = re.split(r"(?:[।॥!?]+|\.+(?=\s|$))\s*", value)
        if (
            len(parts) != 3
            or parts[-1]
            or not all(any(char.isalpha() for char in part) for part in parts[:2])
        ):
            raise ValueError("Expected two complete sentences")
        script = info.context.get("script") if info.context else None
        if script and not all(has_script(sentence, script) for sentence in parts[:2]):
            raise ValueError("Each sentence must use the requested script")
        if (
            info.context
            and info.context.get("language") in MIXES
            and not has_script(value, "Latin")
        ):
            raise ValueError("Mixed warnings also need English words")
        return value


class ScamAnalysisResult(ShieldExplanation):
    """A validated Shield result, including a fixed reporting action and WAV data."""

    risk_score: Probability
    category: ScamCategory
    signals: list[Signal] = Field(default_factory=list)
    review_reason: ReviewReason | None = None
    audio_bytes: bytes = Field(min_length=1, repr=False)
    helpline_action: Literal["Call 1930 / cybercrime.gov.in"] = "Call 1930 / cybercrime.gov.in"
    latency_ms: float = Field(ge=0)
    detected_language: LanguageCode | None = None


class DrillTurn(StrictModel):
    """A single participant's contribution to a practice conversation."""

    role: Literal["user", "assistant"]
    message: Text
    language_code: LanguageCode


class HoneypotIntel(StrictModel):
    """Unverified indicators in the order first observed in an interaction."""

    summary: Text
    phone_numbers: list[Text] = Field(default_factory=list)
    upi_ids: list[Text] = Field(default_factory=list)
    bank_accounts: list[Text] = Field(default_factory=list)
    suspicious_links: list[Text] = Field(default_factory=list)
    claimed_organizations: list[Text] = Field(default_factory=list)
    tactics: list[Text] = Field(default_factory=list)

    @field_validator(
        "phone_numbers",
        "upi_ids",
        "bank_accounts",
        "suspicious_links",
        "claimed_organizations",
        "tactics",
    )
    @classmethod
    def unique_indicators(cls, values: list[str], info: ValidationInfo) -> list[str]:
        """Keep the first spelling of each claim and preserve case-sensitive URL paths."""
        seen: dict[str, str] = {}
        for value in values:
            value = value.strip()
            key = value.casefold() if info.field_name != "suspicious_links" else value
            seen.setdefault(key, value)
        return list(seen.values())


class TelemetryMetric(StrictModel):
    """Content-free usage counters for one endpoint, including its retries."""

    product: Product
    endpoint: Text
    latency_ms: float = Field(default=0.0, ge=0)
    outcome: Literal["success", "error", "cache_hit", "mock"] = "success"
    attempts: NonNegativeInt = 0
    status_code: int | None = Field(default=None, ge=100, le=599)
    input_tokens: NonNegativeInt = 0
    output_tokens: NonNegativeInt = 0
    input_characters: NonNegativeInt = 0
    output_characters: NonNegativeInt = 0
    pages_processed: NonNegativeInt = 0


class ChatMessage(StrictModel):
    """One text message for a chat completion."""

    role: Literal["system", "user", "assistant"]
    content: Text


class ChatRequest(StrictModel):
    """Chat history and a bounded generation budget."""

    messages: list[ChatMessage] = Field(min_length=1)
    max_tokens: int = Field(default=1024, ge=1, le=131072)


class ChatResult(StrictModel):
    """The assistant's reply without internal reasoning or HTTP metadata."""

    text: Text


class BinaryQuestion(StrictModel):
    """Ask for the probability that a statement holds."""

    type: Literal["noul"] = "noul"
    instructions: Text


class ChoiceQuestion(StrictModel):
    """Choose one of the named options."""

    type: Literal["choice"] = "choice"
    instructions: Text
    criteria: dict[Text, Text] = Field(min_length=2, max_length=255)


class ScoreQuestion(StrictModel):
    """Evaluate a state against levels in ascending order."""

    type: Literal["score"] = "score"
    instructions: Text
    criteria: list[Text] = Field(min_length=2, max_length=10)


Question = Annotated[BinaryQuestion | ChoiceQuestion | ScoreQuestion, Field(discriminator="type")]


class PrismRequest(StrictModel):
    """A text input and named questions to evaluate together."""

    state: Text
    questions: dict[Text, Question] = Field(min_length=1)


class BinaryAnswer(StrictModel):
    """Probability of a positive answer."""

    type: Literal["noul"]
    noul: Probability


class ChoiceAnswer(StrictModel):
    """The most likely option and the distribution over options."""

    type: Literal["choice"]
    choice: Text
    confidence: Probability
    probabilities: dict[Text, Probability] = Field(min_length=2)


class ScoreAnswer(StrictModel):
    """Expected zero-based level with the scale used for scoring."""

    type: Literal["score"]
    score: float = Field(ge=0, le=9)
    confidence: Probability
    probabilities: dict[Text, Probability] = Field(min_length=2)
    legend: dict[Text, Text] = Field(min_length=2)


Answer = Annotated[BinaryAnswer | ChoiceAnswer | ScoreAnswer, Field(discriminator="type")]


class PrismResult(StrictModel):
    """Answers indexed by the question identifiers from a Prism request."""

    answers: dict[Text, Answer] = Field(min_length=1)


class TranscriptionRequest(StrictModel):
    """A short audio clip for Saaras. Omit the language to auto-detect it."""

    audio: bytes = Field(min_length=1, repr=False)
    audio_format: Literal["wav", "mp3", "ogg", "opus", "webm", "flac", "m4a"] = "wav"
    language_code: LanguageCode | None = None
    mode: Literal["transcribe", "translate", "verbatim", "translit", "codemix"] = "transcribe"


class TranscriptionResult(StrictModel):
    """A possibly empty transcript and the detected language, if available."""

    transcript: str
    language_code: LanguageCode | None


class TranslationRequest(StrictModel):
    """A short text and an explicit language pair for Sarvam Translate."""

    input: Text = Field(max_length=2000, repr=False)
    source_language_code: VoiceCode
    target_language_code: TranslationCode

    @model_validator(mode="after")
    def different_languages(self) -> Self:
        """Identical languages need no network request."""
        if self.source_language_code == self.target_language_code:
            raise ValueError("Choose a different target language.")
        return self


class TranslationResult(StrictModel):
    """A short warning description with reporting details kept out of model output."""

    translated_text: Text = Field(max_length=240, repr=False)
    target_language_code: TranslationCode

    @field_validator("translated_text")
    @classmethod
    def plain_description(cls, value: str) -> str:
        """Reject numbers, contact links, markup, and invisible direction overrides."""
        allowed = " .,!?'-’।॥\u200c\u200d"
        if any(
            ch not in allowed and unicodedata.category(ch)[0] not in ("L", "M") for ch in value
        ) or re.search(r"\.(?=\S)", value):
            raise ValueError("Expected a plain description without contacts.")
        return value

    @model_validator(mode="after")
    def requested_script(self) -> Self:
        """Do not display an untranslated answer under a different language label."""
        if not has_script(self.translated_text, TRANSLATION_SCRIPTS[self.target_language_code]):
            raise ValueError("Wrong script for the requested language.")
        return self


class SpeechRequest(StrictModel):
    """One Bulbul v4 Flash utterance and voice persona."""

    text: Text = Field(max_length=2500)
    language_code: Literal[
        "hi-IN",
        "en-IN",
        "bn-IN",
        "gu-IN",
        "kn-IN",
        "ml-IN",
        "mr-IN",
        "od-IN",
        "pa-IN",
        "ta-IN",
        "te-IN",
    ]
    speaker: Text = "shubh_enhi_ads"


class SpeechResult(StrictModel):
    """WAV data with an explicit marker for synthetic test silence."""

    audio: bytes = Field(min_length=1, repr=False)
    mocked: bool


class DocumentRequest(StrictModel):
    """One PDF or image for Document AI parsing."""

    document: bytes = Field(min_length=1, max_length=100 * 1024 * 1024, repr=False)
    file_format: Literal["pdf", "png", "jpeg", "tiff"] = "pdf"
    language: LanguageCode | None = None


class DocumentPage(StrictModel):
    """Text blocks in reading order for one source page."""

    page_num: PositiveInt
    text: str


class DocumentResult(StrictModel):
    """Parsed pages and an explicit completion status for downstream checks."""

    job_id: Text
    status: Literal["completed", "partially_completed"]
    pages: list[DocumentPage] = Field(min_length=1)


class ShieldRequest(StrictModel):
    """A message, one document, or a voice note, plus the desired warning language."""

    source: Text | DocumentRequest | TranscriptionRequest = Field(repr=False)
    language_code: ShieldLanguage = "en-IN"
    hinglish: bool = False
    mix_english: bool = False

    @model_validator(mode="after")
    def check_voice_note(self) -> Self:
        """Keep source-language detection independent from the output language."""
        if self.mix_english and self.language_code == "en-IN":
            raise ValueError("Choose an Indian language for mixed English")
        if self.hinglish and self.language_code != "hi-IN":
            raise ValueError("Hinglish requires the Hindi voice")
        if isinstance(self.source, TranscriptionRequest):
            if self.source.language_code is not None:
                raise ValueError("Omit the voice note language for automatic detection")
            if self.source.mode not in ("transcribe", "translate"):
                raise ValueError("Use transcribe or translate for a voice note")
        return self
