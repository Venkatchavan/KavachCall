# Kavach AI

_Kavach uses Sarvam AI to help families recognise scams, practise a response and
organise evidence in one Streamlit app._

**[Open Kavach AI on Streamlit](https://kavachcall.streamlit.app/)** · [Source code](app/) · [MIT licence](LICENSE)

---

A parent receives a voice note claiming that their bank account will be frozen in
30 minutes. A buyer asks a seller to approve a UPI request to receive money.
Kavach helps people spot the pressure, practise a refusal and keep a record of
what happened. They can do all three without contacting the sender.

> If you have lost money to cyber fraud in India, call **1930** or report it
> immediately through the [National Cyber Crime Reporting Portal](https://cybercrime.gov.in/).[^1]
> Kavach does not file complaints.

## 🎯 Try the three modes

Open the app, choose **English, Hindi, Kannada, Tamil or Hinglish** in the sidebar
and click **Try Sample** on any tab. Each example uses fictional details.
You can try all three without uploading a file or recording your voice.

| Tab | Sample | What to look for |
| --- | --- | --- |
| **Shield (Detect)** | A bank KYC deadline | A risk estimate, warning signs and a two-sentence explanation |
| **Drill (Train)** | An OLX buyer's UPI collect request | A practice refusal, the caller's tactics and a Family Safe-Word Card |
| **Honeypot (Counter)** | A fake bank asking for a fee | An unsent draft, the extracted UPI ID and link, and a downloadable report |

Try the Shield sample in **Hindi**, then switch to **Kannada** and run it again.
The English SMS stays the same. The [Kannada preview](app/samples.py) explains
the pressure tactic in two sentences.

> ಸಂದೇಶವು ತುರ್ತು ಒತ್ತಡ ಹೇರಿ ಬ್ಯಾಂಕ್ ವಿವರ ಕೇಳುತ್ತದೆ. ಲಿಂಕ್ ತೆರೆಯದೆ ನಿಮ್ಮ ಬ್ಯಾಂಕಿನಲ್ಲೇ ಪರಿಶೀಲಿಸಿ.

The live wording can vary. The risk score describes one message. It cannot verify
the sender or establish the model's overall accuracy.

### Live results and sample previews

- **Live** in the Sarvam Telemetry panel means the app called a service. Live
  samples can use API credits. **Cached** means the app reused a previous result.
- **Local preview · simulated responses** marks a [fixed example](app/samples.py).
  Samples can use this path when keys are missing, a service fails or a request
  takes longer than seven seconds. Custom messages never receive a sample verdict.
- **Mock TTS** is on by default. It silences spoken output while text analysis and voice
  transcription can still be live. Turn it off and run Shield or Drill again to
  hear a spoken response.

## 🚀 Run locally

Use Python 3.11 or later. The following macOS and Linux commands use
[uv](https://docs.astral.sh/uv/) to set up Python and the development dependencies.[^2]
You can try all three samples without API keys.

```sh
git clone https://github.com/Venkatchavan/KavachCall.git kavach-ai
cd kavach-ai
uv venv --python 3.11
uv pip install -r requirements-dev.txt
make ui
```

Open [localhost:8501](http://localhost:8501). If you already have a compatible
Python installation, you can use the standard library and pip from the project
root instead. The final command also works without Make.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m streamlit run app/ui.py
```

Use [requirements.txt](requirements.txt) for a runtime-only installation.
[requirements-dev.txt](requirements-dev.txt) adds the test and code quality tools.

## ⚙️ Configure Sarvam

### Five Sarvam products

| Product | Used by | Role | Environment variable |
| --- | --- | --- | --- |
| `sarvam-105b`[^3] | All three modes | Explanations, role-play, drafts and evidence extraction | `SARVAM_API_KEY_LLM` |
| `sarvam-prism`[^4] | Shield, Drill | Scam classification and learner actions | `SARVAM_API_KEY_LLM` |
| `saaras:v4`[^5] | Shield, Drill | Voice transcription and language detection | `SARVAM_API_KEY_VOICE` |
| `bulbul:v4-flash`[^6] | Shield, Drill | Spoken warnings and practice replies | `SARVAM_API_KEY_VOICE` |
| Document AI Parse[^7] | Shield | Text extraction from screenshots and PDFs | `SARVAM_API_KEY_DOC` |

### Local settings

Copy [`.env.example`](.env.example) once with `cp -n .env.example .env`.
Fill in the keys for the features you need and restart Streamlit. Environment
variables take precedence over the file. Keep both `.env` and
`.streamlit/secrets.toml` out of Git.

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

### Streamlit Community Cloud

1. Deploy your GitHub copy of `Venkatchavan/KavachCall` from branch `main`. Set
   the main file to [`app/ui.py`](app/ui.py) and keep `requirements.txt` at the
   repository root.[^8]
2. Open **Advanced settings → Secrets** during deployment. For an existing app,
   use **Manage app → ⋮ → Settings → Secrets**. Keep the keys at the top level
   of the TOML file so the app can read them as environment variables.[^9]
3. Replace the empty strings below in the Secrets editor and save the changes.
   Anyone who can use a public deployment can consume its API credits.

```toml
SARVAM_API_KEY_LLM = ""
SARVAM_API_KEY_VOICE = ""
SARVAM_API_KEY_DOC = ""
MOCK_TTS = true
ENABLE_CACHE = true
```

### Verify live analysis

In a fresh session, paste this fictional message into Shield and click **Analyze**.

> Your bank KYC expires today. Your account will be frozen in 30 minutes.
> Verify your details at `https://kyc-check.example/update`

With **Mock TTS** on, look for live entries for `sarvam-prism` and `sarvam-105b`.
Click **Analyze** again without changing the text, language or voice setting.
With caching enabled, look for **Cached** under **Shield result**. The API call
count should stay the same.

## 🏗️ How Kavach works

Each Streamlit session keeps its own [workspace](app/ui_session.py). A worker
runs the selected mode using a shared [async client](app/services/sarvam_client.py)
for that action. The client pools HTTP connections and closes them when the action
finishes.

```mermaid
flowchart TB
    accTitle: Kavach AI request flow
    accDescr: Shield analyses one item, Drill scores a practice response, and Honeypot extracts evidence from a chat. Each mode returns results to the same Streamlit session.

    session["Streamlit session<br/>Choose a language"] --> shield["Shield<br/>Text, file or voice"]
    session --> drill["Drill<br/>Text or voice reply"]
    session --> honeypot["Honeypot<br/>Incoming chat message"]

    shield --> analyse["Prism and 105B<br/>Assess and explain"]
    drill --> practise["Prism then 105B<br/>Assess and reply"]
    honeypot --> extract["Patterns and 105B<br/>Extract and draft"]

    analyse --> warning(["Risk and warning"])
    practise --> score(["Score and family card"])
    extract --> report(["Draft and incident report"])

    classDef module fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef result fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    class shield,drill,honeypot module
    class warning,score,report result
```

### Shield

[Shield](app/modules/shield.py) accepts pasted text, screenshots, PDFs and voice
notes. Document AI reads pages in order. Saaras detects the speaker's language
independently of the selected output language. An empty transcript or incomplete
document stops the check. Prism estimates risk while 105B explains the warning
signs in parallel. Bulbul can read the validated explanation aloud.

- **Screenshots and PDFs** work with JPEG, PNG or PDF files up to 100 MiB. The
  file picker also lists WebP, which [validation](app/models/schemas.py) rejects.
  Export WebP as PNG first.
- **Voice notes** can be recorded or uploaded. Keep clips to 30 seconds or
  less.[^5] The upload limit is 15 MB. Supported extensions include WAV, MP3,
  OGG, Opus, M4A, WebM and FLAC.
- **Hinglish** mixes Hindi in Devanagari with English and uses the Hindi voice.

### Drill

[Drill](app/modules/drill.py) offers [three scenarios](app/prompts/scenarios.py)
covering digital arrest, a UPI collect request and urgent KYC. Use invented details.
One learner reply and one practice response count as a turn. The drill ends after
six turns or when the learner says they will hang up, block or report the caller.

The score starts at 100 and stops at zero. Each turn deducts 30 points for agreeing
to send money, 25 each for sharing an OTP or PIN, 15 for an Aadhaar number and 5
for a UPI ID. The Family Safe-Word Card explains how to choose a word privately.
The word itself stays off the card.

### Honeypot

[Honeypot](app/modules/honeypot.py) drafts an unsent reply using the
[confused uncle or tech novice auntie](app/prompts/personas.py) persona. A second
pass checks claims against the message and deduplicates UPI IDs, phone numbers,
bank accounts and links. The app never opens reported links or contacts the sender.
If a model call fails, local patterns can still extract some evidence.

Use **New chat** after a sample. Review the extracted details against the original
messages before copying the short description or downloading a report. The short
description is limited to 500 characters. The full report separates incoming
messages from drafts and records capture times in India Standard Time. The Python
API also accepts an original `received_at` timestamp.

## 🔒 Privacy and telemetry

Remove personal details before submitting anything. Live requests can send text,
recordings and documents to Sarvam. Automatic masking can miss sensitive details.
**Clear session** removes the app's conversations, uploads, results, cache and
metrics for that session. Keep any reports you have downloaded private.

- **API calls** counts network attempts, including retries. The client retries
  HTTP 429 and 5xx responses up to three attempts in total. The sidebar lists the
  latest 40 operations with their mode, outcome and elapsed milliseconds.
  Parallel calls can overlap.
- **Cache hit rate** measures hits divided by lookups. The [in-memory cache](app/core/cache.py)
  holds up to 16 MiB per session for five minutes by default. Set
  `ENABLE_CACHE=false` to disable it. Simulated samples bypass the live cache.

## 🧪 Tests and development

Run these commands from the project root after installing the development dependencies.
The tests use mocked HTTP responses and Streamlit AppTest.[^10]

```sh
make run     # Offline startup check
make test    # Full pytest suite
make check   # Ruff lint and formatting checks, then strict mypy
```

Run pytest directly with `.venv/bin/python -m pytest -q`. To check just the
Streamlit interface, use `.venv/bin/python -m pytest -q tests/test_ui.py`.
This checks that the Cloud entry point starts in an isolated Python interpreter.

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

## 🛠️ Proposed improvements

These are candidates for future releases, in priority order.

1. **Limit public API spending.** Add per-session request limits and a shared daily
   budget. When the budget runs out, keep the labelled samples available and tell
   people when live checks will resume.
2. **Make uploads predictable.** Use a single list of file formats for the picker
   and validator, and test every advertised format end to end.
3. **Connect Shield to Drill.** Offer a matching practice scenario after a KYC,
   UPI or digital arrest warning. Carry over only the category and language so
   the original message stays out of the practice chat.
4. **Measure missed scams and false alarms.** Test fictional scams alongside
   legitimate messages in each supported language. Publish both error rates by
   language and input type.

## 🔗 References

[^1]: Ministry of Home Affairs. [How to report cyber fraud in India](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2347847).
[^2]: Astral. [Python environments](https://docs.astral.sh/uv/pip/environments/) and [package installation](https://docs.astral.sh/uv/pip/packages/).
[^3]: Sarvam AI. [Chat completions](https://docs.sarvam.ai/api/token-factory/chat-completions).
[^4]: Sarvam AI. [Sarvam Prism](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism).
[^5]: Sarvam AI. [Speech-to-text REST API](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/rest-api).
[^6]: Sarvam AI. [Text-to-speech REST API](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/rest-api).
[^7]: Sarvam AI. [Parse a document](https://docs.sarvam.ai/api-reference/doc-ai/job/parse).
[^8]: Streamlit. [Deploy an app](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy).
[^9]: Streamlit. [Community Cloud secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management) and [root-level environment variables](https://docs.streamlit.io/develop/concepts/connections/secrets-management).
[^10]: Streamlit. [AppTest API](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest).
