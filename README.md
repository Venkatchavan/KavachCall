# Kavach AI

_A three-in-one Streamlit app for checking suspicious messages, practising scam calls and
organizing evidence in Indian languages._

---

## 🎯 The problem

A parent receives a bank warning in a WhatsApp voice note. A seller gets a QR code
from a buyer who says it will release a payment. Both have to decide what to do
before they can ask someone they trust. If the conversation escalates, the phone
numbers, payment addresses and links can be scattered across a long chat.

Kavach AI brings three tasks into one screen. **Shield** explains the warning signs,
**Drill** lets a learner practise a response, and **Honeypot** turns incoming messages
into a record they can review. Choose English, Hindi, Kannada, Tamil or Hinglish in
the sidebar.

## 🚀 Run locally

Use Python 3.11 or later. These commands use macOS or Linux. If you already have a
checkout, start in the repository root and skip the first two lines.

```sh
git clone https://github.com/Venkatchavan/KavachCall.git kavach-ai
cd kavach-ai
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
make ui
```

Open [localhost:8501](http://localhost:8501). Without Make, run
`.venv/bin/python -m streamlit run app/ui.py`. For an app-only install, use
`requirements.txt` in place of `requirements-dev.txt`.

### A one-click demo in each tab

Press **Try Sample** on any tab. No file upload or microphone is required.

| Tab | Example | What to look for |
| --- | --- | --- |
| **Shield (Detect)** | SMS threatening a KYC account freeze | See the risk estimate, category, specific warning signs and two-sentence explanation. |
| **Drill (Train)** | UPI collect request from an OLX buyer | Watch a practice refusal, then review the score, tactics and Family Safe-Word Card. |
| **Honeypot (Counter)** | Fictional bank message with a payment address and link | Review the unsent reply, copy the short description or download a timestamped report. |

With the relevant keys configured, the buttons use live services and can consume
credits. With no keys, the buttons run **local previews** against fixed responses.
A sample that times out after seven seconds or raises a provider error can also
switch to a labeled preview. A failed Honeypot pass can still return local evidence.
Custom inputs never receive a canned assessment. Preview requests bypass the live
cache and do not count as network calls.

## ⚙️ Configure Sarvam

To use live services, copy [`.env.example`](.env.example) to `.env` if you don't
already have one. Set only the credentials needed for the features you use.
Restart Streamlit after editing the file.

```sh
cp -n .env.example .env
```

```dotenv
APP_ENV=development
MOCK_TTS=true
ENABLE_CACHE=true
SARVAM_API_KEY_LLM=
SARVAM_API_KEY_VOICE=
SARVAM_API_KEY_DOC=
CACHE_TTL_SECONDS=300
CACHE_MAX_BYTES=16777216
DOCUMENT_POLL_SECONDS=2
DOCUMENT_TIMEOUT_SECONDS=120
```

- **Mock TTS** starts from `MOCK_TTS`. When enabled, Shield and Drill skip Bulbul
  and return silent WAV data. Turn it off and run another check or turn to hear
  speech. Voice input still uses Saaras.
- **ENABLE_CACHE** controls the session's in-memory cache. The defaults allow
  16 MiB of serialized results for five minutes. Set it to `false` to disable reuse.
- Environment variables take precedence over the local file. Keep `.env` and
  `.streamlit/secrets.toml` private. For a hosted instance, configure credentials
  on the server and restrict access to billable features.

### Five Sarvam products

| Product | Used by | Responsibility | Credential |
| --- | --- | --- | --- |
| `sarvam-105b`[^1] | All three | Explain risks, play a practice caller, compose drafts and classify evidence | `SARVAM_API_KEY_LLM` |
| `sarvam-prism`[^2] | Shield, Drill | Estimate scam probability and category, assess learner actions | `SARVAM_API_KEY_LLM` |
| `saaras:v4`[^3] | Shield, Drill | Transcribe uploaded or recorded voice notes | `SARVAM_API_KEY_VOICE` |
| `bulbul:v4-flash`[^4] | Shield, Drill | Generate spoken warnings and practice replies | `SARVAM_API_KEY_VOICE` |
| Document AI Parse[^5] | Shield | Extract ordered text from screenshots and PDFs | `SARVAM_API_KEY_DOC` |

## 🏗️ How the three modes work

```mermaid
flowchart TB
    accTitle: Kavach AI request flow
    accDescr: The Streamlit session sends an input to one of three modes. Each mode uses the shared Sarvam client and returns a different result. The sidebar observes request telemetry.

    ui["Streamlit session"] --> shield["Shield<br/>Message, file or voice"]
    ui --> drill["Drill<br/>Practice response"]
    ui --> honeypot["Honeypot<br/>Incoming message"]

    shield --> warning["Risk and warning"]
    drill --> score["Score and family card"]
    honeypot --> report["Draft and 1930 report"]

    shield -.-> client["Async Sarvam client<br/>Cache and retries"]
    drill -.-> client
    honeypot -.-> client
    client --> products["Prism · 105B · Saaras<br/>Bulbul · Document AI"]
    client -.-> telemetry["Session telemetry"]

    classDef module fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef result fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    class shield,drill,honeypot module
    class warning,score,report result
```

### Shield

[Shield](app/modules/shield.py) routes text directly, submits images and PDFs to
Document AI, and transcribes short voice notes with Saaras. Keep recordings to
30 seconds or less.[^3] Blank transcripts and incomplete document jobs stop the
analysis. Prism and 105B then run concurrently. The app validates the explanation
before requesting audio. Hinglish uses Hindi in Devanagari mixed with English and
the Hindi voice.

### Drill

[Drill](app/modules/drill.py) supports [three scenarios](app/prompts/scenarios.py)
covering digital arrest, a UPI collect request and urgent KYC. Use invented details.
One learner reply and one practice response count as a turn. The session ends after
six turns or when the learner chooses to hang up, block or report the caller.

The local score starts at 100 and stops at zero. Each turn deducts 30 points for
agreeing to send money, 25 each for sharing an OTP or PIN, 15 for an Aadhaar number
and 5 for a UPI ID. The family card explains how to choose a word privately and
leaves the word off the card.

### Honeypot

[Honeypot](app/modules/honeypot.py) drafts a reply as a [confused uncle or tech
novice auntie](app/prompts/personas.py). The reply model combines reviewed phrases
from topic hints. A separate extraction pass replaces detected identifiers with
markers, checks claims against the incoming message, and deduplicates payment IDs,
phone numbers, accounts and links. The app never opens reported URLs or contacts
the sender.

The report distinguishes incoming messages from unsent drafts. Its timestamps use
India Standard Time and reflect capture time unless the caller supplies an original
`received_at` timestamp. The short description fits the 500-character field on the
[Report Suspect form](https://cybercrime.gov.in/Webform/cyber_suspect.aspx).[^6]
Use **New chat** after trying the fictional example.

## 📊 Telemetry and privacy

[Streamlit](app/ui.py) keeps each browser session's conversations, results and
cache separate. Switching language, scenario or persona preserves the corresponding
conversation. A background worker runs each asynchronous action in its own event loop.
The [client](app/services/sarvam_client.py) shares HTTP connections within that
action and closes them when it finishes. HTTP 429 and 5xx responses get up to
three attempts with exponential backoff and jitter.

- **API calls** shows the number of network attempts, including retries. Each of the latest 40
  operations shows its product, mode, outcome and elapsed milliseconds. A request's
  latency includes retries. Concurrent latencies can overlap.
- **Cache hit rate** divides successful lookups by all cache lookups. A complete
  Shield result can satisfy a request without invoking any model. An em dash
  means there have been no lookups yet. Mock audio and previews are labeled.
- Live requests can send text, audio or documents to Sarvam. Masking can miss
  private data. Remove personal details before submitting anything. Cached results,
  conversations and downloaded reports can contain sensitive information.
  **Clear session** clears the app's session data and local cache. Keep downloaded
  reports private.

Treat results as leads to review. A low risk score does not verify a sender.
If you have been defrauded, contact **1930** or the
[National Cyber Crime Reporting Portal](https://cybercrime.gov.in/) promptly.[^6]
The app does not file complaints.

## 🧪 Tests and development

Install `requirements-dev.txt` and run the following from the project root.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q tests/test_honeypot.py tests/test_ui.py
make check
make run
```

`make test` runs the full pytest suite. `make check` runs Ruff linting, formatting
checks and strict mypy. `make run` is the offline startup check. Use `make ui` for
the interactive app. Tests use mocked HTTP responses and Streamlit AppTest.[^7]

<details>
<summary>Call the modules from Python</summary>

This example uses live language-model credits. The shared client owns its cache
until it closes. Pass a client to each Honeypot turn so conversation state can
outlive a single event loop.

```python
import asyncio

from app.config import Settings
from app.models.schemas import ShieldRequest
from app.modules.drill import DrillSession, evaluate_session, process_turn
from app.modules.honeypot import Honeypot
from app.modules.shield import Shield
from app.services.sarvam_client import SarvamClient


async def example() -> None:
    async with SarvamClient(Settings(mock_tts=True)) as client:
        result = await Shield(client).analyze(
            ShieldRequest(source="A recruiter wants an interview fee.", language_code="kn-IN")
        )
        print(result.risk_score, result.explanation)

        drill = DrillSession(scenario="upi_collect", language="English")
        await process_turn(drill, "I refuse and will verify independently.", client)
        print(evaluate_session(drill).scam_survival_score)

        agent = Honeypot(persona="confused_uncle", language="Hindi")
        turn = await agent.process_turn("Example Bank here. Pay demo@sample.", client)
        print(turn.reply, agent.intel.upi_ids)
        print(agent.generate_1930_report(brief=True))


asyncio.run(example())
```

</details>

---

## 🔗 References

[^1]: Sarvam AI. [Chat completions](https://docs.sarvam.ai/api/token-factory/chat-completions).
[^2]: Sarvam AI. [Sarvam Prism](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism).
[^3]: Sarvam AI. [Speech-to-text REST API](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/rest-api).
[^4]: Sarvam AI. [Text-to-speech REST API](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/rest-api).
[^5]: Sarvam AI. [Parse a document](https://docs.sarvam.ai/api-reference/doc-ai/job/parse).
[^6]: Indian Cyber Crime Coordination Centre. [Report Suspect](https://cybercrime.gov.in/Webform/cyber_suspect.aspx).
[^7]: Streamlit. [AppTest API](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest).
