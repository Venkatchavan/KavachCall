"""Exercise real media containers at the public upload boundary."""

import subprocess
import wave
from io import BytesIO
from typing import get_args

import pytest
from PIL import Image

from app._media_worker import MAX_PAGES, MAX_SECONDS, SAMPLE_RATE
from app.models.schemas import DocumentRequest, TranscriptionRequest
from app.uploads import AUDIO, DOCUMENTS, UploadError, prepare_upload
from tests.fakes import image_bytes, voice_bytes


@pytest.mark.parametrize("extension", DOCUMENTS)
def test_document_formats(extension: str) -> None:
    fmt = "WEBP" if extension == "webp" else DOCUMENTS[extension].upper()
    data = image_bytes(fmt)
    result = prepare_upload("bill." + extension.upper(), data, audio=False)
    assert isinstance(result, DocumentRequest) and result.file_format == DOCUMENTS[extension]
    assert b"private-marker" not in result.document
    if fmt == "PDF":
        assert result.document.startswith(b"%PDF") and data != result.document
    else:
        with Image.open(BytesIO(result.document)) as clean:
            # TIFF stores required structural tags in the same directory as EXIF.
            assert clean.format == result.file_format.upper() and 270 not in clean.getexif()
            assert clean.size == (120, 60)


def test_webp_transparency_is_flattened_to_white() -> None:
    data = BytesIO()
    Image.new("RGBA", (2, 3), (30, 20, 40, 0)).save(data, format="WEBP")
    result = prepare_upload("file.webp", data.getvalue(), audio=False)
    assert isinstance(result, DocumentRequest)
    with Image.open(BytesIO(result.document)) as png:
        assert png.format == "PNG" and png.size == (2, 3)
        assert png.getpixel((0, 0)) == (255, 255, 255)


@pytest.mark.parametrize("extension", AUDIO)
def test_audio_formats(extension: str) -> None:
    assert set(AUDIO) == set(get_args(TranscriptionRequest.model_fields["audio_format"].annotation))
    result = prepare_upload("note." + extension, voice_bytes(extension), audio=True)
    assert isinstance(result, TranscriptionRequest) and result.audio_format == "wav"
    assert b"private-marker" not in result.audio
    with wave.open(BytesIO(result.audio)) as clip:
        assert (clip.getframerate(), clip.getsampwidth(), clip.getnchannels()) == (16000, 2, 1)
        assert 0 < clip.getnframes() <= 2400


@pytest.mark.parametrize("fmt", ["PDF", "TIFF"])
def test_page_count_and_stable_output(fmt: str) -> None:
    data = image_bytes(fmt, pages=2)
    result = prepare_upload("pages." + fmt, data, audio=False)
    assert isinstance(result, DocumentRequest)
    assert result == prepare_upload("again." + fmt, data, audio=False)
    if fmt == "TIFF":
        with Image.open(BytesIO(result.document)) as image:
            assert getattr(image, "n_frames", 1) == 2
    else:
        assert result.document.count(b"/Type /Page\n") == 2
    with pytest.raises(UploadError):
        prepare_upload("pages." + fmt, image_bytes(fmt, pages=MAX_PAGES + 1), audio=False)


def test_long_voice_notes_are_rejected_without_truncating_them() -> None:
    data = BytesIO()
    with wave.open(data, "wb") as voice:
        voice.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        voice.writeframes(bytes(2 * (SAMPLE_RATE * MAX_SECONDS + 1)))
    with pytest.raises(UploadError):
        prepare_upload("voice.wav", data.getvalue(), audio=True)


@pytest.mark.parametrize("fmt", ["WEBP", "PNG"])
def test_animations_and_oversized_images_are_rejected(fmt: str) -> None:
    output = BytesIO()
    Image.new("RGB", (5, 5), "red").save(
        output, format=fmt, save_all=True, append_images=[Image.new("RGB", (5, 5), "blue")]
    )
    with pytest.raises(UploadError):
        prepare_upload("animated." + fmt, output.getvalue(), audio=False)
    large = BytesIO()
    Image.new("1", (4001, 4000)).save(large, "PNG")
    with pytest.raises(UploadError):
        prepare_upload("large.png", large.getvalue(), audio=False)


@pytest.mark.parametrize(
    ("name", "data", "audio"),
    [
        ("screen.exe", b"image", False),
        ("note.mp3", b"clip", False),
        ("photo.png", b"clip", True),
        ("renamed.png", image_bytes("JPEG"), False),
        ("renamed.mp3", voice_bytes("wav"), True),
        ("renamed.pdf", image_bytes("PNG"), False),
        ("old.pdf", b"%PDF-1.7", False),
        ("bad.ogg", b"OggS-test", True),
        ("file.webp", b"bad", False),
        ("noextension", b"bad", True),
    ],
)
def test_corrupt_or_mislabeled_upload(name: str, data: bytes, audio: bool) -> None:
    with pytest.raises(UploadError):
        prepare_upload(name, data, audio=audio)


def test_decoder_timeout_stops_review_and_never_inherits_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SARVAM_API_KEY_DOC", "private-marker")

    def timeout(cmd: list[str], **options: object) -> None:
        assert "-I" in cmd and all("private-marker" not in arg for arg in cmd)
        assert "SARVAM_API_KEY_DOC" not in str(options["env"])
        assert options["stderr"] == subprocess.DEVNULL
        raise subprocess.TimeoutExpired(cmd, 12)

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(UploadError, match="unavailable"):
        prepare_upload("private-marker.jpeg", image_bytes(), audio=False)
