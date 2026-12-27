"""Enrol a single Kavach operator offline in a private, interactive terminal."""

import argparse
import json
import os
import re
import secrets
import sys
from getpass import getpass
from pathlib import Path

import pyotp
import qrcode  # type: ignore[import-untyped]
from argon2 import PasswordHasher

_OUTPUT = Path("data/operator.toml")
_NEW_DB = Path("data/kavach-protected.sqlite3")


def enrol(*, new_store: bool = False) -> None:
    """Verify an authenticator before writing a private, non-overwriting TOML snippet."""
    if _OUTPUT.exists() or (new_store and _NEW_DB.exists()):
        raise FileExistsError("Refusing to replace existing operator settings or storage")
    password = getpass("New operator password (15–128 characters): ")
    if not 15 <= len(password) <= 128 or not password.strip():
        raise ValueError("Choose a password of 15–128 characters.")
    if getpass("Confirm the operator password: ") != password:
        raise ValueError("Passwords did not match.")
    totp = pyotp.TOTP(pyotp.random_base32())
    qr = qrcode.QRCode()
    qr.add_data(totp.provisioning_uri(name="Operator", issuer_name="Kavach AI"))
    print("Scan this private QR code with your authenticator. Keep it out of screenshots.")
    qr.print_ascii(tty=True)
    code = getpass("Six-digit authenticator code: ")
    if not re.fullmatch("[0-9]{6}", code) or not totp.verify(code):
        raise ValueError("Could not verify the code. Remove the new entry and enrol again.")
    values = {
        "ADMIN_PASSWORD_HASH": PasswordHasher().hash(password),
        "ADMIN_TOTP_SECRET": totp.secret,
    }
    if new_store:
        values.update(
            APP_ENV="production",
            USAGE_DB=_NEW_DB.as_posix(),
            USAGE_DB_KEY=secrets.token_urlsafe(48),
        )
    _OUTPUT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(_OUTPUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as target:
        for name, value in values.items():
            target.write(f"{name} = {json.dumps(value)}\n")


def main() -> None:
    """Never accept secrets in command arguments, redirected input or logs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--new-store",
        action="store_true",
        help="Also generate production settings for a fresh encrypted database only.",
    )
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("Run in a private terminal without redirection.")
    try:
        enrol(new_store=args.new_store)
    except (ValueError, FileExistsError) as error:
        parser.error(str(error))
    except (OSError, EOFError):
        parser.error("Could not finish enrolment. Check your terminal and data directory.")
    print(f"Verified. Transfer the settings from {_OUTPUT} to your secret manager, then remove it.")


if __name__ == "__main__":
    main()
