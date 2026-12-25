# kavach-ai

Shield analyzes text messages, screenshots, PDFs, and voice notes for signs of a
scam. It returns a risk score, a category, specific red flags, a two-sentence
explanation, and WAV audio. Scam Drill lets you practice responding to a
fictional caller and review your decisions. Honeypot is still a placeholder.

## Run locally

Use Python 3.11 or later. From the repository root, install the development
dependencies and run the checks.

```sh
uv venv --python 3.11
uv pip install -r requirements-dev.txt
make run
make test
make check
```

With standard Python tooling, the equivalent setup commands are
`python3.11 -m venv .venv` and
`.venv/bin/python -m pip install -r requirements-dev.txt`.
The Makefile uses `.venv/bin/python` when available. Override it with
`make test PYTHON=/path/to/python` if needed.

- `make run` checks configuration, opens and closes the client, and exits.
  By default it produces 100 ms of silent WAV data in memory. It skips synthesis
  when live TTS is enabled. The startup check never contacts Sarvam.
- `make test` runs pytest with isolated settings and an HTTPX mock transport.
- `make check` checks formatting, lint rules, and strict types with Ruff and mypy.

## Configure live calls

If you don't have a local configuration, copy `.env.example` to `.env` in the
working directory. `APP_ENV` defaults to `development`. Environment variables
override the file. Keep real credentials out of Git.

| Client method | Request | Product and API reference | Environment variable |
| --- | --- | --- | --- |
| `chat`, `chat_json` | `ChatRequest` | [Sarvam 105B chat](https://docs.sarvam.ai/api/token-factory/chat-completions) | `SARVAM_API_KEY_LLM` |
| `decide` | `PrismRequest` | [Sarvam Prism decisions](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism) | `SARVAM_API_KEY_LLM` |
| `speech_to_text` | `TranscriptionRequest` | [Saaras v4 transcription](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/rest-api) | `SARVAM_API_KEY_VOICE` |
| `text_to_speech` | `SpeechRequest` | [Bulbul v4 Flash synthesis](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/rest-api) | `SARVAM_API_KEY_VOICE` |
| `parse_document` | `DocumentRequest` | [Document AI Parse](https://docs.sarvam.ai/api-reference/doc-ai/job/parse) | `SARVAM_API_KEY_DOC` |

Set `MOCK_TTS=false` for live synthesis. Other methods always need their
respective key. A live request sends its input to Sarvam and can consume credits.

## Use the client

Reuse one client within an asyncio event loop to share its connection pool and
cache. The example forces mock mode so it works without credentials.

```python
import asyncio

from app.config import Settings
from app.models.schemas import SpeechRequest
from app.services.sarvam_client import SarvamClient, SarvamError


async def example() -> None:
    async with SarvamClient(Settings(mock_tts=True)) as client:
        try:
            result = await client.text_to_speech(
                SpeechRequest(text="नमस्ते", language_code="hi-IN")
            )
        except SarvamError as error:
            print(str(error))
            return
        print(len(result.audio), result.mocked)


asyncio.run(example())
```

## Analyze a message with Shield

This example uses live analysis credits. Set `MOCK_TTS=false` and configure
the voice key to hear a spoken warning. With `MOCK_TTS=true`, the audio is
silent and the client logs `MOCK_TTS active`.

```python
import asyncio

from app.config import Settings
from app.models.schemas import ShieldRequest
from app.modules.shield import Shield, ShieldInputError
from app.services.sarvam_client import SarvamClient, SarvamError


async def analyze() -> None:
    request = ShieldRequest(
        source="The recruiter is asking me to pay a fee before the interview.",
        language_code="kn-IN",
    )
    async with SarvamClient(Settings()) as client:
        try:
            result = await Shield(client).analyze(request)
        except (ShieldInputError, SarvamError) as error:
            print(str(error))
            return
        print(result.category, result.risk_score, result.latency_ms)
        print(result.explanation, result.helpline_action)
        # Pass result.audio_bytes to a WAV player.


asyncio.run(analyze())
```

For attachments, import `DocumentRequest` or `TranscriptionRequest` from
`app.models.schemas` and pass the input bytes in `source`.

| Input | Value for `source` |
| --- | --- |
| Screenshot | `DocumentRequest(document=data, file_format="png")` |
| Bill | `DocumentRequest(document=data, file_format="pdf")` |
| WhatsApp Ogg/Opus recording | `TranscriptionRequest(audio=data, audio_format="ogg", mode="transcribe")` |

The output language can be Hindi (`hi-IN`), Kannada (`kn-IN`), Tamil (`ta-IN`),
Telugu (`te-IN`), or English (`en-IN`, the default). Voice notes use the
[Saaras REST API](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/rest-api)
for clips up to 30 seconds. Leave the source language unset. The detected
language is returned in `detected_language`, even when requesting translation.

Shield hashes the original content, extraction options, and target language
before extraction. It stops on partial OCR or blank text. Prism estimates the
probability of a scam and selects a category in one request. In parallel,
105B generates the explanation and red flags. Shield checks the JSON, sentence
count, and writing system before requesting audio. The reporting action
comes from the app and points to India's [National Cyber Crime Reporting Portal](https://cybercrime.gov.in/).
Model predictions can be wrong. A `safe` label does not verify a sender's identity.

## Practice with Scam Drill

Choose `digital_arrest` for a fake police call, `upi_collect` for an OLX buyer
claiming a payment request will pay you, or `kyc_urgent` for a fake bank manager
threatening to freeze your account. Each scenario supports English, Hindi,
Kannada, Tamil, Hinglish, and Kanglish.

This example uses live Prism and 105B calls even when `MOCK_TTS=true`. Use
fictional details only. Drill masks common number and payment address formats
before sending text to Prism or saving it in the session. Voice clips go to
Saaras for transcription before masking.

```python
import asyncio

from app.config import Settings
from app.modules.drill import DrillSession, evaluate_session, process_turn
from app.services.sarvam_client import SarvamClient


async def practice() -> None:
    session = DrillSession(scenario="kyc_urgent", language="English")
    print(session.opening)
    async with SarvamClient(Settings()) as client:
        while not session.is_complete:
            reply = await asyncio.to_thread(input, "Your reply > ")
            turn = await process_turn(session, reply, client)
            print(turn.reply)
            # Play turn.audio_bytes as WAV for the spoken version.
    card = evaluate_session(session)
    print("Scam Survival Score", card.scam_survival_score)
    print(*card.tactics_used, sep=", ")
    print(*card.did_right, *card.did_wrong, card.family_safe_word_card, sep="\n")


asyncio.run(practice())
```

`process_turn` accepts text, WAV bytes, or a `TranscriptionRequest`. Each
successful exchange counts as one turn. The session ends after six turns or
when Prism detects that the learner chose to hang up, block, or report the caller.

`evaluate_session` runs locally after any completed turn. The score starts at
100 and stops at zero. Each turn deducts 30 points for agreeing to transfer
money, 25 each for sharing an OTP or PIN, 15 for an Aadhaar number, and 5 for a
UPI ID. The shareable Family Safe-Word Card leaves the private word off the card.

## Operational behavior

- HTTP 429 and 5xx responses get up to three attempts with exponential backoff
  and jitter. Other HTTP errors and transport failures surface immediately as
  `SarvamError`. Its message is safe to display. Its `product` and `status_code`
  fields support recovery logic. Treat a failed call as an unavailable result.
- Document parsing submits a single PDF or image with an idempotency key,
  polls every `DOCUMENT_POLL_SECONDS` (2 by default), and bounds the polling
  phase with `DOCUMENT_TIMEOUT_SECONDS` (120 by default). Check
  `result.status` for `partially_completed` before using the ordered pages.
  [Sarvam describes the JSON results and page layout here.](https://docs.sarvam.ai/doc-ai/parse/response-format)
- With `ENABLE_CACHE=true`, a SHA-256 digest of the product, request options,
  and file contents identifies a cached result. Identical concurrent calls
  share a successful cache fill. The default lifetime is 300 seconds
  (`CACHE_TTL_SECONDS`), with a 16 MiB budget for serialized responses
  (`CACHE_MAX_BYTES`). Errors and oversized responses are never stored.
  Responses can contain sensitive data. Disable caching when retention is
  inappropriate, or isolate clients by trust boundary. Closing the client
  clears its cache.
- The `app.core.telemetry` logger emits one JSON metric at INFO level per
  endpoint operation. Latency includes retries. Token counts come from chat
  and decisions responses. Character counts measure synthesis input,
  transcripts, and OCR block text. Terminal document usage provides page
  counts. Cache hits and mock responses report zero upstream usage.

## Project tree

```text
kavach-ai/
├── .env.example
├── .gitignore
├── LICENSE
├── Makefile
├── README.md
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
├── app/
│   ├── __init__.py
│   ├── __main__.py
│   ├── config.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── cache.py
│   │   └── telemetry.py
│   ├── models/
│   │   ├── __init__.py
│   │   └── schemas.py
│   ├── modules/
│   │   ├── __init__.py
│   │   ├── drill.py
│   │   ├── honeypot.py
│   │   └── shield.py
│   ├── prompts/
│   │   ├── __init__.py
│   │   └── scenarios.py
│   └── services/
│       ├── __init__.py
│       ├── _responses.py
│       └── sarvam_client.py
└── tests/
    ├── __init__.py
    ├── conftest.py
    ├── fakes.py
    ├── test_config_and_schemas.py
    ├── test_core.py
    ├── test_document_ai.py
    ├── test_drill.py
    ├── test_sarvam_client.py
    └── test_shield.py
```
