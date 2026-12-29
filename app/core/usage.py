"""Local, anonymous counters shared by the Streamlit sessions on one host."""

import sqlite3
import time
from collections import Counter, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Literal, get_args
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from sqlcipher3 import dbapi2 as sqlcipher  # type: ignore[import-untyped]

from app.config import Settings
from app.core.security import Event, record
from app.models.schemas import ScamCategory

Region = Literal["north", "south", "east", "west", "central", "northeast"]
REGIONS = get_args(Region)
CATEGORIES = tuple(c for c in get_args(ScamCategory) if c != "safe")
MIN_COUNT = 3
Counts = Counter[tuple[str, str]]


def today() -> date:
    """Return the current budget day in India."""
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


class LimitReached(Exception):
    """Block a live request before opening a network connection."""

    def __init__(self, reason: Literal["minute", "daily", "storage"]) -> None:
        self.reason = reason
        super().__init__(reason)


class Counters:
    """Store anonymous counts and, for local MFA, one encrypted sign-in record."""

    def __init__(
        self,
        path: Path,
        day: Callable[[], date] = today,
        *,
        key: SecretStr | None = None,
        require_encryption: bool = False,
    ) -> None:
        self.path = path.absolute()
        self.day = day
        self._key = key
        self._require_encryption = require_encryption

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            if self._require_encryption and self._key is None:
                raise OSError("Encrypted storage is required")
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not self.path.exists():
                self.path.touch(mode=0o600, exist_ok=True)
            driver = sqlcipher if self._key is not None else sqlite3
            db = driver.connect(str(self.path), timeout=3)
            try:
                if self._key is not None:
                    # The native binding keeps the secret out of SQL and trace callbacks.
                    db.set_key(self._key.get_secret_value().encode("utf-8"))
                    if not db.execute("PRAGMA cipher_version").fetchone():
                        raise OSError("SQLCipher unavailable")
                with db:
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS credits(day TEXT PRIMARY KEY, used INTEGER)"
                    )
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS counts(day TEXT, region TEXT, category TEXT, "
                        "n INTEGER, PRIMARY KEY(day,region,category))"
                    )
                    yield db
            finally:
                db.close()
        except (OSError, sqlite3.Error, sqlcipher.Error):
            # A failed counter must not silently turn off the budget.
            record(Event.STORAGE)
            raise LimitReached("storage") from None

    def charge(self, limit: int) -> None:
        """Atomically debit one POST, including failed attempts and retries."""
        if not limit:
            raise LimitReached("daily")
        day = self.day().isoformat()
        with self._connect() as db:
            changed = db.execute(
                "INSERT INTO credits VALUES (?, 1) ON CONFLICT(day) DO UPDATE "
                "SET used = used + 1 WHERE used < ?",
                (day, limit),
            ).rowcount
            if not changed:
                raise LimitReached("daily")
            db.execute("DELETE FROM credits WHERE day < ?", (day,))

    def spent(self) -> int:
        """Return the host's cumulative app credits for today."""
        with self._connect() as db:
            row = db.execute(
                "SELECT used FROM credits WHERE day=?", (self.day().isoformat(),)
            ).fetchone()
            return int(row[0]) if row else 0

    def admit_operator(self, now: int, step: int, verify: Callable[[], bool]) -> bool:
        """Serialize sign-ins across sessions so one time step can only succeed once.

        Check the shared limit before running the password hasher. The single row
        contains only a window start, failure count and last accepted time step.
        """
        if self._key is None:
            return False
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS operator_gate (id INTEGER PRIMARY KEY CHECK(id=1), "
                "started INTEGER NOT NULL, failures INTEGER NOT NULL, last_step INTEGER NOT NULL)"
            )
            started, failures, last_step = db.execute(
                "SELECT started, failures, last_step FROM operator_gate WHERE id=1"
            ).fetchone() or (now, 0, -1)
            if not failures or now >= started + 300:
                started, failures = now, 0
            if failures >= 5 or step <= last_step:
                return False
            accepted = verify()
            db.execute(
                "INSERT OR REPLACE INTO operator_gate VALUES (1, ?, ?, ?)",
                (now, 0, step) if accepted else (started, failures + 1, last_step),
            )
            return accepted

    def record(self, region: Region, category: ScamCategory) -> None:
        """Accept only a known broad region and a non-safe risk category."""
        if region not in REGIONS or category not in CATEGORIES:
            raise ValueError("Invalid regional submission")
        with self._connect() as db:
            db.execute(
                "INSERT INTO counts VALUES (?, ?, ?, 1) ON CONFLICT(day, region, category) "
                "DO UPDATE SET n=n+1",
                (self.day().isoformat(), region, category),
            )
            db.execute("DELETE FROM counts WHERE day < ?", (self._since(),))

    def _since(self) -> str:
        return (self.day() - timedelta(days=29)).isoformat()

    def regional(self) -> Counts:
        """Suppress rare cells before grouping or computing any public totals."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT region, category, SUM(n) FROM counts WHERE day BETWEEN ? AND ? "
                "GROUP BY region, category HAVING SUM(n)>=?",
                (self._since(), self.day().isoformat(), MIN_COUNT),
            )
            return Counter({(r, c): n for r, c, n in rows})


class SessionBudget:
    """Apply a rolling request window and a shared daily ceiling across reruns."""

    def __init__(self, settings: Settings, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._recent: deque[float] = deque()
        self._lock = Lock()
        self.configure(settings)

    def configure(self, settings: Settings) -> None:
        """Apply the host's current key and limits without resetting the rolling window."""
        with self._lock:
            self.counters = Counters(
                settings.usage_db,
                key=settings.usage_db_key,
                require_encryption=settings.app_env in ("staging", "production"),
            )
            self.limit = settings.daily_credit_limit
            self._rate = settings.requests_per_minute

    def delay_for(self, attempts: int) -> float:
        """Estimate the wait for a batch. Each request still needs authorization."""
        with self._lock:
            if not 1 <= attempts <= self._rate:
                raise LimitReached("minute")
            excess = len(self._recent) + attempts - self._rate
            if excess <= 0:
                return 0.0
            return max(0.0, self._recent[excess - 1] + 60 - self._clock())

    def authorize(self, *, billable: bool) -> None:
        """Reserve a request immediately before transport. Polls use only the rate limit."""
        with self._lock:
            now = self._clock()
            while self._recent and self._recent[0] <= now - 60:
                self._recent.popleft()
            if len(self._recent) >= self._rate:
                raise LimitReached("minute")
            if billable:
                self.counters.charge(self.limit)
            self._recent.append(now)
