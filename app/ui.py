"""Kavach AI Streamlit entry point. Run with python -m streamlit run app/ui.py."""

import asyncio
import sys
from concurrent.futures import Future, ThreadPoolExecutor, wait
from html import escape
from pathlib import Path
from typing import get_args

import streamlit as st
from pydantic import ValidationError
from streamlit.runtime.uploaded_file_manager import UploadedFile

# Streamlit Cloud puts app/ on the import path when it runs this file directly.
if __name__ == "__main__":
    project_root = str(Path(__file__).resolve().parents[1])
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

from app.config import Settings
from app.models.schemas import DocumentRequest, TranscriptionRequest
from app.modules.drill import MAX_TURNS, evaluate_session
from app.modules.shield import ShieldInputError
from app.prompts.personas import PersonaId
from app.prompts.scenarios import ScenarioId
from app.samples import SMS, Language, Mode
from app.services.sarvam_client import SarvamError
from app.ui_session import Input, View, Workspace

S = st.session_state
SCENARIOS: dict[ScenarioId, str] = {
    "upi_collect": "UPI collect request",
    "digital_arrest": "Digital arrest",
    "kyc_urgent": "Urgent bank KYC",
}
PERSONAS: dict[PersonaId, str] = {
    "confused_uncle": "Confused uncle",
    "tech_novice_auntie": "Tech novice auntie",
}
PROGRESS: dict[Mode, str] = {
    "shield": "Checking the message for scam signals…",
    "drill": "Reviewing your choice and preparing the next turn…",
    "honeypot": "Extracting indicators and drafting a reply…",
}
AUDIO = ["wav", "mp3", "ogg", "opus", "m4a", "webm", "flac"]
TABS = ["🛡️ Shield (Detect)", "🎯 Drill (Train)", "🍯 Honeypot (Counter)"]


@st.cache_resource
def _workers() -> ThreadPoolExecutor:
    """Share only the bounded worker pool. Each user owns their state and HTTP clients."""
    return ThreadPoolExecutor(max_workers=8, thread_name_prefix="kavach")


def _worker(work: Workspace, mode: Mode, view: View, config: Settings, value: Input | None) -> None:
    """Run the callback in its own event loop without blocking the Streamlit script."""
    try:
        asyncio.run(work.run(mode, view, config, value))
    except (SarvamError, ShieldInputError) as error:
        view.error = str(error)
    except (ValueError, TimeoutError):
        view.error = "Could not read this input. Check the message or recording and try again."


def _upload(file: UploadedFile | None, *, audio: bool) -> DocumentRequest | TranscriptionRequest:
    if file is None or not file.size:
        raise ValueError("Please choose a file or record a voice note first.")
    extension = Path(file.name).suffix.lower().lstrip(".")
    if audio:
        return TranscriptionRequest.model_validate(
            {"audio": file.getvalue(), "audio_format": extension, "mode": "transcribe"}
        )
    return DocumentRequest.model_validate(
        {"document": file.getvalue(), "file_format": "jpeg" if extension == "jpg" else extension}
    )


def _read_input(mode: Mode) -> Input:
    if mode == "shield":
        if S.source == "Image or PDF":
            return _upload(S.document, audio=False)
        if S.source == "Voice note":
            return _upload(S.recording if S.audio_source == "Record" else S.voice, audio=True)
        text = S.sms
    elif mode == "drill":
        entry = S.learner
        if isinstance(entry, str):
            text = entry
        else:
            text = entry.text
            if entry.files or entry.audio:
                if text.strip() or (entry.files and entry.audio):
                    raise ValueError("Send either text or a single voice note.")
                return _upload(entry.audio or entry.files[0], audio=True)
    else:
        text = S.sender
    if not text or not text.strip():
        raise ValueError("Enter a message or choose Try Sample.")
    return str(text).strip()


def _finish() -> None:
    """Collect a completed job without printing an exception containing private data."""
    job: Future[None] = S.pop("job")
    view: View = S.pop("working_view")
    S.pop("working_mode")
    if job.exception():
        view.error = "The request could not finish. Please try again."


def _submit(mode: Mode, sample: bool = False) -> None:
    """Handle a single button or chat submission and hand slow work to a worker."""
    if "job" in S:
        return
    work: Workspace = S.work
    if mode == "shield":
        view = work.shield(S.language)
        if sample:
            S.source, S.sms = "Message", SMS
    elif mode == "drill":
        if sample:
            S.scenario = "upi_collect"
        view = work.training(S.language, S.scenario)
    else:
        view = work.counter(S.language, S.persona)
    try:
        value = None if sample else _read_input(mode)
    except ValidationError:
        view.error = "Please check the file type and size."
        return
    except ValueError as error:
        view.error = str(error)
        return
    config = Settings().model_copy(update={"mock_tts": S.mock})
    S.working_mode, S.working_view = mode, view
    with st.spinner(PROGRESS[mode], show_time=True):
        S.job = _workers().submit(_worker, work, mode, view, config, value)
        # Fast previews finish on this rerun. Slower jobs continue while widgets render.
        if wait([S.job], timeout=0.65).done:
            _finish()


def _reset(mode: Mode) -> None:
    if mode == "drill":
        S.work.views.pop((mode, S.language, S.scenario), None)
    elif mode == "honeypot":
        S.work.views.pop((mode, S.language, S.persona), None)
    else:
        for key in list(S.work.views):
            if key[0] == "shield":
                del S.work.views[key]


def _clear() -> None:
    """Forget even inactive languages, uploads and cached model responses."""
    for key in list(S):
        if key not in ("language", "mock"):
            del S[key]


def _telemetry(work: Workspace) -> None:
    work.activity.drain()
    cache = work.cache
    rate = "Off" if cache is None else "—"
    if cache is not None and cache.lookups:
        rate = f"{cache.hits / cache.lookups:.0%}"
    records = work.activity.recent
    labels = {
        "success": "Live",
        "mock": "Mock",
        "cache_hit": "Cached",
        "error": "Error",
        "preview": "Preview",
    }
    rows = "".join(
        f'<div class="request"><div><b>{escape(row.name)}</b>'
        f"<small>{row.mode.title()} · {labels[row.status]}</small></div>"
        f"<span>{row.ms:.1f} ms</span></div>"
        for row in records
    )
    if not rows:
        rows = '<p class="quiet">Run a check or try a sample to see request times here.</p>'
    st.html(f"""
        <div class="telemetry">
          <h3><span class="signal"></span>Sarvam Telemetry</h3>
          <div class="counters">
           <div><small>API calls</small><strong>{work.activity.calls}</strong></div>
           <div><small>Cache hit rate</small><strong>{rate}</strong></div>
          </div>
          <div class="requests">{rows}</div>
        </div>""")
    if records and any(r.status == "preview" for r in records):
        st.caption("Preview timings are local. API calls count network attempts only.")


@st.fragment(run_every=0.6)
def _watch(work: Workspace) -> None:
    """Refresh just the request panel until the current turn finishes."""
    if "job" not in S:
        return
    if S.job.done():
        _finish()
        st.rerun()
    _telemetry(work)


def _sidebar(work: Workspace, settings: Settings) -> None:
    busy = "job" in S
    with st.sidebar:
        st.html('<h2 class="preferences">Preferences</h2>')
        st.selectbox(
            "Language",
            get_args(Language),
            key="language",
            disabled=busy,
            help="Choose the output language. Each language keeps separate conversations.",
        )
        st.toggle(
            "Mock TTS",
            value=settings.mock_tts,
            key="mock",
            disabled=busy,
            help="Use silent WAVs instead of calling Bulbul. Voice input still uses Saaras.",
        )
        st.caption(
            "Silent audio · saves voice credits" if S.mock else "Spoken warnings and drill replies"
        )
        st.divider()
        if busy:
            _watch(work)
        else:
            _telemetry(work)
        st.divider()
        st.button(
            "Clear session",
            type="tertiary",
            icon=":material/delete_sweep:",
            on_click=_clear,
            disabled=busy,
            help="Clear all messages, uploads, cache and metrics.",
        )


def _sample(mode: Mode, *, disabled: bool = False) -> None:
    st.button(
        "Try Sample",
        icon=":material/bolt:",
        key=f"sample_{mode}",
        on_click=_submit,
        args=(mode, True),
        disabled=disabled or "job" in S,
        width="stretch",
    )


def _notice(view: View) -> None:
    if view.error:
        st.error(view.error)
    elif view.preview:
        st.badge("Local preview · simulated responses", color="orange", icon=":material/info:")


def _bubble(name: str, message: str, *, outgoing: bool = False) -> None:
    side = "outgoing" if outgoing else "incoming"
    st.html(f'<div class="bubble {side}"><small>{escape(name)}</small>{escape(message)}</div>')


def _audio(data: bytes, silent: bool) -> None:
    if silent:
        st.caption("Silent preview · turn off Mock TTS and run again for speech.")
    else:
        st.audio(data, format="audio/wav")


def _shield(work: Workspace) -> None:
    view = work.shield(S.language)
    busy = "job" in S
    st.header("Check for scams", anchor=False)
    st.caption("Get a risk score, the warning signs and a next step in your language.")
    left, right = st.columns([1.06, 1], gap="medium")
    with left, st.container(border=True, key="input_card"):
        st.segmented_control(
            "Input type",
            ["Message", "Image or PDF", "Voice note"],
            default="Message",
            required=True,
            key="source",
            label_visibility="collapsed",
            width="stretch",
            disabled=busy,
            on_change=_reset,
            args=("shield",),
        )
        if S.source == "Message":
            st.text_area(
                "Suspicious message",
                key="sms",
                height=176,
                max_chars=16000,
                placeholder="Paste an SMS or WhatsApp message here…",
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
        elif S.source == "Image or PDF":
            st.file_uploader(
                "Upload a screenshot, bill or PDF",
                type=["jpg", "jpeg", "png", "webp", "pdf"],
                key="document",
                max_upload_size=100,
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
        else:
            st.radio(
                "Voice note source",
                ["Upload", "Record"],
                horizontal=True,
                label_visibility="collapsed",
                key="audio_source",
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
            if S.audio_source == "Record":
                st.audio_input(
                    "Record up to 30 seconds",
                    key="recording",
                    disabled=busy,
                    on_change=_reset,
                    args=("shield",),
                )
            else:
                st.file_uploader(
                    "Voice note up to 30 seconds",
                    type=AUDIO,
                    key="voice",
                    disabled=busy,
                    max_upload_size=15,
                    on_change=_reset,
                    args=("shield",),
                )
        primary, sample = st.columns([1.4, 1], gap="small", wrap=False)
        with primary:
            st.button(
                "Analyze",
                type="primary",
                icon=":material/search:",
                width="stretch",
                key="analyze",
                on_click=_submit,
                args=("shield",),
                disabled=busy,
            )
        with sample:
            _sample("shield")
        st.caption("Remove personal details first. Live inputs are sent to Sarvam.")
        if view.error:
            st.error(view.error)
    with right, st.container(border=True, key="risk_card"):
        result = view.shield
        if not result:
            st.html("""<div class="empty-result">
            <div class="lens"><i></i><i></i><i></i></div>
            <h3>Ready to check</h3><p>Choose <b>Try Sample</b> to see how a
            bank impersonation SMS is assessed.</p></div>""")
            return
        risk = round(result.risk_score * 100)
        _notice(view)
        tone = "red" if risk >= 70 else "orange" if risk >= 35 else "green"
        categories = {
            "safe": "No clear scam detected",
            "kyc_phishing": "KYC phishing",
            "job_scam": "Job scam",
            "upi_collect": "UPI collect request",
            "digital_arrest": "Digital arrest",
        }
        st.html(f"""<div class="score {tone}">
            <div><small>Scam probability</small><h3>{categories[result.category]}</h3></div>
            <strong>{risk}%</strong></div>
            <div class="meter {tone}"><div style="width:{risk}%"></div></div>""")
        st.html(f'<div class="explanation">{escape(result.explanation)}</div>')
        if result.red_flags:
            flags = "".join(f"<li>{escape(flag)}</li>" for flag in result.red_flags)
            st.html(f'<div class="flags"><b>Warning signs</b><ul>{flags}</ul></div>')
        if not view.preview:
            _audio(result.audio_bytes, view.silent)
        st.caption(f"{result.latency_ms:,.0f} ms · {result.helpline_action}")


def _drill(work: Workspace) -> None:
    busy = "job" in S
    st.header("Practice a scam call", anchor=False)
    st.caption("Respond to a fictional caller for up to six turns. Use invented details only.")
    left, right = st.columns([1.15, 1], gap="medium")
    with left, st.container(border=True, key="practice_card"):
        st.selectbox(
            "Scenario",
            list(SCENARIOS),
            format_func=SCENARIOS.__getitem__,
            key="scenario",
            disabled=busy,
        )
        view = work.training(S.language, S.scenario)
        session = view.drill
        assert session
        with st.container(
            height=340 if session.turn_count > 1 else "content",
            border=False,
            autoscroll=session.turn_count > 1,
        ):
            _bubble("Practice scenario", session.opening)
            for exchange in session.history:
                _bubble("You", exchange.user.message, outgoing=True)
                _bubble("Practice caller", exchange.assistant.message)
        if view.last_turn and not view.preview:
            _audio(view.last_turn.audio_bytes, view.last_turn.mocked)
        if view.preview:
            st.caption("Start a new drill with live keys to practice your own replies.")
        elif not session.is_complete:
            st.chat_input(
                "Reply or record a voice note",
                accept_audio=True,
                accept_file=True,
                file_type=AUDIO,
                max_upload_size=15,
                max_chars=4000,
                key="learner",
                disabled=busy,
                on_submit=_submit,
                args=("drill",),
            )
        else:
            st.success("Drill complete. Review your scorecard.")
        _notice(view)
        new, sample = st.columns(2, wrap=False)
        with new:
            st.button(
                "New drill",
                width="stretch",
                key="new_drill",
                disabled=busy,
                icon=":material/restart_alt:",
                on_click=_reset,
                args=("drill",),
            )
        with sample:
            _sample("drill", disabled=bool(work.training(S.language, "upi_collect").last_turn))
    with right, st.container(border=True, key="training_results"):
        st.subheader("Scam Survival Score", anchor=False)
        st.progress(
            session.turn_count / MAX_TURNS, text=f"Turn {session.turn_count} of {MAX_TURNS}"
        )
        if not session.history:
            st.write("Your score starts at 100. See how each reply affects it.")
            st.caption("Try Sample plays a UPI collect request and a sample refusal.")
            return
        card = evaluate_session(session)
        st.html(f'<div class="points">{card.scam_survival_score}<small> / 100</small></div>')
        st.caption("Tactics used · " + " · ".join(card.tactics_used))
        for label, feedback in (("What worked", card.did_right), ("What to watch", card.did_wrong)):
            if feedback:
                st.markdown(f"**{label}**")
                for line in feedback:
                    st.write(line)
        st.code(card.family_safe_word_card, language=None, wrap_lines=True)


def _honeypot(work: Workspace) -> None:
    busy = "job" in S
    st.header("Document a suspicious chat", anchor=False)
    st.caption("Collect evidence and review a draft reply. Nothing is sent to the other person.")
    left, right = st.columns([1.15, 1], gap="medium")
    with left, st.container(border=True, key="counter_card"):
        st.selectbox(
            "Persona",
            list(PERSONAS),
            format_func=PERSONAS.__getitem__,
            key="persona",
            disabled=busy,
        )
        view = work.counter(S.language, S.persona)
        agent = view.agent
        assert agent
        if agent.history:
            with st.container(
                height=300 if len(agent.history) > 1 else "content",
                border=False,
                autoscroll=len(agent.history) > 1,
            ):
                for turn in agent.history:
                    _bubble("Incoming message", turn.message)
                    _bubble("Draft · unsent", turn.reply, outgoing=True)
            last = agent.history[-1]
            if last.reply_fallback or last.regex_only:
                st.caption(
                    "Local fallback active. Review the extracted details against the original."
                )
        else:
            st.write("Paste the sender’s message below, or try a fictional bank message.")
        if view.sample:
            st.caption("Choose New chat to keep your own messages separate from this sample.")
        else:
            st.chat_input(
                "Paste the incoming message",
                key="sender",
                max_chars=16000,
                disabled=busy,
                on_submit=_submit,
                args=("honeypot",),
            )
        _notice(view)
        new, sample = st.columns(2, wrap=False)
        with new:
            st.button(
                "New chat",
                key="new_chat",
                width="stretch",
                on_click=_reset,
                icon=":material/restart_alt:",
                args=("honeypot",),
                disabled=busy,
            )
        with sample:
            _sample("honeypot", disabled=bool(agent.history))
    with right, st.container(border=True, key="evidence_card"):
        st.subheader("Collected indicators", anchor=False)
        intel = agent.intel
        if not agent.history:
            st.caption(
                "Payment IDs, phone numbers, accounts, links and claimed organizations appear here."
            )
            st.divider()
            st.write("After one message, you can copy a summary or download a full 1930 report.")
            return
        st.caption("Unverified · compare these details with the original messages.")
        for label, values in (
            ("Claimed organizations", intel.claimed_organizations),
            ("Possible tactics", intel.tactics),
            ("UPI IDs", intel.upi_ids),
            ("Phone numbers", intel.phone_numbers),
            ("Bank accounts", intel.bank_accounts),
            ("Suspicious links", intel.suspicious_links),
        ):
            if values:
                st.html(
                    f'<div class="indicator"><small>{label}</small>'
                    + "<br>".join(escape(value) for value in values)
                    + "</div>"
                )
        marker = "Fictional sample · do not submit\n" if view.sample else ""
        with st.expander("Copy short description"):
            st.code(marker + agent.generate_1930_report(brief=True), language=None, wrap_lines=True)
        st.download_button(
            "Download 1930 report",
            marker + agent.generate_1930_report(),
            file_name="kavach-1930-sample.txt" if view.sample else "kavach-1930-report.txt",
            mime="text/plain",
            width="stretch",
            icon=":material/download:",
            type="primary",
            on_click="ignore",
            disabled=busy,
        )
        if not view.sample:
            st.caption("Keep the report private. Review it before submitting to cybercrime.gov.in.")


def main() -> None:
    """Render the three tools and the current session's controls and metrics."""
    st.set_page_config(page_title="Kavach AI · Scam protection", page_icon="🛡️", layout="wide")
    st.html(Path(__file__).with_suffix(".css"))
    try:
        settings = Settings()
    except ValidationError:
        st.error("Check the server's environment settings, then restart the app.")
        return
    if "work" not in S:
        S.work = Workspace(settings)
    _sidebar(S.work, settings)
    st.html("""
        <div class="masthead">
          <div class="brand">
            <span class="mark" aria-hidden="true"></span>
            <h1>Kavach <span>AI</span></h1>
          </div>
          <a href="https://cybercrime.gov.in/" target="_blank" rel="noopener noreferrer">
            Report fraud &nbsp; <b>1930</b> &nbsp;↗
          </a>
        </div>""")
    if "job" in S:
        st.status(PROGRESS[S.working_mode], state="running")
    shield, drill, counter = st.tabs(TABS, key="modes")
    with shield:
        _shield(S.work)
    with drill:
        _drill(S.work)
    with counter:
        _honeypot(S.work)


if __name__ == "__main__":
    main()
