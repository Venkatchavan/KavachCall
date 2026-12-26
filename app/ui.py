"""Kavach AI Streamlit entry point. Run with python -m streamlit run app/ui.py."""

import asyncio
import sys
from concurrent.futures import Future, ThreadPoolExecutor, wait
from functools import partial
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

from app.community import PRACTICE, Warning, contribute, dashboard, listen, share_card
from app.config import Settings
from app.core.usage import LimitReached, SessionBudget
from app.i18n import catalogue, tabs, translate
from app.languages import LANGUAGES, display_name
from app.models.schemas import DocumentRequest, TranscriptionRequest
from app.modules.drill import MAX_TURNS, evaluate_session
from app.modules.shield import ShieldInputError
from app.prompts.personas import PersonaId
from app.prompts.scenarios import ScenarioId
from app.samples import SMS, Mode
from app.services.sarvam_client import SarvamError
from app.ui_session import Input, View, Workspace
from app.uploads import AUDIO, DOCUMENTS, prepare_upload

S = st.session_state
SCENARIOS: list[ScenarioId] = ["upi_collect", "digital_arrest", "kyc_urgent", "job_scam"]
PROGRESS: dict[Mode, str] = {"shield": "checking", "drill": "assessing", "honeypot": "extracting"}


def t(key: str) -> str:
    """Select a reviewed label on the Streamlit thread."""
    return translate(S.get("language", "English"), key)


def _practice(scenario: ScenarioId) -> None:
    """Pass only a fixed scenario ID. Resume an in-progress drill if available."""
    S.scenario = scenario
    current = S.work.training(S.language, scenario)
    if current.sample or (current.drill and current.drill.is_complete):
        _reset("drill")
    S.modes = t("drill")


def _senior_changed() -> None:
    """Default to recording on an empty form, preserving an existing check."""
    if S.get("sms") or S.get("document") or S.get("recording") or S.get("voice"):
        return
    if S.senior:
        S.before_senior = S.get("source", "Message")
        S.source = "Voice note"
        S.audio_source = "Record"
        S.modes = t("shield")
    else:
        S.source = S.pop("before_senior", "Message")
    _reset("shield")


def _language_changed() -> None:
    """Keep the same tool open when the labels change."""
    old = S.get("previous_language", "English")
    previous = tabs(old)
    active = S.get("modes", previous[0])
    S.modes = tabs(S.language)[previous.index(active) if active in previous else 0]
    S.previous_language = S.language


@st.cache_resource
def _workers() -> ThreadPoolExecutor:
    """Share only the bounded worker pool. Each user owns their state and HTTP clients."""
    return ThreadPoolExecutor(max_workers=8, thread_name_prefix="kavach")


def _worker(work: Workspace, mode: Mode, view: View, config: Settings, value: Input | None) -> None:
    """Run the callback in its own event loop without blocking the Streamlit script."""
    try:
        asyncio.run(work.run(mode, view, config, value))
    except LimitReached as exc:
        view.limit = exc.reason
    except (SarvamError, ShieldInputError) as error:
        if view.language == "English":
            view.error = str(error)
        elif isinstance(error, SarvamError):
            missing = error.status_code in (401, 403) or "SARVAM_API_KEY" in str(error)
            view.error = translate(view.language, "keys" if missing else "http")
        else:
            view.error = translate(view.language, "retry")
    except (ValueError, TimeoutError):
        view.error = translate(view.language, "retry")


def _upload(file: UploadedFile | None, *, audio: bool) -> DocumentRequest | TranscriptionRequest:
    if file is None or not file.size:
        raise ValueError("Please choose a file or record a voice note first.")
    return prepare_upload(file.name, file.getvalue(), audio=audio)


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
    mode: Mode = S.pop("working_mode")
    if job.exception():
        view.error = t("retry")
    elif S.senior and S.modes == t(mode) and not (view.error or view.limit or view.preview):
        S.play_once = mode


def _submit(mode: Mode, sample: bool = False) -> None:
    """Handle a single button or chat submission and hand slow work to a worker."""
    if "job" in S:
        return
    work: Workspace = S.work
    if mode == "shield":
        if sample:
            # Programmatically replacing the shared input bypasses the widget's
            # on_change callback. Drop results for the old input in every language.
            if S.source != "Message" or S.get("sms") != SMS:
                _reset("shield")
            S.source, S.sms = "Message", SMS
        view = work.shield(S.language)
    elif mode == "drill":
        if sample:
            S.scenario = "upi_collect"
        view = work.training(S.language, S.scenario)
    else:
        view = work.counter(S.language, S.persona)
    view.limit = ""
    try:
        value = None if sample else _read_input(mode)
    except ValidationError:
        view.error = t("invalid")
        return
    except ValueError:
        view.error = t("missing") if mode == "shield" and S.source == "Message" else t("invalid")
        return
    config = Settings().model_copy(update={"mock_tts": S.mock})
    S.working_mode, S.working_view = mode, view
    with st.spinner(t(PROGRESS[mode]), show_time=True):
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
        if key not in ("language", "mock", "budget", "senior", "previous_language"):
            del S[key]


def _telemetry(work: Workspace) -> None:
    work.activity.drain()
    cache = work.cache
    rate = t("off") if cache is None else "—"
    if cache is not None and cache.lookups:
        rate = f"{cache.hits / cache.lookups:.0%}"
    records = work.activity.recent
    rows = "".join(
        '<div class="request"><div><b>'
        f"{escape(t('result') if row.name == 'Shield result' else row.name)}</b>"
        f"<small>{escape(t(row.mode))} · "
        f"{escape(t('mocked' if row.status == 'mock' else row.status))}</small></div>"
        f"<span>{row.ms:.1f} ms</span></div>"
        for row in records
    )
    if not rows:
        rows = f'<p class="quiet">{t("times")}</p>'
    st.html(f"""
        <div class="telemetry">
          <h3><span class="signal"></span>{t("telemetry")}</h3>
          <div class="counters">
           <div><small>{t("calls")}</small><strong>{work.activity.calls}</strong></div>
           <div><small>{t("hits")}</small><strong>{rate}</strong></div>
          </div>
          <div class="requests">{rows}</div>
        </div>""")
    try:
        used = work.budget.counters.spent()
    except LimitReached:
        st.caption(t("storage"))
    else:
        cap = work.budget.limit
        st.progress(min(1.0, used / cap) if cap else 1.0, text=f"{t('credits')} · {used}/{cap}")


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
        st.html(f'<h2 class="preferences">{t("preferences")}</h2>')
        st.selectbox(
            t("language"),
            LANGUAGES,
            key="language",
            disabled=busy,
            on_change=_language_changed,
            format_func=display_name,
        )
        st.toggle(t("mock"), value=settings.mock_tts, key="mock", disabled=busy)
        st.caption(t("silent") if S.mock else t("spoken"))
        st.divider()
        if busy:
            _watch(work)
        else:
            _telemetry(work)
        st.divider()
        st.button(
            t("clear"),
            type="tertiary",
            icon=":material/delete_sweep:",
            on_click=_clear,
            disabled=busy,
        )


def _sample(mode: Mode, *, disabled: bool = False) -> None:
    st.button(
        t("sample"),
        icon=":material/bolt:",
        key=f"sample_{mode}",
        on_click=_submit,
        args=(mode, True),
        disabled=disabled or "job" in S,
        width="stretch",
    )


def _notice(view: View) -> None:
    if view.limit:
        st.warning(t(view.limit))
    if view.error:
        st.error(view.error)
    elif view.preview:
        st.badge(t("local"), color="orange", icon=":material/info:")


def _bubble(name: str, message: str, *, outgoing: bool = False) -> None:
    side = "outgoing" if outgoing else "incoming"
    st.html(f'<div class="bubble {side}"><small>{escape(name)}</small>{escape(message)}</div>')


def _audio(mode: Mode, data: bytes, silent: bool) -> None:
    """Keep hidden tabs quiet and never replay an older warning on a rerun."""
    if S.modes != t(mode):
        return
    if silent:
        st.caption(t("no_speech"))
    else:
        st.audio(data, format="audio/wav", autoplay=S.get("play_once") == mode)


def _shield(work: Workspace) -> None:
    view = work.shield(S.language)
    busy = "job" in S
    st.header(t("shield_title"), anchor=False)
    if (
        S.senior
        and S.get("source", "Voice note") == "Voice note"
        and S.get("audio_source", "Record") == "Record"
    ):
        st.write(t("voice_help"))
        if S.modes == t("shield"):
            listen(S.language, "help", t("voice_help"))
    else:
        st.caption(t("shield_desc"))
    left, right = st.columns([1.06, 1], gap="medium")
    with left, st.container(border=True, key="input_card"):
        st.segmented_control(
            t("input"),
            ["Message", "Image or PDF", "Voice note"],
            format_func={
                "Message": t("message"),
                "Image or PDF": t("document"),
                "Voice note": t("voice"),
            }.__getitem__,
            default="Voice note" if S.senior else "Message",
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
                t("suspicious"),
                key="sms",
                height=176,
                max_chars=16000,
                placeholder=t("paste"),
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
        elif S.source == "Image or PDF":
            st.file_uploader(
                t("upload_doc"),
                type=list(DOCUMENTS),
                key="document",
                max_upload_size=100,
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
        else:
            st.radio(
                t("audio_source"),
                ["Upload", "Record"],
                format_func={"Upload": t("upload"), "Record": t("record")}.__getitem__,
                index=1 if S.senior else 0,
                horizontal=True,
                label_visibility="collapsed",
                key="audio_source",
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
            if S.audio_source == "Record":
                st.audio_input(
                    t("record_help"),
                    key="recording",
                    disabled=busy,
                    on_change=_reset,
                    args=("shield",),
                )
            else:
                st.file_uploader(
                    t("clip"),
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
                t("analyze"),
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
        st.caption(t("privacy"))
        if view.error or (view.limit and not view.shield):
            _notice(view)
    with right, st.container(border=True, key="risk_card"):
        result = view.shield
        if not result:
            st.html(f"""<div class="empty-result">
            <div class="lens"><i></i><i></i><i></i></div>
            <h3>{t("ready")}</h3><p>{t("try")}</p></div>""")
            return
        risk = round(result.risk_score * 100)
        _notice(view)
        tone = "red" if risk >= 70 else "orange" if risk >= 35 else "green"
        st.html(f"""<div class="score {tone}">
            <div><small>{t("probability")}</small><h3>{t(result.category)}</h3></div>
            <strong>{risk}%</strong></div>
            <div class="meter {tone}"><div style="width:{risk}%"></div></div>""")
        st.html(f'<div class="explanation">{escape(result.explanation)}</div>')
        if result.red_flags:
            flags = "".join(f"<li>{escape(flag)}</li>" for flag in result.red_flags)
            st.html(f'<div class="flags"><b>{t("flags")}</b><ul>{flags}</ul></div>')
        if not view.preview:
            _audio("shield", result.audio_bytes, view.silent)
        if S.senior and S.modes == t("shield") and (view.silent or view.preview):
            listen(S.language, "advice", t("tip_" + result.category), advice=True)
        st.caption(f"{result.latency_ms:,.0f} ms · {t('fraud')} · 1930 / cybercrime.gov.in")
        if result.category in PRACTICE:
            st.button(
                t("practice"),
                key="practice",
                icon=":material/school:",
                width="stretch",
                disabled=busy,
                on_click=_practice,
                args=(PRACTICE[result.category],),
            )
            share_card(Warning(result.category, view.language))
            contribute(view, work.budget.counters, busy=busy)


def _drill(work: Workspace) -> None:
    busy = "job" in S
    st.header(t("drill_title"), anchor=False)
    st.caption(t("drill_help"))
    left, right = st.columns([1.15, 1], gap="medium")
    with left, st.container(border=True, key="practice_card"):
        st.selectbox(
            t("scenario"),
            list(SCENARIOS),
            format_func=partial(translate, S.language),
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
            _bubble(t("opening"), session.opening)
            for exchange in session.history:
                _bubble(t("you"), exchange.user.message, outgoing=True)
                _bubble(t("caller"), exchange.assistant.message)
        if S.senior and S.modes == t("drill") and not session.history:
            listen(S.language, "opening", session.opening)
        if view.last_turn and not view.preview:
            _audio("drill", view.last_turn.audio_bytes, view.last_turn.mocked)
        if view.preview:
            st.caption(t("drill_preview"))
        elif not session.is_complete:
            st.chat_input(
                t("reply"),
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
            st.success(t("complete"))
        _notice(view)
        new, sample = st.columns(2, wrap=False)
        with new:
            st.button(
                t("new_drill"),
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
        st.subheader(t("score"), anchor=False)
        st.progress(
            session.turn_count / MAX_TURNS,
            text=t("turn").format(n=session.turn_count, max=MAX_TURNS),
        )
        if not session.history:
            st.write(t("starts"))
            st.caption(t("refusal"))
            return
        card = evaluate_session(session)
        st.html(f'<div class="points">{card.scam_survival_score}<small> / 100</small></div>')
        st.caption(t("tactics") + " · " + " · ".join(t(item) for item in card.tactics_used))
        for label, feedback in ((t("right"), card.did_right), (t("wrong"), card.did_wrong)):
            if feedback:
                st.markdown(f"**{label}**")
                for line in feedback:
                    st.write(line)
        st.code(card.family_safe_word_card, language=None, wrap_lines=True)


def _honeypot(work: Workspace) -> None:
    busy = "job" in S
    st.header(t("counter_title"), anchor=False)
    st.caption(t("counter_help"))
    left, right = st.columns([1.15, 1], gap="medium")
    with left, st.container(border=True, key="counter_card"):
        st.selectbox(
            t("persona"),
            list(get_args(PersonaId)),
            format_func=partial(translate, S.language),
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
                    _bubble(t("incoming"), turn.message)
                    _bubble(t("draft"), turn.reply, outgoing=True)
            last = agent.history[-1]
            if last.reply_fallback or last.regex_only:
                st.caption(t("fallback"))
        else:
            st.write(t("try_chat"))
        if view.sample:
            st.caption(t("separate"))
        else:
            st.chat_input(
                t("paste_chat"),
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
                t("new_chat"),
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
        st.subheader(t("evidence"), anchor=False)
        intel = agent.intel
        if not agent.history:
            st.caption(t("evidence_help"))
            st.divider()
            st.write(t("report_help"))
            return
        st.caption(t("unverified"))
        for label, values in (
            (t("orgs"), intel.claimed_organizations),
            (t("tricks"), [t(item) for item in intel.tactics]),
            (t("handles"), intel.upi_ids),
            (t("phones"), intel.phone_numbers),
            (t("accounts"), intel.bank_accounts),
            (t("links"), intel.suspicious_links),
        ):
            if values:
                st.html(
                    f'<div class="indicator"><small>{label}</small>'
                    + "<br>".join(escape(value) for value in values)
                    + "</div>"
                )
        marker = t("fiction") + "\n" if view.sample else ""
        labels = catalogue(view.language)
        with st.expander(t("copy")):
            st.code(
                marker + agent.generate_1930_report(brief=True, labels=labels),
                language=None,
                wrap_lines=True,
            )
        st.download_button(
            t("download"),
            marker + agent.generate_1930_report(labels=labels),
            file_name="kavach-1930-sample.txt" if view.sample else "kavach-1930-report.txt",
            mime="text/plain",
            width="stretch",
            icon=":material/download:",
            type="primary",
            on_click="ignore",
            disabled=busy,
        )
        if not view.sample:
            st.caption(t("private"))


def main() -> None:
    """Render the three tools and the current session's controls and metrics."""
    st.set_page_config(page_title="Kavach AI", page_icon="🛡️", layout="wide")
    st.html(Path(__file__).with_suffix(".css"))
    try:
        settings = Settings()
    except ValidationError:
        st.error(t("check_settings"))
        return
    if "budget" not in S:
        S.budget = SessionBudget(settings)
    if "work" not in S:
        S.work = Workspace(settings, S.budget)
    _sidebar(S.work, settings)
    with st.container(key="masthead", horizontal=True, vertical_alignment="center", gap="medium"):
        st.html(
            """<div class="brand">
            <span class="mark" aria-hidden="true"></span>
            <h1>Kavach <span>AI</span></h1>
        </div>""",
            width="stretch",
        )
        st.toggle(
            t("senior"),
            key="senior",
            on_change=_senior_changed,
            disabled="job" in S,
            help=t("senior_help"),
        )
        st.html(
            f"""<div class="masthead"><a href="https://cybercrime.gov.in/" target="_blank"
            rel="noopener noreferrer">{t("fraud")} &nbsp; <b>1930</b> &nbsp;↗</a></div>""",
            width="content",
        )
    if S.senior:
        st.html('<div class="senior-mode" aria-hidden="true"></div>')
    if "job" in S:
        st.status(t(PROGRESS[S.working_mode]), state="running")
    shield, drill, counter = st.tabs(tabs(S.language), key="modes", on_change="rerun")
    with shield:
        _shield(S.work)
        dashboard(S.language, S.budget.counters)
    with drill:
        _drill(S.work)
    with counter:
        _honeypot(S.work)
    S.pop("play_once", None)


if __name__ == "__main__":
    main()
