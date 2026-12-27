"""Server-side access decisions and content-free operational monitoring."""

import logging
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from threading import Lock
from typing import TYPE_CHECKING

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import Settings

if TYPE_CHECKING:
    from app.core.usage import Counters

logger = logging.getLogger(__name__)
_SESSION_SECONDS = 900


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


@dataclass(frozen=True, repr=False)
class OperatorSession:
    """Server-side proof of both factors, scoped to one Streamlit session."""

    issued: float
    binding: bytes


def _binding(settings: Settings) -> bytes:
    """Invalidate active sessions on credential rotation without retaining secrets."""
    secrets = (settings.admin_password_hash, settings.admin_totp_secret, settings.usage_db_key)
    return sha256(b"\0".join(s.get_secret_value().encode() for s in secrets if s)).digest()


def authenticate_operator(
    settings: Settings, counters: "Counters", password: str, code: str, *, now: float
) -> OperatorSession | None:
    """Check both factors locally and consume the code before issuing a grant."""
    if settings.admin_password_hash and settings.admin_totp_secret and settings.usage_db_key:
        encoded = settings.admin_password_hash.get_secret_value()
        totp = pyotp.TOTP(settings.admin_totp_secret.get_secret_value())

        def verify() -> bool:
            if not 15 <= len(password) <= 128 or not re.fullmatch("[0-9]{6}", code):
                return False
            try:
                password_ok: bool = PasswordHasher().verify(encoded, password)
            except (InvalidHashError, VerificationError):
                password_ok = False
            return totp.verify(code, for_time=now) and password_ok

        if counters.admit_operator(int(now), totp.timecode(now), verify):
            return OperatorSession(now, _binding(settings))
    record(Event.ACCESS_DENIED)
    return None


def operator_metrics(
    settings: Settings,
    claims: Mapping[str, object],
    *,
    now: float,
    grant: OperatorSession | None = None,
) -> dict[str, int] | None:
    """Require a current local grant or verified identity claims for the chosen method.

    Only pass verified identity claims from Streamlit, never headers or widget values.
    The provider must include RFC 8176's mfa method in the ID token.
    """
    methods = claims.get("amr")
    auth_time = claims.get("auth_time")
    expiry = claims.get("exp")
    if settings.admin_password_hash:
        allowed = (
            settings.admin_totp_secret is not None
            and settings.usage_db_key is not None
            and isinstance(grant, OperatorSession)
            and grant.issued <= now < grant.issued + _SESSION_SECONDS
            and grant.binding == _binding(settings)
        )
    else:
        allowed = bool(
            settings.admin_issuer
            and settings.admin_subject
            and claims.get("is_logged_in") is True
            and claims.get("iss") == settings.admin_issuer
            and claims.get("sub") == settings.admin_subject
            and isinstance(methods, list)
            and "mfa" in methods
            and type(auth_time) is int
            and type(expiry) is int
            and auth_time <= now < min(expiry, auth_time + _SESSION_SECONDS)
        )
    if not allowed:
        record(Event.ACCESS_DENIED)
        return None
    record(Event.ACCESS_GRANTED)
    with _lock:
        return {event.value: _counts[event] for event in Event}
