"""Bounded, per-event-loop memoization of validated responses."""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from time import monotonic
from typing import TypeVar
from weakref import WeakValueDictionary

from cachetools import TTLCache
from pydantic import BaseModel

ResultT = TypeVar("ResultT", bound=BaseModel)


def content_hash(namespace: str, parameters: Mapping[str, object], content: bytes = b"") -> str:
    """Hash all output-affecting inputs without base64-encoding large files.

    Args:
        namespace: Model or operation identifier, never a credential.
        parameters: JSON-compatible request fields, including output options.
        content: Optional unmodified audio or document data.

    Returns:
        A SHA-256 hex digest independent of dictionary insertion order.
    """
    metadata = json.dumps(
        [namespace, parameters],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    digest = hashlib.sha256(metadata.encode("utf-8"))
    digest.update(b"\0")  # JSON always escapes this character.
    digest.update(content)
    return digest.hexdigest()


class ContentCache:
    """Cache successful results by serialized size and serialize misses per key.

    Use one instance per client on a single asyncio event loop. Serialized
    snapshots prevent mutable return values from corrupting other callers.
    """

    def __init__(
        self, *, max_bytes: int, ttl_seconds: int, timer: Callable[[], float] = monotonic
    ) -> None:
        """Set a total byte budget, expiration time, and monotonic clock."""
        self._values: TTLCache[str, bytes] = TTLCache(
            maxsize=max_bytes, ttl=ttl_seconds, timer=timer, getsizeof=len
        )
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self.lookups = 0
        self.hits = 0

    async def get_or_create(
        self, key: str, result_type: type[ResultT], create: Callable[[], Awaitable[ResultT]]
    ) -> tuple[ResultT, bool]:
        """Read a cached result or compute it once while identical callers wait.

        Args:
            key: Content digest for this operation.
            result_type: Model used to deserialize a fresh copy on hits.
            create: Async factory. Exceptions and cancellations are never cached.

        Returns:
            The validated result and whether it was retrieved from cache.
        """
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            cached = self._values.get(key)
            self.lookups += 1
            if cached is not None:
                self.hits += 1
                return result_type.model_validate_json(cached), True

            result = await create()
            payload = result.model_dump_json().encode("utf-8")
            if len(payload) <= self._values.maxsize:
                self._values[key] = payload
            return result, False

    def clear(self) -> None:
        """Drop all retained responses when the client is closed."""
        self._values.clear()
        self.lookups = self.hits = 0
