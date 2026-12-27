"""Make a separate encrypted copy of an existing Kavach counter database while stopped."""

import argparse
import os
from contextlib import closing
from pathlib import Path

from pydantic import ValidationError
from sqlcipher3 import dbapi2 as sqlcipher  # type: ignore[import-untyped]

from app.config import Settings


def encrypted_copy(settings: Settings, destination: Path) -> None:
    """Read the existing plaintext store in read-only mode and verify a new keyed file."""
    if settings.usage_db_key is None:
        raise ValueError("Set USAGE_DB_KEY before migrating")
    source = settings.usage_db.resolve(strict=True)
    key = settings.usage_db_key.get_secret_value().encode("utf-8")
    # Refuse an existing path, even a symlink to the original database.
    os.close(os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    try:
        with closing(sqlcipher.connect(str(destination.resolve()), uri=True)) as db:
            db.set_key(key)
            if not db.execute("PRAGMA cipher_version").fetchone():
                raise ValueError("SQLCipher unavailable")
            db.execute("ATTACH DATABASE ? AS plain KEY ''", (source.as_uri() + "?mode=ro",))
            names = {
                row[0]
                for row in db.execute("SELECT name FROM plain.sqlite_master WHERE type='table'")
            }
            if names != {"credits", "counts"}:
                raise ValueError("Unexpected source schema")
            db.execute("SELECT sqlcipher_export('main', 'plain')").fetchone()
            db.execute("DETACH DATABASE plain")
        with closing(sqlcipher.connect(str(destination))) as check:
            check.set_key(key)
            if check.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("Encrypted copy failed verification")
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def main() -> None:
    """Create a new encrypted store without accepting secrets on the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New database file, must not exist")
    args = parser.parse_args()
    try:
        encrypted_copy(Settings(), args.destination)
    except (OSError, ValueError, ValidationError, sqlcipher.Error):
        parser.error("Check the source database, encryption key and unused destination path.")
    print("Encrypted copy verified. Set USAGE_DB to the new path before restarting.")


if __name__ == "__main__":
    main()
