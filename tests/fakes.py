"""Deterministic HTTP fixtures that exercise the real async client."""

import asyncio
import io
import json
import wave
from collections import deque

import httpx
import pytest
from PIL import Image

from app.models.schemas import TelemetryMetric


def image_bytes(fmt: str = "JPEG", *, pages: int = 1) -> bytes:
    """Produce a real image or PDF with a private metadata marker."""
    output = io.BytesIO()
    page = Image.new("RGB", (120, 60), (120, 40, 30))
    if fmt == "TIFF":
        page.save(
            output,
            fmt,
            save_all=True,
            append_images=[page] * (pages - 1),
            tiffinfo={270: "private-marker"},
        )
    elif fmt == "PDF":
        page.save(
            output, fmt, save_all=True, append_images=[page] * (pages - 1), title="private-marker"
        )
    else:
        meta = Image.Exif()
        meta[270] = "private-marker"
        page.save(output, fmt, exif=meta)
    return output.getvalue()


def voice_bytes(extension: str) -> bytes:
    """Encode a short silent voice fixture in the requested real container."""
    import av

    if extension == "wav":
        return wav_bytes()
    container, codec = {
        "opus": ("ogg", "libopus"),
        "ogg": ("ogg", "libopus"),
        "webm": ("webm", "libopus"),
        "m4a": ("mp4", "aac"),
        "flac": ("flac", "flac"),
        "mp3": ("mp3", "libmp3lame"),
    }[extension]
    output = io.BytesIO()
    with av.open(output, "w", format=container) as media:
        media.metadata["title"] = "private-marker"
        stream = media.add_stream(codec, rate=48_000, layout="mono")
        assert isinstance(stream, av.AudioStream)
        frame = av.AudioFrame(format="s16", layout="mono", samples=4800)
        frame.sample_rate = 48_000
        frame.planes[0].update(bytes(9600))
        media.mux(stream.encode(frame))
        media.mux(stream.encode())
    return output.getvalue()


def wav_bytes() -> bytes:
    """Produce a small, valid WAV distinct from the mock client's silent clip."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\xff\x01" * 50)
    return buffer.getvalue()


class MockSarvam(httpx.MockTransport):
    """Record requests and consume queued responses without opening sockets."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.responses: deque[httpx.Response | httpx.RequestError] = deque()
        super().__init__(self._handle)

    def respond(self, body: dict[str, object], status: int = 200) -> None:
        """Queue a JSON response."""
        self.responses.append(httpx.Response(status, json=body))

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        await asyncio.sleep(0)  # Let concurrent tasks overlap this request.
        if not self.responses:
            raise AssertionError(f"Unexpected {request.method} {request.url.path}")
        response = self.responses.popleft()
        if isinstance(response, httpx.RequestError):
            raise response
        return response


def metrics(caplog: pytest.LogCaptureFixture) -> list[TelemetryMetric]:
    """Revalidate each log entry against the telemetry contract."""
    return [
        TelemetryMetric.model_validate(json.loads(record.getMessage()))
        for record in caplog.records
        if record.name == "app.core.telemetry"
    ]
