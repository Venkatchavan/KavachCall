"""Single-use media decoder. Read stdin, emit rebuilt bytes, never import app settings."""

import io
import math
import sys
import wave
from contextlib import closing
from itertools import chain
from typing import TYPE_CHECKING, NoReturn

if TYPE_CHECKING:
    from PIL import Image

DOCUMENT_MIB = 24
AUDIO_MIB = 15
MAX_PAGES = 12
MAX_PIXELS = 16_000_000
MAX_TOTAL_PIXELS = 24_000_000
MAX_OUTPUT = 72 * 1024 * 1024
SAMPLE_RATE = 16_000
MAX_SECONDS = 30
_DEMUXERS = {
    "wav": "wav",
    "mp3": "mp3",
    "ogg": "ogg",
    "opus": "ogg",
    "flac": "flac",
    "m4a": "mov",
    "webm": "matroska",
}


def _limits() -> None:
    """Set process limits before loading native decoders. Parent enforces wall time."""
    if sys.platform in ("linux", "darwin"):
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CPU, (7, 8))
        if sys.platform == "linux":
            maximum = 640 * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (maximum, maximum))


def _check_size(width: int, height: int, used: int) -> int:
    """Bound each page and the whole job before allocating the next bitmap."""
    pixels = width * height
    if (
        min(width, height) < 1
        or max(width, height) > 12_000
        or pixels > MAX_PIXELS
        or used + pixels > MAX_TOTAL_PIXELS
    ):
        raise ValueError("Page exceeds limits")
    return used + pixels


def _images(data: bytes, fmt: str) -> list["Image.Image"]:
    """Only decode the selected format, then retain oriented pixels on white."""
    from PIL import Image, ImageOps

    pages = []
    used = 0
    with Image.open(io.BytesIO(data), formats=[fmt]) as source:
        if fmt != "TIFF" and getattr(source, "is_animated", False):
            raise ValueError("Animation unsupported")
        for index in range(MAX_PAGES + 1):
            try:
                source.seek(index)
            except EOFError:
                break
            if index == MAX_PAGES:
                raise ValueError("Too many pages")
            used = _check_size(source.width, source.height, used)
            with ImageOps.exif_transpose(source) as oriented, oriented.convert("RGBA") as rgba:
                image = Image.new("RGB", rgba.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
                pages.append(image)
    return pages


def _pdf(data: bytes) -> list["Image.Image"]:
    """Rasterize visible pages without copying PDF objects, actions or attachments."""
    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise ValueError("Invalid PDF")
    pages = []
    used = 0
    with pdfium.PdfDocument(data) as doc:
        if not 1 <= len(doc) <= MAX_PAGES or pdfium.raw.FPDF_GetSecurityHandlerRevision(doc) >= 0:
            raise ValueError("Protected or oversized PDF")
        for index in range(len(doc)):
            with closing(doc[index]) as page:
                width, height = page.get_size()
                used = _check_size(math.ceil(width * 2), math.ceil(height * 2), used)
                with closing(page.render(scale=2, draw_annots=True)) as bitmap:
                    pages.append(bitmap.to_pil().convert("RGB"))
    return pages


def _document(pages: list["Image.Image"], fmt: str) -> bytes:
    """Rebuild without source metadata or changing the order of pages."""
    out = io.BytesIO()
    if fmt == "PDF":
        pages[0].save(
            out,
            fmt,
            save_all=True,
            append_images=pages[1:],
            resolution=144,
            creationDate=None,
            modDate=None,
            quality=92,
        )
    elif fmt == "TIFF":
        pages[0].save(out, "TIFF", save_all=True, append_images=pages[1:])
    elif fmt == "JPEG":
        pages[0].save(out, "JPEG", quality=95)
    else:
        pages[0].save(out, "PNG")
    return out.getvalue()


def _deny_open(*args: object) -> NoReturn:
    """The in-memory clip is the only allowed media input."""
    raise ValueError("External media resources are disabled")


def _audio(data: bytes, extension: str) -> bytes:
    """Decode one bounded audio stream and rebuild a metadata-free mono WAV."""
    import av

    pcm = bytearray()
    with av.open(
        io.BytesIO(data),
        mode="r",
        format=_DEMUXERS[extension],
        container_options={"protocol_whitelist": "none"},
        io_open=_deny_open,
    ) as media:
        if len(media.streams) != 1 or len(media.streams.audio) != 1:
            raise ValueError("Choose one voice note")
        stream = media.streams.audio[0]
        if extension == "opus" and stream.codec_context.name != "opus":
            raise ValueError("Expected Opus")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE, threads=1)
        for frame in chain(media.decode(audio=0), (None,)):
            if frame is not None and frame.is_corrupt:
                raise ValueError("Damaged recording")
            for converted in resampler.resample(frame):
                pcm.extend(bytes(converted.planes[0])[: 2 * converted.samples])
                if len(pcm) > MAX_SECONDS * SAMPLE_RATE * 2:
                    raise ValueError("Recording too long")
    if not pcm:
        raise ValueError("Empty recording")
    out = io.BytesIO()
    with wave.open(out, "wb") as voice:
        voice.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        voice.writeframes(pcm)
    return out.getvalue()


def _qr(pages: list["Image.Image"]) -> bytes:
    """Emit a single payload as raw bytes. Never load or visit its destination."""
    import zxingcpp

    found: list[bytes] = []
    for page in pages:
        formats = zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode)
        codes = zxingcpp.read_barcodes(page, formats=formats)
        found.extend(code.bytes for code in codes)
        if len(found) > 1:
            return b"multiple"
    return b"one:" + found[0] if found else b"missing"


def main() -> None:
    """Process exactly one bounded request and exit without retaining its content."""
    _limits()
    task, extension = sys.argv[1:]
    limit = (AUDIO_MIB if task == "voice" else DOCUMENT_MIB) * 1024 * 1024
    data = sys.stdin.buffer.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("Invalid input size")
    if task == "voice":
        output = _audio(data, extension)
    else:
        fmt = {"jpg": "JPEG", "tif": "TIFF"}.get(extension, extension.upper())
        pages = _pdf(data) if fmt == "PDF" else _images(data, fmt)
        output = _qr(pages) if task == "qr" else _document(pages, fmt)
    if not output or len(output) > MAX_OUTPUT:
        raise ValueError("Invalid output size")
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Native error messages can contain untrusted input. Return only the exit status.
        sys.exit(1)
