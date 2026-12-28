"""Publication, safety and failure boundaries for operator-only advisory discovery."""

import json
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from app import alerts
from app.config import Settings
from app.core.usage import LimitReached, today
from app.modules.advisories import REFERENCES, WINDOW, Notice, public_notices
from app.services.advisory_search import SearchError, discover

_URL = "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2000001"


def _candidate(number: int = 1) -> dict[str, str]:
    return {
        "url": _URL[:-1] + str(number),
        "published": str(today() - timedelta(days=1)),
        "scenario": "electricity",
    }


@pytest.mark.parametrize(
    "url",
    [
        "http://pib.gov.in/PressReleasePage.aspx?PRID=2000001",
        _URL.replace("pib.gov.in", "pib.gov.in.example"),
        _URL.replace("pib.gov.in", "pib.gov.in@evil.example"),
        _URL.replace("www.", "user@"),
        _URL + "&next=https://example.org",
        _URL + "#anything",
        _URL + "\n",
        _URL + "&PRID=3000000",
        _URL.replace("PressReleasePage", "redirect"),
        "https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=abc",
        "https://www.cert-in.org.in/",
    ],
)
def test_only_direct_official_notices_are_accepted(url: str) -> None:
    with pytest.raises(ValidationError):
        Notice.model_validate_json(json.dumps({**_candidate(), "url": url}))


def test_drafts_cannot_be_published_without_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reviewed = tmp_path / "reviewed.json"
    monkeypatch.setattr(alerts, "REVIEWED", reviewed)
    drafts = [_candidate(i) for i in (1, 2, 3)]
    drafts.append({**drafts[0], "url": _URL + "&lang=2&reg=48"})
    alerts.PENDING.parent.mkdir()
    alerts.PENDING.write_text(json.dumps(drafts))
    original = public_notices(reviewed)
    assert not any(item.url == _URL for item in original)
    assert public_notices(alerts.PENDING) == original
    answers = iter(("APPROVE", "REJECT", "yes"))
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert alerts.main(["review"]) == 0
    assert json.loads(reviewed.read_text()) == [{**drafts[0], "approved_on": str(today())}]
    assert json.loads(alerts.PENDING.read_text()) == [drafts[2]]
    assert {n.url for n in public_notices(reviewed)} == {_URL, *(n.url for n in original)}
    assert len(public_notices(reviewed)) == len(original) + 1


def test_expired_future_and_invalid_entries_never_appear(tmp_path: Path) -> None:
    path = tmp_path / "approved.json"
    baseline = public_notices(path)
    assert all(n in REFERENCES for n in baseline)
    yesterday = str(today() - timedelta(days=1))
    tomorrow = str(today() + timedelta(days=1))
    expired = str(today() - WINDOW)
    path.write_text(
        json.dumps(
            [
                {**_candidate(1), "published": expired, "approved_on": yesterday},
                {**_candidate(2), "approved_on": tomorrow},
                {**_candidate(3), "published": tomorrow, "approved_on": yesterday},
                {**_candidate(4), "approved_on": expired},
            ]
        )
    )
    assert public_notices(path) == baseline
    for body in ("{", '[{"url":"javascript:bad"}]', json.dumps([_candidate()])):
        path.write_text(body)
        assert public_notices(path) == baseline
    assert [n.published for n in baseline] == sorted((n.published for n in baseline), reverse=True)


def test_discovery_opt_in_and_local_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[bool] = []

    async def fake(_: Settings, *, topic: str) -> list[Notice]:
        assert topic == "digital_arrest"
        calls.append(True)
        return [Notice.model_validate_json(json.dumps(_candidate())), *REFERENCES]

    monkeypatch.setattr(alerts, "discover", fake)
    monkeypatch.setattr(alerts, "REVIEWED", Path("approved.json"))
    with pytest.raises(SystemExit):
        alerts.main(["discover"])
    assert not calls and not alerts.PENDING.exists()
    for _ in range(2):
        assert alerts.main(["discover", "--live"]) == 0
    assert json.loads(alerts.PENDING.read_text()) == [_candidate()]
    assert len(calls) == 2 and not Path("approved.json").exists()


def _stream(*events: dict[str, object]) -> str:
    return "".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n"


_INPUT: dict[str, object] = {
    "type": "tool-input-available",
    "toolName": "web_search",
    "toolCallId": "search",
}
_RESULT: dict[str, object] = {"type": "tool-output-available", "toolCallId": "search"}
_FINISH: dict[str, object] = {"type": "finish", "finishReason": "stop"}


def _output(*rows: dict[str, str]) -> dict[str, object]:
    return {"type": "data-output", "data": {"output": {"notices": rows}}}


def _transport(calls: list[httpx.Request], stream: str, status: int = 200) -> httpx.MockTransport:
    def serve(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.url.host == "chat.sarvamclaw.sarvam.ai"
        assert request.headers["Authorization"] == "Bearer test-llm"
        assert request.headers["X-Panja-Origin"] == "managed_agents"
        if request.url.path == "/v2/agents":
            return httpx.Response(201, json={"id": "agent_1"})
        if request.url.path == "/v1/conversations":
            return httpx.Response(200, json={"id": "session_1"})
        if request.url.path == "/v1/responses":
            return httpx.Response(
                status, text=stream, headers={"content-type": "text/event-stream"}
            )
        return httpx.Response(204)

    return httpx.MockTransport(serve)


async def test_one_private_search_filters_untrusted_output_and_cleans_up(
    settings: Settings,
) -> None:
    calls: list[httpx.Request] = []
    stream = _stream(
        _INPUT,
        _RESULT,
        {"type": "text-delta", "delta": "ignored"},
        _output(
            _candidate(),
            {**_candidate(), "url": _URL + "&lang=2"},
            {**_candidate(2), "url": "https://pib.gov.in.evil.example"},
            {**_candidate(3), "approved_on": str(today())},
            {**_candidate(4), "published": str(today() - WINDOW)},
        ),
        _FINISH,
    )
    results = await discover(settings, transport=_transport(calls, stream))
    assert len(results) == 1 and results[0].url == _URL
    assert [request.url.path for request in calls] == [
        "/v2/agents",
        "/v2/agents/agent_1/versions",
        "/v2/agents/agent_1/deploy",
        "/v1/conversations",
        "/v1/responses",
        "/v2/agents/agent_1/undeploy",
        "/v2/agents/agent_1",
    ]
    assert calls[-1].method == "DELETE"
    definition = json.loads(calls[0].content)["settings"]
    tools = definition["builtin_tools"]
    assert {name for name, enabled in tools.items() if enabled} == {"web_search"}
    assert set(tools["web_search"]["allowed_domains"]) == {
        "pib.gov.in",
        "rbi.org.in",
        "cert-in.org.in",
    }
    assert definition["output_schema"]["additionalProperties"] is False
    assert json.loads(calls[4].content)["id"] == "session_1"


@pytest.mark.parametrize(
    ("stream", "status"),
    [
        (_stream(_INPUT, _RESULT, _output(_candidate())), 200),
        (_stream(_output(_candidate()), _FINISH), 200),
        (_stream(_INPUT, _RESULT, {"type": "data-turn-limit"}, _FINISH), 200),
        (_stream(_INPUT, _RESULT, {"type": "data-output-error"}, _FINISH), 200),
        ("data: invalid\n", 200),
        ("sensitive provider error", 429),
        ("sensitive provider error", 503),
    ],
)
async def test_failed_turn_never_replays_a_paid_request(
    settings: Settings, stream: str, status: int
) -> None:
    calls: list[httpx.Request] = []
    with pytest.raises(SearchError) as error:
        await discover(settings, transport=_transport(calls, stream, status))
    assert "sensitive" not in str(error.value) and "test-llm" not in str(error.value)
    assert sum(request.url.path == "/v1/responses" for request in calls) == 1
    assert calls[-1].method == "DELETE" and calls[-1].url.path == "/v2/agents/agent_1"


async def test_no_traffic_without_credentials_or_daily_budget(settings: Settings) -> None:
    calls: list[httpx.Request] = []
    transport = _transport(calls, "")
    with pytest.raises(SearchError):
        await discover(Settings(), transport=transport)
    with pytest.raises(LimitReached):
        await discover(settings.model_copy(update={"daily_credit_limit": 0}), transport=transport)
    assert not calls
