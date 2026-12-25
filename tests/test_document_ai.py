"""Document AI job submission, bounded polling, and result handling."""

import pytest

from app.config import Settings
from app.models.schemas import DocumentRequest
from app.services.sarvam_client import SarvamClient, SarvamError
from tests.fakes import MockSarvam, metrics

REQUEST = DocumentRequest(document=b"%PDF-sample", language="hi-IN")
JOB = "sample-job_001"


@pytest.mark.parametrize("status", ["completed", "partially_completed"])
async def test_document_job_lifecycle(
    client: SarvamClient, api: MockSarvam, caplog: pytest.LogCaptureFixture, status: str
) -> None:
    api.respond({}, 503)
    api.respond({"job_id": JOB, "status": "pending"}, 201)
    api.respond({"job_id": JOB, "status": "running", "usage": {"pages_processed": 1}})
    api.respond({"job_id": JOB, "status": status, "usage": {"pages_processed": 2}})
    api.respond(
        {
            "job_id": JOB,
            "status": status,
            "type": "digitise",
            "documents": [
                {
                    "pages": [
                        {"page_num": 2, "blocks": [{"reading_order": 1, "text": "third"}]},
                        {
                            "page_num": 1,
                            "blocks": [
                                {"reading_order": 2, "text": "second"},
                                {"reading_order": 1, "text": "first"},
                            ],
                        },
                    ],
                }
            ],
        }
    )

    result = await client.parse_document(REQUEST)
    assert result.status == status
    assert [page.text for page in result.pages] == ["first\nsecond", "third"]
    assert await client.parse_document(REQUEST) == result

    submit, retry, pending, done, results = api.requests
    assert submit.method == retry.method == "POST"
    assert submit.url.path == retry.url.path == "/doc-ai/v1/job/parse"
    assert submit.headers["Idempotency-Key"] == retry.headers["Idempotency-Key"]
    assert all(req.headers["api-subscription-key"] == "test-doc" for req in api.requests)
    for post in (submit, retry):
        assert REQUEST.document in post.content
        assert b'name="language"' in post.content and b"hi-IN" in post.content
        assert b'name="output_format"' in post.content and b"json" in post.content
    assert pending.method == done.method == results.method == "GET"
    assert pending.url.path == done.url.path == f"/doc-ai/v1/job/{JOB}/status"
    assert results.url.path == f"/doc-ai/v1/job/{JOB}/results"

    entries = metrics(caplog)
    assert entries[0].attempts == 2
    assert sum(entry.pages_processed for entry in entries) == 2
    assert sum(entry.output_characters for entry in entries) == len("firstsecondthird")
    assert entries[-1].outcome == "cache_hit"
    assert all(JOB not in entry.endpoint for entry in entries)


@pytest.mark.parametrize("status", ["failed", "rejected"])
async def test_failed_job_never_fetches_results(
    client: SarvamClient, api: MockSarvam, status: str
) -> None:
    api.respond({"job_id": JOB, "status": "pending"}, 201)
    api.respond({"job_id": JOB, "status": status})
    with pytest.raises(SarvamError, match="processing failed"):
        await client.parse_document(REQUEST)
    assert len(api.requests) == 2


async def test_job_polling_has_deadline(settings: Settings, api: MockSarvam) -> None:
    config = settings.model_copy(
        update={"document_timeout_seconds": 0.01, "document_poll_seconds": 10.0}
    )
    api.respond({"job_id": JOB, "status": "pending"}, 201)
    async with SarvamClient(config, transport=api) as client:
        with pytest.raises(SarvamError, match="timed out"):
            await client.parse_document(REQUEST)
    assert len(api.requests) == 1


async def test_job_id_is_validated_before_building_paths(
    client: SarvamClient, api: MockSarvam
) -> None:
    api.respond({"job_id": "../../other", "status": "pending"}, 201)
    with pytest.raises(SarvamError, match="invalid response"):
        await client.parse_document(REQUEST)
    assert len(api.requests) == 1
