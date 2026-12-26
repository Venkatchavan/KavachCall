"""Abuse controls and privacy checks for shared Streamlit counters."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.core.usage import Counters, LimitReached, SessionBudget
from app.models.schemas import ChatMessage, ChatRequest, ShieldRequest, SpeechRequest
from app.modules.shield import Shield
from app.samples import Mode
from app.services.sarvam_client import SarvamClient
from app.ui_session import View, Workspace
from tests.fakes import MockSarvam
from tests.test_shield import _decisions, _warning


def test_atomic_daily_budget_across_sessions(tmp_path: Path) -> None:
    path = tmp_path / "counts.db"

    def attempt(_: int) -> bool:
        try:
            Counters(path).charge(7)
        except LimitReached as exc:
            assert exc.reason == "daily"
            return False
        return True

    with ThreadPoolExecutor(max_workers=10) as pool:
        assert sum(pool.map(attempt, range(60))) == 7
    assert Counters(path).spent() == 7


def test_rate_limit_is_rolling_and_polling_is_free() -> None:
    now = 10.0
    config = Settings(requests_per_minute=2)
    budget = SessionBudget(config, clock=lambda: now)
    budget.authorize(billable=False)
    now = 50
    budget.authorize(billable=True)
    now = 69
    with pytest.raises(LimitReached, match="minute"):
        budget.authorize(billable=True)
    assert budget.counters.spent() == 1
    now = 70
    budget.authorize(billable=True)
    with pytest.raises(LimitReached, match="minute"):
        budget.authorize(billable=False)
    other = SessionBudget(config)
    other.authorize(billable=True)
    assert budget.counters.spent() == 3


def test_daily_reset_and_closed_storage(tmp_path: Path) -> None:
    day = date(2026, 12, 31)
    counters = Counters(tmp_path / "shared.db", day=lambda: day)
    counters.charge(1)
    with pytest.raises(LimitReached, match="daily"):
        counters.charge(1)
    day += timedelta(days=1)
    assert not counters.spent()
    counters.charge(1)
    with pytest.raises(LimitReached, match="storage"):
        Counters(tmp_path).charge(3)


async def test_every_retry_is_limited_before_http(settings: Settings, api: MockSarvam) -> None:
    budget = SessionBudget(settings.model_copy(update={"daily_credit_limit": 2}))
    for _ in range(3):
        api.respond({}, 429)
    async with SarvamClient(settings, budget=budget, transport=api) as client:
        with pytest.raises(LimitReached, match="daily"):
            await client.chat(ChatRequest(messages=[ChatMessage(role="user", content="hello")]))
    assert len(api.requests) == budget.counters.spent() == 2


async def test_mixed_language_retry_respects_the_same_budget(
    settings: Settings, api: MockSarvam
) -> None:
    budget = SessionBudget(settings.model_copy(update={"daily_credit_limit": 2}))
    api.respond(_decisions())
    api.respond(_warning("The language is wrong. Do not synthesize this."))
    async with SarvamClient(settings, budget=budget, transport=api) as client:
        with pytest.raises(LimitReached, match="daily"):
            await Shield(client).analyze(
                ShieldRequest(source="A sample", language_code="te-IN", mix_english=True)
            )
    assert len(api.requests) == budget.counters.spent() == 2


async def test_cache_and_silent_audio_still_work_after_last_credit(
    settings: Settings, api: MockSarvam
) -> None:
    budget = SessionBudget(settings.model_copy(update={"daily_credit_limit": 1}))
    api.respond(
        {
            "choices": [{"message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }
    )
    request = ChatRequest(messages=[ChatMessage(role="user", content="hello")])
    cfg = settings.model_copy(update={"mock_tts": True})
    async with SarvamClient(cfg, budget=budget, transport=api) as client:
        assert (await client.chat(request)).text == "ok"
        assert (await client.chat(request)).text == "ok"
        assert (await client.text_to_speech(SpeechRequest(text="ok", language_code="en-IN"))).mocked
    assert len(api.requests) == budget.counters.spent() == 1


async def test_budget_exhaustion_is_preview_only_for_presets(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def blocked(*args: object) -> httpx.Response:
        raise AssertionError("A blocked call reached HTTP")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked)
    config = settings.model_copy(update={"daily_credit_limit": 0})
    work = Workspace(config)
    check = work.shield("English")
    training = work.training("English", "upi_collect")
    chat = work.counter("English", "confused_uncle")
    cases: list[tuple[Mode, View]] = [("shield", check), ("drill", training), ("honeypot", chat)]
    for mode, view in cases:
        await work.run(mode, view, config)
        assert view.preview and view.limit == "daily"
    with pytest.raises(LimitReached, match="daily"):
        await work.run("shield", check, config, "My own message")
    assert not check.shield and not check.can_contribute
    work.activity.drain()
    assert work.activity.calls == 0 and not work.budget.counters.spent()


def test_aggregates_exclude_rare_cells_and_old_checks(tmp_path: Path) -> None:
    path = tmp_path / "stats.db"
    day = date(2026, 1, 1)
    stats = Counters(path, day=lambda: day)
    stats.record("south", "upi_collect")
    stats.record("north", "upi_collect")
    stats.record("south", "upi_collect")
    assert not stats.regional()
    day += timedelta(days=29)
    stats.record("south", "upi_collect")
    assert stats.regional() == {("south", "upi_collect"): 3}
    day += timedelta(days=1)
    assert not stats.regional()
    with pytest.raises(ValueError):
        stats.record("south", "safe")
    stats.record("west", "job_scam")
    with sqlite3.connect(path) as db:
        assert [r[1] for r in db.execute("PRAGMA table_info(counts)")] == [
            "day",
            "region",
            "category",
            "n",
        ]
        assert db.execute("SELECT SUM(n) FROM counts").fetchone() == (2,)
