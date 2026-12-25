"""Cache and telemetry invariants independent of the provider."""

import asyncio

import pytest

from app.core.cache import ContentCache, content_hash
from app.core.telemetry import measure
from app.models.schemas import ChatResult
from tests.fakes import metrics


def test_cache_keys_include_content_options_and_product() -> None:
    options = {"language": "hi-IN", "mode": "transcribe"}
    key = content_hash("stt", options, b"audio")
    assert len(bytes.fromhex(key)) == 32
    assert key == content_hash("stt", dict(reversed(list(options.items()))), b"audio")
    assert key != content_hash("tts", options, b"audio")
    assert key != content_hash("stt", options, b"other")
    assert key != content_hash("stt", {**options, "language": "ta-IN"}, b"audio")


async def test_expiration_and_isolated_snapshots() -> None:
    now = 0.0
    cache = ContentCache(max_bytes=100, ttl_seconds=5, timer=lambda: now)

    async def create() -> ChatResult:
        return ChatResult(text="original")

    result, hit = await cache.get_or_create("key", ChatResult, create)
    assert not hit
    result.text = "modified"
    saved, hit = await cache.get_or_create("key", ChatResult, create)
    assert hit and saved.text == "original"
    now += 5
    _, hit = await cache.get_or_create("key", ChatResult, create)
    assert not hit


async def test_oversized_values_do_not_break_requests() -> None:
    cache = ContentCache(max_bytes=1, ttl_seconds=60)

    async def create() -> ChatResult:
        return ChatResult(text="too large")

    for _ in range(2):
        result, hit = await cache.get_or_create("key", ChatResult, create)
        assert not hit and result.text == "too large"


async def test_cancellation_releases_cache_lock() -> None:
    cache = ContentCache(max_bytes=100, ttl_seconds=60)
    started = asyncio.Event()

    async def interrupted() -> ChatResult:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("Unreachable")

    async def recover() -> ChatResult:
        return ChatResult(text="recovered")

    task = asyncio.create_task(cache.get_or_create("key", ChatResult, interrupted))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    async with asyncio.timeout(1):
        result, hit = await cache.get_or_create("key", ChatResult, recover)
    assert not hit and result.text == "recovered"


def test_measure_logs_failures_without_exception_content(caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(ValueError):
        with measure("sarvam-prism", "/v2/systemone") as metric:
            metric.attempts = 1
            raise ValueError("private text")
    (entry,) = metrics(caplog)
    assert entry.outcome == "error" and entry.attempts == 1
    assert entry.latency_ms >= 0
    assert "private text" not in caplog.text
