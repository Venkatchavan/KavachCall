"""Verify the formats available in Streamlit at the document and audio boundary."""

from io import BytesIO
from typing import get_args

import pytest
from PIL import Image

from app.models.schemas import DocumentRequest, TranscriptionRequest
from app.uploads import AUDIO, DOCUMENTS, prepare_upload


@pytest.mark.parametrize("extension", DOCUMENTS)
def test_document_formats(extension: str) -> None:
    data = BytesIO()
    pixels = Image.new("RGBA", (2, 3), (30, 20, 40, 0))
    if extension == "pdf":
        data.write(b"%PDF-1.7")
    elif extension in ("jpg", "jpeg"):
        pixels.convert("RGB").save(data, format="JPEG")
    else:
        pixels.save(data, format="TIFF" if extension == "tif" else extension.upper())
    result = prepare_upload("bill." + extension.upper(), data.getvalue(), audio=False)
    assert isinstance(result, DocumentRequest) and result.file_format == DOCUMENTS[extension]
    if extension == "webp":
        with Image.open(BytesIO(result.document)) as png:
            assert (
                png.format == "PNG"
                and png.size == (2, 3)
                and png.getpixel((0, 0)) == (255, 255, 255)
            )
    else:
        assert result.document == data.getvalue()


@pytest.mark.parametrize("extension", AUDIO)
def test_audio_formats(extension: str) -> None:
    assert set(AUDIO) == set(get_args(TranscriptionRequest.model_fields["audio_format"].annotation))
    result = prepare_upload("note." + extension, b"clip", audio=True)
    assert isinstance(result, TranscriptionRequest) and result.audio_format == extension


def test_bad_extensions_and_animated_webp_rejected_locally() -> None:
    output = BytesIO()
    Image.new("RGB", (5, 5), "red").save(
        output, format="WEBP", save_all=True, append_images=[Image.new("RGB", (5, 5), "blue")]
    )
    with pytest.raises(ValueError):
        prepare_upload("animated.webp", output.getvalue(), audio=False)
    for name, audio in (
        ("screen.webp", False),
        ("screen.exe", False),
        ("clip.mp3", False),
        ("photo.png", True),
    ):
        with pytest.raises(ValueError):
            prepare_upload(name, b"bad file", audio=audio)
