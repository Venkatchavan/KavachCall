"""Offline coverage, run compatibility and UI checks for the labelled test set."""

import csv
import io
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from app import benchmark_ui
from app.config import Settings
from app.core.usage import LimitReached, SessionBudget
from app.evaluate import CASES, CORPUS_ID, Outcome, Report, export_cases, published_report
from app.i18n import catalogue
from app.languages import CODES, SCRIPTS, has_script


def test_corpus_coverage_and_export() -> None:
    assert len(CASES) == len({c.text for c in CASES}) == len({c.name for c in CASES}) == 192
    for language in CODES:
        cases = [c for c in CASES if c.language == language]
        assert Counter(c.expected for c in cases) == {
            "digital_arrest": 4,
            "upi_collect": 4,
            "kyc_phishing": 4,
            "job_scam": 4,
            "safe": 8,
        }
        assert all(has_script(c.text, SCRIPTS[language]) for c in cases)
        assert all(c.text[0] not in "=+-@" and "://" not in c.text for c in cases)
        rows = list(csv.DictReader(io.StringIO(export_cases(cases, None).decode("utf-8-sig"))))
        assert len(rows) == 24
        assert [r["message"] for r in rows] == [c.text for c in cases]
        assert "outcome" not in rows[0]


def _report() -> Report:
    results: dict[str, Outcome] = {c.name: "review" for c in CASES}
    results[CASES[0].name] = "correct"
    results[CASES[1].name] = "missed_scam"
    results[CASES[2].name] = "wrong_category"
    results[CASES[3].name] = "error"
    results[next(c.name for c in CASES if c.expected == "safe")] = "false_alarm"
    return Report(corpus_id=CORPUS_ID, completed_at=datetime.now(UTC), cases=results)


def test_results_require_same_cases_and_valid_labels(tmp_path: Path) -> None:
    path = tmp_path / "results.json"
    assert published_report(path) is None
    report = _report()
    path.write_text(report.model_dump_json())
    assert published_report(path) == report
    assert report.breakdown(CASES) == {
        "correct": 1,
        "review": 187,
        "missed_scam": 1,
        "wrong_category": 1,
        "false_alarm": 1,
        "error": 1,
    }
    assert report.breakdown(CASES[-24:]) == {"review": 24}
    invalid: tuple[dict[str, object], ...] = (
        {"corpus_id": "outdated"},
        {"cases": {}},
        {"cases": {**report.cases, "injected": "correct"}},
        {"cases": {**report.cases, CASES[0].name: "false_alarm"}},
        {"cases": {**report.cases, CASES[-1].name: "missed_scam"}},
        {"cases": {**report.cases, CASES[0].name: "invented"}},
        {"score": 100},
    )
    for changes in invalid:
        path.write_text(json.dumps({**report.model_dump(mode="json"), **changes}))
        assert published_report(path) is None
    path.write_text("{broken")
    assert published_report(path) is None
    assert b"missed_scam" in export_cases(CASES[:2], report)


def test_batch_wait_respects_existing_rate_and_budget(settings: Settings) -> None:
    now = [5.0]
    budget = SessionBudget(settings.model_copy(update={"requests_per_minute": 3}), lambda: now[0])
    assert budget.delay_for(2) == 0
    for _ in range(2):
        budget.authorize(billable=True)
    now[0] += 25
    assert budget.delay_for(2) == 35
    with pytest.raises(LimitReached):
        budget.delay_for(4)
    now[0] += 35
    assert budget.delay_for(2) == 0
    budget.authorize(billable=True)
    assert budget.counters.spent() == 3


def _panel(monkeypatch: pytest.MonkeyPatch) -> AppTest:
    async def blocked(*args: object) -> httpx.Response:
        raise AssertionError("A dashboard must never submit a message")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked)
    monkeypatch.setenv("DAILY_CREDIT_LIMIT", "0")
    ui = Path(__file__).resolve().parents[1] / "app" / "ui.py"
    app = AppTest.from_file(str(ui), default_timeout=10).run()
    app.session_state.accuracy = True
    app.run()
    assert not app.exception
    return app


def _markup(app: AppTest) -> str:
    return "\n".join(e.value for e in app.html if 'class="bench-' in e.value)


def test_dashboard_offline_filters_pages_and_language(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(benchmark_ui, "published_report", lambda: None)
    app = _panel(monkeypatch)
    body = _markup(app)
    assert "192" in body and "128" in body and "64" in body and "%" not in body
    assert any("fictional examples" in label.value for label in app.caption)
    assert CASES[0].text in body and app.button(key="case_prev").disabled
    app.button(key="case_next").click().run()
    assert CASES[0].text not in _markup(app)
    app.selectbox(key="case_language").select("Hindi").run()
    assert app.button(key="case_prev").disabled
    assert "24" in _markup(app) and CASES[0].text not in _markup(app)
    app.selectbox(key="case_label").select("kyc_phishing").run()
    assert _markup(app).count("<article") == 4 and app.button(key="case_next").disabled
    app.selectbox(key="language").select("Kannada").run()
    assert not app.exception and app.session_state.case_language == "Hindi"
    assert app.session_state.case_label == "kyc_phishing"
    assert catalogue("Kannada")["bench_total"] in _markup(app)
    assert not app.session_state.work.activity.calls and not Settings().usage_db.exists()


def test_dashboard_excludes_errors_and_reviews_from_accuracy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(benchmark_ui, "published_report", _report)
    app = _panel(monkeypatch)
    assert "25.0%" in _markup(app) and "4 / 192" in _markup(app)
    app.selectbox(key="case_language").select("Bengali").run()
    assert "0 / 24" in _markup(app) and "%" not in _markup(app)
    assert not app.exception and not app.session_state.work.activity.calls
