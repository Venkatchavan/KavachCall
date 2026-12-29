# Kavach AI

_Kavach uses Sarvam AI to help families recognise scams, practise a response and
organise evidence in one Streamlit app._

**[Open Kavach AI on Streamlit](https://kavachcall.streamlit.app/)** · [Source code](app/) · [MIT licence](LICENSE)

---

A parent receives a voice note claiming that their bank account will be frozen in
30 minutes. A buyer asks a seller to approve a UPI request to receive money.
Kavach helps people spot the pressure, practise a refusal and keep a record of
what happened. They can do all three without contacting the sender.

> **Lost money in India?** Call **1930** immediately, contact your bank through its
> official helpline and report the incident at [cybercrime.gov.in](https://cybercrime.gov.in/).
> [Government guidance on financial cyber fraud](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2301973&lang=2&reg=48).[^1]
>
> **Suspicious call, SMS or WhatsApp message without a loss?** You can report the
> communication on [Chakshu](https://sancharsaathi.gov.in/sfc/).
> [DoT explains when to use Chakshu](https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2319087&lang=2&reg=48).

The emergency panel stays above all three tools. The links work without sign-in,
a file, API credits or an AI verdict. You choose whether to call or file a report.
Kavach sends no case details through these links.

**Still on a suspicious call?** Open **I’m on a suspicious call** at the top
of any tab. The first instruction appears immediately. Choose a topic for a
safe way to end the call, or leave it on **I’m not sure**. You can listen to
the guidance using your device's speech feature. Kavach never listens to the
call or asks for access to phone records, messages or contacts. This panel
uses bundled text and needs no Sarvam request.

## 🎯 Try the three modes

Open the app and click **Try Sample** in Shield. Read the warning, then choose
**Practice this scam** to rehearse a reply to a fictional caller. Only the scam
category and your language carry over. Your message stays out of the drill.

Each tab has a fictional sample you can try without uploading a file or recording your voice.
In Shield, **Image or PDF → Try Sample** sends a built-in screenshot through
Document AI. **Voice note → Try Sample** uses a short, synthetic English recording
made with Bulbul and transcribed by Saaras. Both stay in the selected input mode
and show the example alongside the result. A file you selected stays separate.
For your own input, review the masked text or the file disclosure, then choose
**Allow once** or **Cancel**. Each new message or attachment needs a new decision.

| Tab | Sample | What to look for |
| --- | --- | --- |
| **Shield** | A bank KYC deadline | A risk estimate, warning signs and a two-sentence explanation |
| **Shield → UPI QR** | A fictional ₹1,250 request | Which way money would move and the unverified recipient, without an API call |
| **Drill** | Six scenarios, including a relative in trouble and an electricity cutoff | Practice at three levels, immediate coaching, a retry and a Family Safe-Word Card |
| **Honeypot** | A fake bank asking for a fee | An unsent draft, the extracted UPI ID and link, and a downloadable report |

### Family Protection

Open **Family Protection** at the top of any tab. Add up to five trusted
people by nickname and mobile number. Use ten digits for an Indian mobile
or include the country code with a leading + for an international number.
Choose a contact by name and the last four digits. **Call** opens your dialler.
**Ask for help** prepares a callback request. **Warn them** lets you choose
one of six scam types and review a warning in the selected language.

The contacts stay in this tab's memory. You can close and reopen the panel.
Remove an entry, reload the page or use **Clear session** to forget it.
Kavach never imports your address book. Only **Open WhatsApp** passes the
recipient and the reviewed draft to WhatsApp. You decide whether to send it
there. Drafts use fixed wording and exclude your input, links from the
suspect message, uploaded files and analysis history.

### Accuracy dashboard

Open **Shield → Accuracy dashboard** to explore [192 fictional text messages](app/assets/shield-cases.csv).
Each of eight languages has 16 scam examples and eight benign examples.
Filter by language and expected label, page through the examples or download
the selection as a CSV. The dashboard works offline and never runs a model.
The 128 scam labels and 64 benign labels describe the test set. No accuracy
score is shown without results from a separate evaluation.

### Choose a language or listen

The language menu at the top offers **15 choices** across all three modes. Pick English, Kannada,
Hindi, Telugu, Tamil, Malayalam, Gujarati or Bengali. Each of the seven Indian
languages also has an English mix, including Kanglish and Hinglish. Mixed replies
combine the local script with English words and use the corresponding Indian
language voice.

Try the Shield sample in **Hindi**, then switch to **Kannada** and run it again.
The English SMS stays the same. The [Kannada preview](app/locales/kannada.json) explains
the pressure tactic in two sentences.

> ಸಂದೇಶವು ತುರ್ತು ಒತ್ತಡ ಹೇರಿ ಬ್ಯಾಂಕ್ ವಿವರ ಕೇಳುತ್ತದೆ. ಲಿಂಕ್ ತೆರೆಯದೆ ನಿಮ್ಮ ಬ್ಯಾಂಕಿನಲ್ಲೇ ಪರಿಶೀಲಿಸಿ.

The live classification can vary. The risk score describes one message. It cannot verify
the sender or establish the model's overall accuracy.

**Senior mode** starts an empty Shield check with three large choices.
Pick **Check a message**, **Upload a screenshot** (also accepts PDFs) or
**Record a voice note**. Tap the microphone to start recording, or choose
**Upload** for an existing clip. **Choose another type** clears the current
input and any pending review. Switching on Senior mode preserves an existing
personal input. **Listen** reads the choices, next step or safety tip with an
available browser voice. Your submission stays out of these spoken instructions.

**Try a family translation.** Run the Shield sample in English, open **Family
warning card**, choose **Kannada** under **Family language** and press
**Translate warning**. Check the card before sharing. The app stays in English.
The [family card](#family-warning-cards) also supports Marathi, Punjabi and Odia.

### Live results and sample previews

Use the double arrow at the top left to open the sidebar. It holds **Mute voice replies**,
**Sarvam Telemetry** and **Clear session**.

- **Live** in the Sarvam Telemetry panel means the app called a service. Live
  samples can use API credits. **Cached** means the app reused a previous result.
- **Local preview · simulated responses** marks a [fixed example](app/samples.py).
  Samples can use this path when keys are missing, a service fails or a request
  exceeds seven seconds (15 seconds for media). Samples also work when a usage limit is reached.
  Custom messages never receive a sample verdict.
- **Mute voice replies** is on by default (`MOCK_TTS=true`) and skips Bulbul.
  Recording and transcription still work. Switch it off before the next check or
  drill turn to hear the reply. The hint uses the switch's name in the selected
  language. Senior mode requests playback once for a new reply on the active tab.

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

Kavach explicitly listens on port `8501` so a deployment cannot silently
switch ports when a previous process is still running. For a second local
instance, run `.venv/bin/python -m streamlit run app/ui.py --server.port 8502`.

## ⚙️ Configure Sarvam

### Seven Sarvam products

| Product | Used by | Role | Environment variable |
| --- | --- | --- | --- |
| `sarvam-105b`[^3] | All three modes | Explanations, role-play, drafts and evidence extraction | `SARVAM_API_KEY_LLM` |
| `sarvam-prism`[^4] | Shield, Drill | Scam classification and learner actions | `SARVAM_API_KEY_LLM` |
| `saaras:v4`[^5] | Shield, Drill | Voice transcription and language detection | `SARVAM_API_KEY_VOICE` |
| `bulbul:v4-flash`[^6] | Shield, Drill | Spoken warnings and practice replies | `SARVAM_API_KEY_VOICE` |
| Document AI Parse[^7] | Shield | Text extraction from screenshots and PDFs | `SARVAM_API_KEY_DOC` |
| `sarvam-translate:v1`[^14] | Shield family cards | Optional translation of the standard scam description | `SARVAM_API_KEY_LLM` |
| [Managed Agents](https://docs.sarvam.ai/managed-agents/quickstart) | Maintainer command only | Optional search for official advisories to review | `SARVAM_API_KEY_LLM` |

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
DOCUMENT_POLL_SECONDS=3
DOCUMENT_TIMEOUT_SECONDS=120
REQUESTS_PER_MINUTE=30
DAILY_CREDIT_LIMIT=500
USAGE_DB=data/kavach.sqlite3
```

### Streamlit Community Cloud

1. Deploy your GitHub copy of `Venkatchavan/KavachCall` from branch `main`. Set
   the main file to [`app/ui.py`](app/ui.py) and keep `requirements.txt` at the
   repository root.[^8]
2. Open **Advanced settings → Secrets** during deployment. For an existing app,
   use **Manage app → ⋮ → Settings → Secrets**. Keep the keys at the top level
   of the TOML file so the app can read them as environment variables.[^9]
3. Replace the empty strings in the Secrets editor. For a new public installation,
   generate a separate storage secret in your password manager and keep a recovery
   copy outside the app. Existing installations should follow the migration steps
   below before changing the database path. Public checks can consume API credits.

```toml
APP_ENV = "production"
SARVAM_API_KEY_LLM = ""
SARVAM_API_KEY_VOICE = ""
SARVAM_API_KEY_DOC = ""
USAGE_DB_KEY = ""
USAGE_DB = "data/kavach-protected.sqlite3"
MOCK_TTS = true
ENABLE_CACHE = true
REQUESTS_PER_MINUTE = 30
DAILY_CREDIT_LIMIT = 500
```

### Protect credentials and counters

- Keep separate credentials for each service group and environment. A deployment can
  supply the keys through Streamlit Secrets or a read-only secret manager mount.
  Set `KAVACH_SECRETS_DIR` to an absolute directory containing files named
  `SARVAM_API_KEY_LLM`, `SARVAM_API_KEY_VOICE`, `SARVAM_API_KEY_DOC` and `USAGE_DB_KEY`.
  If you enable password sign-in, add `ADMIN_PASSWORD_HASH` and `ADMIN_TOTP_SECRET`
  there too. When configured, this directory is the only source for all six
  credentials. Restart after changing deployment settings.
- For exposed API keys, provision replacements, update the secret store, verify the
  replacement, revoke the old keys and check provider usage.
  [OWASP secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)
- Set `USAGE_DB_KEY` to an independent, randomly generated value of at least 32
  characters. [SQLCipher](https://www.zetetic.net/sqlcipher/sqlcipher-api/) encrypts
  the counter database with this key. Keep it stable across restarts. A wrong key
  blocks storage access. In `staging` and `production`, a missing key also blocks
  live API calls and contributions. Emergency links and local samples remain available.
  Development and test environments allow plain SQLite with no key.

**Migrate an existing plaintext database** while the app is stopped. Back it up,
keep `USAGE_DB` pointing at the original, and supply the new `USAGE_DB_KEY` through
the environment or secret mount. Choose an unused file in a private directory.

```sh
.venv/bin/python -m app.encrypt_usage data/kavach-protected.sqlite3
```

The [migration](app/encrypt_usage.py) reads the source in read-only mode, refuses
to overwrite a destination and verifies the encrypted copy. Change `USAGE_DB` to
the new file and restart. Verify the counters before retiring the unencrypted
original and backups under your retention policy. On a temporary host without
filesystem access, plan a fresh encrypted store and a reset of the old counts.

### Optional operator access

Public checks need no account. The read-only operator panel is off by default.
It shows the host's daily budget and aggregate counts of access decisions, rejected
service keys, rate limits, storage errors and configuration errors. These events
use fixed log labels, without messages, evidence, IP addresses or identity claims.
Event counts reset when the process restarts. Choose **one** sign-in method.
The operator account is separate from your Streamlit Cloud account.

#### Dedicated password and authenticator app

1. Use a private terminal in the project root. For an existing encrypted store,
   **keep its current database key and path** and run the following command.

   ```sh
   .venv/bin/python -m app.setup_operator
   ```

   For a **fresh** database only, add `--new-store` to generate an independent
   `USAGE_DB_KEY`, a new database path and `APP_ENV="production"`. If you need
   to preserve existing plaintext counters, use the migration steps above first.
2. Choose a unique 15–128 character password. Scan the private QR code in an
   authenticator app, then enter the six-digit code in the terminal. The
   [offline setup tool](app/setup_operator.py) creates `data/operator.toml`
   with owner-only permissions after verification. It refuses to overwrite it.
3. Copy the generated entries into your deployment's top-level secrets. The
   password is stored as an [Argon2id hash](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
   Protect the QR code, `ADMIN_TOTP_SECRET` and the file like passwords. Remove
   the local file after transfer and clear terminal scrollback. Leave
   `ADMIN_SUBJECT` and `ADMIN_ISSUER` unset. Restart the app.
4. Open **Operator access** in the sidebar over HTTPS. Enter the password and a
   fresh code. Verify the daily credit count appears, then **Sign out**.
   Replacing both entries with a new enrolment resets a forgotten operator
   password or lost authenticator. This requires access to deployment secrets.

The app uses [PyOTP](https://pyauth.github.io/pyotp/) to accept only the current
30-second code. Access expires after 15 minutes and is checked on each render.
The encrypted database keeps one row with a window start, failure count and
last accepted time step. Five failed attempts within a five-minute window block
further attempts for the rest of that window. These protections apply to sessions
sharing the same database. A storage reset also resets this record.

#### Organisation sign-in with OpenID Connect

Leave `ADMIN_PASSWORD_HASH` and `ADMIN_TOTP_SECRET` unset.

1. Configure a single [Streamlit OpenID Connect provider](https://docs.streamlit.io/develop/concepts/connections/authentication)
   in the deployment's `[auth]` secrets. Register the HTTPS callback at
   `/oauth2callback`, require MFA at that provider and use a strong, separate
   cookie secret.
2. Before the `[auth]` section, set top-level `ADMIN_ISSUER` and `ADMIN_SUBJECT`
   to the exact trusted HTTPS issuer and the operator's stable subject ID.
3. Open **Operator access** in the sidebar. [The access check](app/core/security.py)
   reads only Streamlit's verified identity claims. It requires matching `iss`
   and `sub`, a future `exp`, `auth_time` within 15 minutes and an `amr` array
   containing [`mfa`](https://www.rfc-editor.org/rfc/rfc8176.html). Providers
   omitting those claims cannot unlock metrics. Sign out and reauthenticate for
   fresh proof. Operators cannot retrieve user submissions through the panel.

### Control public usage

The [request limits](app/core/usage.py) apply before each live HTTP attempt.
The public sidebar shows only the current session's requests and cache activity.

| Setting | Default | What it controls |
| --- | --- | --- |
| `REQUESTS_PER_MINUTE` | 30 | Attempts per Streamlit session in a rolling 60 seconds, including retries and document status checks |
| `DAILY_CREDIT_LIMIT` | 500 | POST attempts across sessions on one host, resetting at midnight IST. Set to `0` to pause live requests |
| `USAGE_DB` | `data/kavach.sqlite3` | SQLite file for daily totals, voluntary regional counts and optional MFA attempt tracking |

One app credit covers one POST attempt, including a retry or failure. For example,
an uncached text check normally uses two credits, plus one for live speech.
Translating a family warning is a separate action that normally costs one
additional app credit on a cache miss, including when started from a sample.
If a mixed-language warning or drill reply fails validation, Kavach can make
one additional generation request. Only validated text reaches the voice service.
Document status and result GETs use only the minute allowance. Cache hits, mock
speech and local previews cost no app credits. Sarvam bills by product and usage,
so the counter cannot cap the bill in rupees.[^11]

The app pauses live submissions if it cannot update the counter. The default
database is local to one host. Redeployments on temporary storage can reset the
counts, and separate replicas each have their own allowance.

### Verify live analysis

In a fresh session, paste this fictional message into Shield, click **Analyze**,
check the masked preview and select **Allow once**.

> Your bank KYC expires today. Your account will be frozen in 30 minutes.
> Verify your details at `https://kyc-check.example/update`

With **Mute voice replies** on, look for live entries for `sarvam-prism` and `sarvam-105b`.
Repeat **Analyze** and **Allow once** without changing the text, language or voice setting.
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
    accDescr: Shield analyses one item and can open a matching Drill without copying the message. Drill scores practice responses. Honeypot extracts evidence from a chat.

    session["Streamlit session<br/>Choose a language"] --> help["Immediate call guidance<br/>1930, NCRP, Chakshu"]
    search["Manual Managed Agents search"] --> drafts["Private drafts"]
    drafts -->|Human review and Git publication| notices["Official notices in Shield"]
    notices -->|Practice topic only| drill
    session --> media["File checks in a separate process"]
    media --> qr["UPI QR on Kavach<br/>No payment or Sarvam call"]
    qr -->|Practice scenario only| drill
    session --> review["Review masked text or media notice<br/>Allow once or cancel"]
    media -->|Rebuilt image, PDF or audio| review
    review --> shield["Shield<br/>Text, file or voice"]
    review --> drill["Drill<br/>Text or voice reply"]
    review --> honeypot["Honeypot<br/>Incoming chat message"]

    shield --> analyse["Prism and 105B<br/>Assess and explain"]
    drill --> practise["Prism then 105B<br/>Assess and reply"]
    honeypot --> extract["Patterns and 105B<br/>Extract and draft"]

    analyse -->|Consistent result| warning(["Risk and family warning"])
    analyse -->|Unclear or conflicting| verify(["Verify independently"])
    warning -->|Category and language| drill
    warning -->|Optional, standard description only| translation["Sarvam Translate"]
    translation --> card(["Review family card and choose whether to share"])
    practise --> score(["Coaching, score and safe-word card"])
    score -->|Retry with fresh consent| review
    extract --> report(["Draft and incident report"])

    classDef module fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef result fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    class shield,drill,honeypot module
    class warning,card,score,report result
```

### Shield

[Shield](app/modules/shield.py) accepts pasted text, screenshots, PDFs and voice
notes. Document AI reads pages in order. Saaras detects the speaker's language
independently of the selected output language. An empty transcript or incomplete
document stops the check. Prism estimates risk while 105B identifies warning
signs in parallel. For high-risk results, Kavach displays only translated signs
from a fixed list and selects a two-sentence warning based on the category and
observed clues. The screen, Bulbul and Senior mode use the same warning. For
example, a high-risk KYC message with a deadline and link gets advice to avoid
the link and contact the bank directly, consistent with the
[RBI's KYC fraud guidance](https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=57244).

**How to read this result** shows the difference between a clue in the input
and an interpretation. [Local checks](app/modules/assessment.py) look for links,
references to OTPs or PINs, payment terms and time pressure in the masked text.
A legitimate safety reminder can also contain these words. These checks do not
establish the identity of a sender.

**Check before acting** replaces the category and percentage when the estimate
is at least 35% but below 70%, category confidence is below 55%, or the score,
category and warning signs conflict. The same fallback applies to generated
replies containing apparent contact details or unsafe formatting. The interface
uses fixed advice for both text and speech and withholds sharing and regional
contributions. These thresholds are design choices. Python callers should check
`review_reason` before interpreting the raw `category` and `risk_score`.

### Read a UPI QR code

Choose **Shield → UPI QR → Try Sample** for a fictional payment. To inspect
your own code, choose an image or PDF containing a single QR and press
**Read UPI QR**. In Senior mode, choose **Upload a screenshot** first.
Kavach displays the claimed UPI ID, name and amount when present. Anyone can
write those details into a code. Check the recipient independently.[^15]

The [reader](app/modules/upi.py) uses ZXing on the Kavach host. The upload reaches
that host. This path makes no Sarvam request, opens no link, looks up no bank
account and initiates no payment. It handles standard `upi://pay` codes, rejects
duplicate fields and prompts you to crop multiple codes. If a code has no fixed
amount, the display says so. The example uses fixed display data. Practising the
UPI scenario passes only the scenario and current language to Drill.

### Upload checks

The Streamlit [upload handler](app/uploads.py) starts a short-lived
[decoder](app/_media_worker.py) with an empty working directory, no inherited
API keys, a 12-second timeout and at most two concurrent jobs per app process.
It enforces CPU limits on macOS and Linux and an address-space limit on Linux.
The worker runs as the same operating-system user. Use a dedicated sandbox for
hostile uploads in production.[^16]

- **Screenshots and documents** accept JPEG, PNG, TIFF, PDF or static WebP up to
  24 MiB in the UI.[^12] Limits are 12 pages, 16 million pixels per page, 24 million
  pixels in total and 12,000 pixels on either side. Kavach rebuilds images from
  pixels, converts WebP to PNG and renders unlocked PDFs to new image-only pages
  at 144 dpi. Interactive form content or fine print may be lost.
- **Voice notes** accept WAV, MP3, OGG, Opus, M4A, WebM and FLAC. The maximum
  is 15 MiB and 30 seconds of decoded audio.[^5] Kavach converts a single audio
  stream to 16 kHz mono WAV before approval. Video and overlong clips are rejected.

The original content may still be visible or audible in rebuilt files. Check for
personal details before uploading. Direct Python integrations must call
`prepare_upload` on untrusted files before creating requests.

### Family warning cards

After a warning, open **Family warning card**. The original card works offline.
The family language menu offers English, Kannada, Hindi, Telugu, Tamil, Malayalam,
Gujarati, Bengali, Marathi, Punjabi and Odia. The last three apply only to cards.
Selecting a different language reveals **Translate warning**. Only pressing it
requests a translation. The sidebar records the call as `sarvam-translate:v1`.

Kavach sends a [prepared description](app/family.py) for the scam category, using
the native language for mixed-language inputs. The message, files, transcript,
model explanation and contact details stay out of this request. Kavach checks
the returned text and script, then adds local safety guidance and the fixed
reporting contacts. If translation fails, the original card remains available.
Check the wording and language before sharing. Translation can make mistakes.

**Share on WhatsApp** opens a text draft. You choose the recipient and send
it yourself.[^13] **Save image** creates a 1080 × 1080 PNG in your browser.
Both use the same warning shown in the preview.

### Official scam advisories

Open **Official scam advisories** in Shield for dated notices and links to the
original publication. Kavach supplies a safety tip in the selected language and a
button to practise the situation. The three built-in references cover
[digital arrest](https://www.pib.gov.in/PressReleseDetailm.aspx?PRID=2355644&lang=1&reg=3),
[electricity scams](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2025970&lang=2&reg=48)
and [fake KYC updates](https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=57244).
Dates refer to the original publications. These references stay available
independently of the search service. Visitors never trigger a search.

#### Refresh the notices as a maintainer

Run these commands from the repository root. Discovery is optional, uses Sarvam
credits and requires Managed Agents access. The public app has no search or
approval controls.

```sh
python -m app.alerts discover --live --topic digital_arrest
python -m app.alerts review
```

1. Pick one of `digital_arrest`, `upi_collect`, `kyc_urgent`, `job_scam`,
   `family_emergency` or `electricity`. The [search client](app/services/advisory_search.py)
   sends a fixed query about that topic and a date range. No user data enters the
   search. The command reserves one local budget unit, creates a temporary private
   agent and removes it after the run. Actual provider charges depend on tool and
   model usage. There is no schedule or automatic retry.
2. [Domain restrictions](https://docs.sarvam.ai/managed-agents/features/built-in-tools)
   limit search to PIB, RBI and CERT-In. Kavach accepts at most five
   [structured results](https://docs.sarvam.ai/managed-agents/features/structured-outputs)
   with a supported topic, a direct publication URL and a date in the last 90
   days. The private queue in `data/pending-advisories.json` stays out of Git.
3. Open each original source and verify its publisher, date, topic and relevance.
   Type `APPROVE` for that item, `REJECT` to discard it, or press Enter to defer.
   Review the diff of [approved notices](app/assets/reviewed-advisories.json),
   then commit and push that file to publish. Search results expire 90 days after
   publication. Remove an incorrect record from that file and redeploy to retract it.

### Scam trends across India

Open **Scam trends across India** under Shield. Filter by one of six broad regions or
turn on **Show fictional data** to explore a separate demo. Live charts count
voluntary checks over the last 30 days. A region and scam type need at least
three contributions together to appear in any chart or total. The figures cannot
establish how common a crime is.

Only a fresh live classification of a custom message or file flagged for a scam
offers **Add to regional counts**. Select a region and click the button to add
one count. Kavach stores the day, region, scam type and total. It never infers
your location. Samples and cached classifications are excluded.

### Drill

[Drill](app/modules/drill.py) offers [six scenarios](app/prompts/scenarios.py)
covering digital arrest, a UPI collect request, urgent KYC, recruitment fees,
a family emergency and a threatened electricity cutoff. Use invented details.

| Difficulty | Maximum replies | What changes |
| --- | --- | --- |
| Guided | 6 | Start with a safe example and practise with shorter, simpler cues. |
| Standard | 6 | Respond independently and see feedback after each mistake. |
| Challenge | 3 | Identify the pressure and decide how to respond in fewer turns. |

**Try Sample** uses the current scenario and language for both the example
refusal and the practice caller. The example score belongs to that scripted
reply. Choose **New drill** to try your own. An active conversation disables
its own sample button. Each language, scenario and difficulty keeps separate
progress. A drill ends when the learner ends the call or reaches the turn limit.

After a mistake, Kavach explains the risk and shows a safer reply.
**Retry last reply** reopens even the final turn, removing that exchange and
its score change. Earlier turns stay intact. Enter and approve a new answer to
replace it. A retry cannot recall data already sent or refund a provider charge.

The score starts at 100 and stops at zero. Each turn deducts 30 points for agreeing
to send money, 25 each for sharing an OTP or PIN, 15 for an Aadhaar number and 5
for a UPI ID. A local check supplements Prism for direct OTP disclosures.
For example, “My made-up OTP is 000000” becomes “My made-up OTP is [SIX_DIGITS]”
and costs 25 points even if both checks detect it. A six-digit value on its
own doesn't trigger this rule. Other phrasings still depend on Prism.
The Family Safe-Word Card explains how to choose a word privately.
The word itself stays off the card.

### Honeypot

[Honeypot](app/modules/honeypot.py) drafts an unsent reply using the
[confused uncle or tech novice auntie](app/prompts/personas.py) persona. Sarvam
selects two approved phrases by index and Kavach joins them locally. A second
pass checks claims against the message and deduplicates UPI IDs, phone numbers,
bank accounts and links. The app never opens reported links or contacts the sender.
If a model call fails, local patterns can still extract some evidence.

Use **New chat** after a sample. Review the extracted details against the original
messages before copying the short description or downloading a report. The short
description is limited to 500 characters. The full report separates incoming
messages from drafts and records capture times in India Standard Time. The Python
API also accepts an original `received_at` timestamp.

## 🔒 Privacy and telemetry

Remove personal details before typing or selecting a file. Streamlit runs on the
Kavach host. Masking happens there, after the browser sends the input to Kavach.
The review step controls onward transfer to Sarvam. Cancelling makes no service
request. Changing the input, tool, language, scenario, difficulty or persona cancels the review.
**Allow once** covers one analysis, including any retries and enabled voice output.

| Input | What happens after approval |
| --- | --- |
| Shield or Drill text | The [masker](app/core/privacy.py) replaces likely digit groups, spoken codes, payment handles, links, and common PAN and IFSC patterns before model analysis. The preview shows the text. |
| Image or PDF analysis | Document AI receives the rebuilt file without content masking. Sarvam's [default retention](https://docs.sarvam.ai/doc-ai/resources/data-retention) is 45 days for uploads and results. Verify the actual contract before handling sensitive files. |
| UPI QR | The separate QR reader runs on the Kavach host without an onward transfer. |
| Recording or voice note | Saaras receives rebuilt, unmasked audio for transcription. The app masks extracted speech and document text before language-model analysis and skips the raw extraction cache. |
| Honeypot message | The extractor receives masked text with numbered references. Original sender indicators can appear in your session and report. The draft selector receives approved phrase choices and context about the conversation. |
| Family Protection | Contact details stay in the browser until you choose a dialler or WhatsApp handoff. Kavach and Sarvam receive no contact list. |

Masking can miss details such as names and addresses, or remove information useful
for detection. For sensitive media, type an anonymised summary instead. Keep any
downloaded reports private. **Clear session** discards pending submissions, uploads,
histories, results, cache and metrics from this app session. It cannot remove provider
copies, downloads or voluntary counts. It preserves usage limits.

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
node --test tests/trusted.test.mjs  # Contact and draft validation with Node.js 22.16+
```

Run pytest directly with `.venv/bin/python -m pytest -q`. To check just the
Streamlit interface, use `.venv/bin/python -m pytest -q tests/test_ui.py`.
The suite checks Cloud startup in an isolated interpreter, all 90 combinations
of language and drill scenario, Senior mode choices, [family translation](tests/test_family.py),
file conversion, voice routing, call guidance, [advisory review](tests/test_advisories.py),
retry scoring, card contents, regional privacy and
concurrent requests against the same daily limit. Security tests cover encrypted
database migration, missing secrets, denied operator access, code reuse,
concurrent sign-ins, expiry and sign-out. Privacy
tests inspect mocked outgoing requests and verify cancellation in the UI.

### Reproduce the dashboard

Run `python -m app.evaluate` to list the 192 cases locally without credentials
or API calls. The [evaluator](app/evaluate.py) uses the same labels as the
dashboard. The four scam categories cover police impersonation, UPI collect
requests, fake KYC and job offers. Benign cases include legitimate reminders
and safety advice that mention similar topics.

**Optional paid evaluation for maintainers.** Only
`python -m app.evaluate --live --output shield-results.json` submits the
messages to Sarvam. Budget for 384 model requests plus any retries. The
command respects the configured local request limits and disables voice
synthesis and caching. Review the report before deliberately including it
as `app/assets/shield-results.json` in a build.

The dashboard rejects an incomplete report or one for a different set of
messages or labels. It divides exact category matches by the number of
decisions, shows decision coverage and counts missed scams, false alarms,
wrong scam categories, withheld verdicts and errors separately. A withheld
verdict or error does not count toward the denominator. The same calculation
applies to a filtered subset.

<details>
<summary>Call the modules from Python</summary>

This example uses live language-model credits. Direct Python callers must obtain
their own consent before running a check. Pass a `SessionBudget` to the
Python client to apply the app's limits. Keep the same budget across clients
for one session. Pass a client to each Honeypot turn so conversation state can
outlive a single event loop.

```python
import asyncio

from app.config import Settings
from app.core.usage import SessionBudget
from app.models.schemas import ShieldRequest
from app.modules.drill import DrillSession, evaluate_session, process_turn
from app.modules.honeypot import Honeypot
from app.modules.shield import Shield
from app.services.sarvam_client import SarvamClient


async def example() -> None:
    settings = Settings(mock_tts=True)
    async with SarvamClient(settings, budget=SessionBudget(settings)) as client:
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

### Interface assets

Kavach serves its own illustrations, fonts and icons. The headings use
[Newsreader](app/assets/newsreader-LICENSE.txt) and the interface uses
[DM Sans](app/assets/dm-sans-LICENSE.txt), both under the SIL Open Font
License. The navigation and input icons are from
[Lucide](app/assets/lucide-LICENSE.txt). Other scripts use device fonts.

## 🛠️ Evaluation still needed

The automated tests use controlled responses. The fictional examples include
parallel scenarios across languages and cover text only. Estimating real-world
performance requires an independent, representative evaluation for each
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
[^11]: Sarvam AI. [API pricing](https://www.sarvam.ai/api-pricing).
[^12]: Sarvam AI. [Document AI languages, formats and limits](https://docs.sarvam.ai/doc-ai/api/document-intelligence/languages-formats-limits).
[^13]: WhatsApp. [How to use click to chat](https://faq.whatsapp.com/5913398998672934).
[^14]: Sarvam AI. [Translate text](https://docs.sarvam.ai/api-reference/text/translate-text) and [supported language codes](https://docs.sarvam.ai/api/getting-started/supported-languages).
[^15]: NPCI. [UPI fraud awareness](https://www.npci.org.in/fraud-awareness). Google Pay India. [UPI payment URI fields](https://developers.google.com/pay/india/api/android/in-app-payments).
[^16]: OWASP. [File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html).
