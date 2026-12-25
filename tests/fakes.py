"""Deterministic HTTP fixtures that exercise the real async client."""

import asyncio
import io
import json
import wave
from collections import deque

import httpx
import pytest

from app.models.schemas import TelemetryMetric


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
