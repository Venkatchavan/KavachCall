"""Structured endpoint metrics without prompts, documents, transcripts, or keys."""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

from app.models.schemas import Product, TelemetryMetric

logger = logging.getLogger(__name__)
_observer: ContextVar[Callable[[TelemetryMetric], None] | None] = ContextVar(
    "sarvam_observer", default=None
)


@contextmanager
def observe(callback: Callable[[TelemetryMetric], None]) -> Iterator[None]:
    """Deliver metrics only to this operation and its child tasks, even across sessions."""
    token = _observer.set(callback)
    try:
        yield
    finally:
        _observer.reset(token)


@contextmanager
def measure(
    product: Product, endpoint: str, *, started: float | None = None
) -> Iterator[TelemetryMetric]:
    """Log one JSON metric on completion, failure, or cancellation.

    Args:
        product: Sarvam product or model name.
        endpoint: Static path template without identifiers or query strings.
        started: Optional start time from perf_counter for a prior cache lookup.

    Yields:
        Per-call counters. Only record usage reported or observed for this call.
    """
    start = perf_counter() if started is None else started
    metric = TelemetryMetric(product=product, endpoint=endpoint)
    try:
        yield metric
    except BaseException:
        metric.outcome = "error"
        raise
    finally:
        metric.latency_ms = round((perf_counter() - start) * 1000, 3)
        logger.info("%s", metric.model_dump_json())
        callback = _observer.get()
        if callback is not None:
            callback(metric)
