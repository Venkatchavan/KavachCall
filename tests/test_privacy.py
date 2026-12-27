"""Test the actual privacy boundary at the HTTP transport with fictional data."""

import json

import pytest

from app.core.privacy import mask_text
from app.models.schemas import DocumentRequest, ShieldRequest, TranscriptionRequest
from app.modules.drill import DrillSession, process_turn
from app.modules.honeypot import Honeypot
from app.modules.shield import Shield
from app.services.sarvam_client import SarvamClient
from app.ui_session import Review, View
from tests.fakes import MockSarvam
from tests.test_drill import _queue
from tests.test_honeypot import _choice, _findings
from tests.test_shield import _audio_reply, _decisions, _document_job, _warning

_TEXT = (
    "Share OTP 987654 and PIN ४३२१. Aadhaar 1234-1111-2222. Bank account 001122339988. "
    "Email indie.person@demo.example or pay friend@bank. IFSC DEMO0001234. "
    "PAN ABCDE1234F. Verify at https://demo.example/path?token=veryprivate"
)
_SECRETS = (
    "987654",
    "४३२१",
    "1234",
    "1111",
    "2222",
    "001122339988",
    "indie.person",
    "friend@",
    "DEMO000",
    "ABCDE",
    "veryprivate",
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("OTP ५४३२१०", "OTP [SIX_DIGITS]"),
        ("ಓಟಿಪಿ ೬೧\u200b೨೩-೪೫", "ಓಟಿಪಿ [SIX_DIGITS]"),
        ("Card ४३२१ ७६५४ ३२१० ८७६५", "Card [NUMBER]"),
        ("PIN 1 2 3 4", "PIN [FOUR_DIGITS]"),
        ("PIN one two three four", "PIN [SPOKEN_CODE]"),
        ("PIN দুই চার তিন এক", "PIN [SPOKEN_CODE]"),
        ("PIN ஒன்று இரண்டு மூன்று நான்கு", "PIN [SPOKEN_CODE]"),
        ("PIN ఒకటి రెండు మూడు నాలుగు", "PIN [SPOKEN_CODE]"),
        ("PIN ഒന്ന് രണ്ട് മൂന്ന് നാല്", "PIN [SPOKEN_CODE]"),
        ("PIN એક બે ત્રણ ચાર", "PIN [SPOKEN_CODE]"),
        ("UPI name @ okbank", "UPI [HANDLE]"),
        ("Click upi://pay?pa=demo@bank&am=500", "Click [LINK]"),
        ("Call +91 (98765) 43210", "Call +[TWELVE_DIGITS]"),
    ],
)
def test_multilingual_mask_is_repeatable(raw: str, expected: str) -> None:
    masked = mask_text(raw).strip()
    assert masked == expected and mask_text(masked) == masked


@pytest.mark.parametrize("source", ["text", "document", "voice"])
async def test_shield_never_caches_raw_extractions_or_forwards_secrets(
    source: str,
    api: MockSarvam,
    client: SarvamClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    if source == "document":
        request = ShieldRequest(source=DocumentRequest(document=b"sample PDF"))
        _document_job(api, text=_TEXT)
    elif source == "voice":
        request = ShieldRequest(source=TranscriptionRequest(audio=b"example WAV"))
        api.respond({"transcript": _TEXT, "language_code": "en-IN"})
    else:
        request = ShieldRequest(source=_TEXT)
    api.respond(_decisions())
    api.respond(_warning())
    api.respond(_audio_reply())
    detector = Shield(client)
    result = await detector.analyze(request)
    count = len(api.requests)
    await detector.analyze(request)
    assert len(api.requests) == count
    decision, chat, voice = [json.loads(r.content) for r in api.requests[-3:]]
    assert decision["state"] == chat["messages"][1]["content"]
    assert "[SIX_DIGITS]" in decision["state"] and "[LINK]" in decision["state"]
    assert voice["text"] == result.explanation
    assert client.cache
    exposed = str([decision, chat, voice]) + caplog.text
    exposed += " ".join(v.decode("utf-8") for v in client.cache._values.values())
    assert all(value not in exposed for value in _SECRETS)


async def test_drill_review_matches_wire_and_saved_reply(
    client: SarvamClient, api: MockSarvam
) -> None:
    pending = Review.prepare("drill", View("English"), _TEXT)
    assert isinstance(pending.source, str) and pending.source == pending.preview
    session = DrillSession(scenario="kyc_urgent")
    _queue(api, "otp")
    await process_turn(session, pending.source, client)
    state = json.loads(json.loads(api.requests[0].content)["state"])
    assert session.history[0].user.message == state["learner_reply"] == pending.preview
    assert all(value not in str(state) + repr(pending) for value in _SECRETS)


async def test_honeypot_review_keeps_local_evidence_out_of_both_passes(
    client: SarvamClient, api: MockSarvam
) -> None:
    message = _TEXT + " Secret 332211 [N332211]."
    pending = Review.prepare("honeypot", View("English"), message)
    api.respond(_choice(0))
    api.respond(_findings())
    agent = Honeypot()
    assert isinstance(pending.source, str)
    await agent.process_turn(pending.source, client)
    assert json.loads(api.requests[1].content)["messages"][1]["content"] == pending.preview
    assert agent.intel.bank_accounts == ["001122339988"]
    assert agent.intel.upi_ids == ["friend@bank"]
    assert "987654" not in agent.generate_1930_report()
    wire = str([json.loads(r.content) for r in api.requests]) + repr(pending)
    assert all(value not in wire for value in (*_SECRETS, "332211"))
