"""Prepare public uploads before the one-time Sarvam review."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from typing import Literal

from app._media_worker import AUDIO_MIB, DOCUMENT_MIB, MAX_OUTPUT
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
_WORKER = Path(__file__).resolve().with_name("_media_worker.py")
_SLOTS = BoundedSemaphore(2)


class UploadError(ValueError):
    """The file could not be safely prepared for the selected action."""


def _process(name: str, data: bytes, task: Literal["document", "voice", "qr"]) -> bytes:
    """Restrict input, time, concurrency and credentials before launching a decoder."""
    stem, _, ext = name.rpartition(".")
    ext = ext.lower()
    allowed = ext in AUDIO if task == "voice" else ext in DOCUMENTS
    limit = AUDIO_MIB if task == "voice" else DOCUMENT_MIB
    if not stem or not allowed or not 0 < len(data) <= limit * 1024 * 1024:
        raise UploadError("Unsupported upload")
    if not _SLOTS.acquire(timeout=2):
        raise UploadError("Decoder busy")
    try:
        with TemporaryDirectory(prefix="kavach-media-") as folder:
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(_WORKER), task, ext],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=folder,
                env={key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ},
                timeout=12,
                check=False,
            )
    except (OSError, subprocess.TimeoutExpired):
        raise UploadError("Decoder unavailable") from None
    finally:
        _SLOTS.release()
    if result.returncode != 0 or not 0 < len(result.stdout) <= MAX_OUTPUT:
        raise UploadError("Unreadable or unsupported file")
    return result.stdout


def prepare_upload(
    name: str, data: bytes, *, audio: bool
) -> DocumentRequest | TranscriptionRequest:
    """Return newly encoded media for review, never the original upload."""
    if audio:
        return TranscriptionRequest(audio=_process(name, data, "voice"), audio_format="wav")
    document = _process(name, data, "document")
    return DocumentRequest(
        document=document, file_format=DOCUMENTS[name.rpartition(".")[2].lower()]
    )


def read_qr(name: str, data: bytes) -> bytes:
    """Decode one uploaded document without invoking Document AI or a payment app."""
    return _process(name, data, "qr")
