"""Validate the parts of Sarvam responses that the application consumes.

Sarvam can add envelope metadata without changing the strict public contracts.
"""

import io
import struct
import wave
from base64 import b64decode
from typing import Annotated, Literal

from pydantic import (
    AliasPath,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
    field_validator,
)

from app.models.schemas import Answer, DocumentPage, LanguageCode, Text


class Envelope(BaseModel):
    """Ignore unrelated provider metadata while strictly checking used fields."""

    model_config = ConfigDict(
        strict=True, extra="ignore", allow_inf_nan=False, hide_input_in_errors=True
    )


class ChatUsage(Envelope):
    """Token counts returned by Chat Completions."""

    prompt_tokens: NonNegativeInt
    completion_tokens: NonNegativeInt


class Completion(Envelope):
    """First chat choice and its request-level usage."""

    text: Text = Field(validation_alias=AliasPath("choices", 0, "message", "content"))
    usage: ChatUsage


class PrismUsage(Envelope):
    """Token counts returned by the Decisions API."""

    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt


class Decisions(Envelope):
    """Typed decisions keyed by the caller's question IDs."""

    answers: dict[Text, Answer] = Field(min_length=1)
    usage: PrismUsage


class Transcript(Envelope):
    """Saaras can return null when no language is detected."""

    transcript: str
    language_code: LanguageCode | None


class Translation(Envelope):
    """Sarvam Translate echoes the input language with its translated text."""

    translated_text: Text
    source_language_code: LanguageCode


class Synthesis(Envelope):
    """A single base64-encoded WAV from Bulbul."""

    audio: bytes = Field(validation_alias=AliasPath("audios", 0), min_length=1)

    @field_validator("audio", mode="before")
    @classmethod
    def decode_audio(cls, value: object) -> bytes:
        """Verify the WAV header and last audio frame before caching a response."""
        if not isinstance(value, str):
            raise ValueError("Expected base64 audio")
        data = b64decode(value, validate=True)
        try:
            with wave.open(io.BytesIO(data), "rb") as stream:
                if stream.getnframes() < 1 or stream.getframerate() < 1:
                    raise ValueError("Empty WAV audio")
                stream.setpos(stream.getnframes() - 1)
                if len(stream.readframes(1)) != stream.getnchannels() * stream.getsampwidth():
                    raise ValueError("Truncated WAV audio")
        except (EOFError, wave.Error, struct.error, RuntimeError) as exc:
            raise ValueError("Invalid WAV audio") from exc
        return data


JobId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]+$")]


class JobUsage(Envelope):
    """Cumulative usage, counted only at the end of a job."""

    pages_processed: NonNegativeInt


class Job(Envelope):
    """Parse job creation or polling response."""

    job_id: JobId
    status: Literal["pending", "running", "completed", "partially_completed", "failed", "rejected"]
    usage: JobUsage | None = None


class Block(Envelope):
    """One OCR text block with the provider's reading order."""

    reading_order: NonNegativeInt
    text: str


class Page(Envelope):
    """One page from the JSON results endpoint."""

    page_num: PositiveInt
    blocks: list[Block]

    def to_page(self) -> DocumentPage:
        """Flatten OCR blocks in reading order."""
        ordered = sorted(self.blocks, key=lambda block: block.reading_order)
        return DocumentPage(page_num=self.page_num, text="\n".join(block.text for block in ordered))


class ParsedDocument(Envelope):
    """Only one file is submitted per parse request."""

    job_id: JobId
    status: Literal["completed", "partially_completed"]
    pages: list[Page] = Field(validation_alias=AliasPath("documents", 0, "pages"), min_length=1)
