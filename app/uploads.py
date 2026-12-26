"""Normalise the public upload formats before sending data to Sarvam."""

import io
from typing import Literal

from PIL import Image, UnidentifiedImageError

from app.models.schemas import DocumentRequest, TranscriptionRequest

DocumentFormat = Literal["jpeg", "png", "pdf", "tiff"]
DOCUMENTS: dict[str, DocumentFormat] = {
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "png": "png",
    "webp": "png",
    "pdf": "pdf",
    "tif": "tiff",
    "tiff": "tiff",
}
AUDIO = ["wav", "mp3", "ogg", "opus", "m4a", "webm", "flac"]


def _webp_to_png(data: bytes) -> bytes:
    """Convert one bounded, static WebP without sending EXIF metadata."""
    try:
        with Image.open(io.BytesIO(data), formats=["WEBP"]) as src:
            if getattr(src, "is_animated", False) or src.width * src.height > 16_000_000:
                raise ValueError("Unsupported WebP dimensions or animation")
            with src.convert("RGBA") as rgba:
                # Flatten transparent screenshots against white for OCR.
                image = Image.new("RGB", src.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
                output = io.BytesIO()
                image.save(output, format="PNG")
                return output.getvalue()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError, SyntaxError, EOFError):
        raise ValueError("Invalid WebP image") from None


def prepare_upload(
    name: str, data: bytes, *, audio: bool
) -> DocumentRequest | TranscriptionRequest:
    """Route only extensions offered by the matching uploader."""
    extension = name.rpartition(".")[2].lower()
    if audio:
        if extension not in AUDIO or len(data) > 15 * 1024 * 1024:
            raise ValueError("Invalid audio file")
        return TranscriptionRequest.model_validate(
            {"audio": data, "audio_format": extension, "mode": "transcribe"}
        )
    if extension not in DOCUMENTS or len(data) > 100 * 1024 * 1024:
        raise ValueError("Invalid document")
    if extension == "webp":
        data = _webp_to_png(data)
    return DocumentRequest(document=data, file_format=DOCUMENTS[extension])
