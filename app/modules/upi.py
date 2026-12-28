"""Read payment intent as data. This module never initiates a payment or visits a link."""

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal
from urllib.parse import parse_qsl

from app.uploads import read_qr

_HANDLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,255}@[A-Za-z][A-Za-z0-9-]{1,63}")
_AMOUNT = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,2})?")
_BAD_ESCAPE = re.compile(r"%(?![a-fA-F0-9]{2})")


@dataclass(frozen=True)
class Payment:
    """Recipient and amount claimed by a code, with no identity or balance verification."""

    handle: str = field(repr=False)
    name: str = field(repr=False)
    amount: Decimal | None = field(repr=False)


@dataclass(frozen=True)
class QRCheck:
    """Only parsed fields or an actionable reason for declining a code leave this check."""

    status: Literal["qr_missing", "qr_multiple", "qr_other", "qr_invalid", "qr_pay"]
    payment: Payment | None = None
    sample: bool = False


# A display fixture only. There is no encoded payment link or payable sample QR.
EXAMPLE = QRCheck("qr_pay", Payment("training@demo", "Sample Store", Decimal("1250")), True)


def _fields(query: str) -> dict[str, str]:
    """Reject collisions, control characters and encoding ambiguities before displaying fields."""
    if "#" in query or ";" in query or _BAD_ESCAPE.search(query):
        raise ValueError("Invalid payment query")
    fields: dict[str, str] = {}
    for key, value in parse_qsl(
        query, keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=40
    ):
        key = key.lower()
        if (
            not re.fullmatch(r"[a-z0-9._-]{1,64}", key)
            or key in fields
            or any(unicodedata.category(char).startswith("C") for char in value)
        ):
            raise ValueError("Ambiguous payment field")
        fields[key] = value
    return fields


def inspect_payload(payload: bytes) -> QRCheck:
    """Recognise a single UPI pay URI. Reject mandates, redirects and malformed fields."""
    if len(payload) > 4096:
        return QRCheck("qr_invalid")
    try:
        raw = payload.decode("utf-8")
        address, _, query = raw.partition("?")
        if address.lower() != "upi://pay":
            return QRCheck("qr_other")
        fields = _fields(query)
        handle = fields.get("pa", "")
        name = fields.get("pn", "").strip()
        amount = fields.get("am", "")
        if (
            not _HANDLE.fullmatch(handle)
            or len(name) > 96
            or any(char in name for char in "<>@%")
            or fields.get("cu", "INR").upper() != "INR"
            or (amount and not _AMOUNT.fullmatch(amount))
        ):
            return QRCheck("qr_invalid")
        rupees = Decimal(amount) if amount else None
        return QRCheck("qr_pay", Payment(handle, name, rupees or None))
    except ValueError:
        return QRCheck("qr_invalid")


def check_qr(filename: str, upload: bytes) -> QRCheck:
    """Inspect only one readable code across all pages in a validated document."""
    result = read_qr(filename, upload)
    if result == b"multiple":
        return QRCheck("qr_multiple")
    if not result.startswith(b"one:"):
        return QRCheck("qr_missing")
    return inspect_payload(result[4:])
