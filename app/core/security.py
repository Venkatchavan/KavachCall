"""Server-side access decisions and content-free operational monitoring."""

import logging
from collections import Counter
from collections.abc import Mapping
from enum import StrEnum
from threading import Lock

from app.config import Settings

logger = logging.getLogger(__name__)


class Event(StrEnum):
    """Only these fixed labels may enter the process-wide security counters."""

    ACCESS_DENIED = "access_denied"
    ACCESS_GRANTED = "access_granted"
    KEY_REJECTED = "provider_key_rejected"
    LIMIT = "request_limited"
    STORAGE = "storage_unavailable"
    SETTINGS = "invalid_settings"


_counts: Counter[Event] = Counter()
_lock = Lock()


def record(event: Event) -> None:
    """Count security events without identity claims, IPs, user input or exception text."""
    with _lock:
        _counts[event] += 1
    level = logging.INFO if event == Event.ACCESS_GRANTED else logging.WARNING
    logger.log(level, "kavach.security event=%s", event.value)


def operator_metrics(
    settings: Settings, claims: Mapping[str, object], *, now: float
) -> dict[str, int] | None:
    """Allow one configured OIDC subject with explicit, recent MFA and a valid expiry.

    Only pass verified identity claims from Streamlit, never headers or widget values.
    The provider must include RFC 8176's mfa method in the ID token.
    """
    methods = claims.get("amr")
    auth_time = claims.get("auth_time")
    expiry = claims.get("exp")
    if not (
        settings.admin_issuer
        and settings.admin_subject
        and claims.get("is_logged_in") is True
        and claims.get("iss") == settings.admin_issuer
        and claims.get("sub") == settings.admin_subject
        and isinstance(methods, list)
        and "mfa" in methods
        and type(auth_time) is int
        and type(expiry) is int
        and auth_time <= now < min(expiry, auth_time + 900)
    ):
        record(Event.ACCESS_DENIED)
        return None
    record(Event.ACCESS_GRANTED)
    with _lock:
        return {event.value: _counts[event] for event in Event}
