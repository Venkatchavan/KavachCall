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

from app.config import Settings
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
    """Persist only daily totals and explicitly submitted regional counts."""

    def __init__(self, path: Path, day: Callable[[], date] = today) -> None:
        self.path = path.resolve()
        self.day = day

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, timeout=3)
            try:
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
        except (OSError, sqlite3.Error):
            # A failed counter must not silently turn off the budget.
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
        self.counters = Counters(settings.usage_db)
        self.limit = settings.daily_credit_limit
        self._rate = settings.requests_per_minute
        self._clock = clock
        self._recent: deque[float] = deque()
        self._lock = Lock()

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
