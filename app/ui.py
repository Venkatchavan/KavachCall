"""Kavach AI Streamlit entry point. Run with python -m streamlit run app/ui.py."""

import asyncio
import sys
from concurrent.futures import Future, ThreadPoolExecutor, wait
from functools import partial
from html import escape
from pathlib import Path
from secrets import token_hex
from time import time
from typing import Literal, get_args

import streamlit as st
from pydantic import ValidationError
from streamlit.runtime.uploaded_file_manager import UploadedFile

# Streamlit Cloud puts app/ on the import path when it runs this file directly.
if __name__ == "__main__":
    project_root = str(Path(__file__).resolve().parents[1])
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

from app._media_worker import AUDIO_MIB, DOCUMENT_MIB
from app.benchmark_ui import accuracy_dashboard
from app.community import PRACTICE, contribute, dashboard, listen, share_card
from app.config import Settings
from app.core.security import Event, authenticate_operator, operator_metrics, record
from app.core.usage import LimitReached, SessionBudget
from app.i18n import catalogue, tabs, translate
from app.languages import LANGUAGES, TranslationCode, display_name
from app.models.schemas import DocumentRequest, TranscriptionRequest
from app.modules.advisories import public_notices
from app.modules.drill import Difficulty, evaluate_session
from app.modules.shield import ShieldInputError
from app.modules.upi import EXAMPLE, QRCheck, check_qr
from app.prompts.personas import PersonaId
from app.prompts.scenarios import ScenarioId, advice_key
from app.samples import SMS, MediaSample, Mode
from app.services.sarvam_client import SarvamError
from app.trusted import trusted_contacts
from app.ui_session import Input, Review, View, Workspace
from app.uploads import AUDIO, DOCUMENTS, UploadError, prepare_upload
from app.visuals import stylesheet

S = st.session_state
SCENARIOS: tuple[ScenarioId, ...] = get_args(ScenarioId)
CALL_TOPICS: tuple[Literal["not_sure"] | ScenarioId, ...] = ("not_sure", *SCENARIOS)
SOURCES = {
    "Message": "check_message",
    "Image or PDF": "upload_screenshot",
    "Voice note": "record_voice",
}
PROGRESS: dict[Mode, str] = {"shield": "checking", "drill": "assessing", "honeypot": "extracting"}
QR = "UPI QR"


def t(key: str) -> str:
    """Select a reviewed label on the Streamlit thread."""
    return translate(S.get("language", "English"), key)


def _emergency_help() -> None:
    """Keep official destinations independent of model output, keys and storage."""
    st.html(f"""
        <section class="urgent-help" aria-label="{escape(t("fraud"))}">
          <div class="loss">
            <strong>{escape(t("money_lost"))}</strong>
            <a class="hotline" href="tel:1930">{escape(t("call_now"))}</a>
            <span>{escape(t("bank_help"))}</span>
            <a href="https://cybercrime.gov.in/" target="_blank"
               rel="noopener noreferrer">{escape(t("fraud"))} ↗</a>
          </div>
          <div class="suspicious">
            <strong>{escape(t("suspect_only"))}</strong>
            <a href="https://sancharsaathi.gov.in/sfc/" target="_blank"
               rel="noopener noreferrer">{escape(t("chakshu"))} ↗</a>
          </div>
        </section>""")
    with st.expander(
        t("on_call"), key="call_help", icon=":material/phone_in_talk:", on_change=_dismiss
    ) as panel:
        if not panel.open:
            return
        st.html(f'<strong class="hang-up" role="alert">{escape(t("hang_up"))}</strong>')
        language = S.get("language", "English")
        topic = st.selectbox(
            t("ask_about"), CALL_TOPICS, format_func=partial(translate, language), key="call_topic"
        )
        if topic == "not_sure":
            advice, reply = t("verify_independently"), t("call_exit")
        else:
            advice, reply = t(advice_key(topic)), t(f"sample_reply_{topic}")
        st.write(advice)
        _bubble(t("say"), reply)
        listen(
            language,
            "call_help",
            f"{t('hang_up')} {advice} {t('say')}. {reply}",
            advice=True,
        )


def _toggle_contacts() -> None:
    """Keep the browser component mounted between visits within this session."""
    _dismiss()
    if "contact_epoch" not in S:
        S.contact_epoch = token_hex(16)
    S.contacts_open = not S.get("contacts_open", False)


def _masthead() -> None:
    """Keep primary accessibility and language controls within reach on mobile."""
    with st.container(key="masthead", horizontal=True, vertical_alignment="center", gap="medium"):
        st.html(
            '<div class="brand"><span aria-hidden="true"></span>Kavach AI</div>',
            width="stretch",
        )
        st.button(
            t("trusted"),
            key="family_access",
            icon=":material/close:" if S.get("contacts_open") else ":material/group:",
            type="primary" if S.get("contacts_open") else "secondary",
            on_click=_toggle_contacts,
        )
        st.toggle(
            t("senior"),
            key="senior",
            on_change=_senior_changed,
            disabled="job" in S,
            help=t("senior_help"),
        )
        st.selectbox(
            t("language"),
            LANGUAGES,
            key="language",
            disabled="job" in S,
            on_change=_language_changed,
            format_func=display_name,
            label_visibility="collapsed",
            width=204,
        )


def _intro() -> None:
    """Use a single page heading, reflecting the active tool and selected language."""
    if S.senior and S.get("modes", t("shield")) == t("shield"):
        heading = "qr" if _source() == QR else SOURCES.get(S.get("senior_source", ""), "received")
        st.html(f'<h1 class="senior-heading">{escape(t(heading))}</h1>')
        return
    title, description = {
        t("drill"): ("drill_title", "drill_help"),
        t("honeypot"): ("counter_title", "counter_help"),
    }.get(S.get("modes", ""), ("shield_title", "shield_desc"))
    typography = "latin" if S.language == "English" else "indic"
    st.html(f"""
        <div class="intro {typography}">
          <h1>{escape(t(title))}</h1>
          <p>{escape(t(description))}</p>
        </div>""")


def _dismiss() -> None:
    """Discard a pending transfer when the user cancels or changes context."""
    S.pop("pending", None)


def _practice(scenario: ScenarioId) -> None:
    """Pass only a fixed scenario ID. Resume an in-progress drill if available."""
    _dismiss()
    S.scenario = scenario
    current = _current_view("drill")
    if current.sample or (current.drill and current.drill.is_complete):
        _reset("drill")
    S.modes = t("drill")


def _senior_changed() -> None:
    """Start with a choice on an empty form. Preserve a check already in progress."""
    _dismiss()
    if S.senior:
        filled = S.get("sms") or any(S.get(key) for key in ("document", "recording", "voice"))
        view = S.work.shield(S.language)
        if view.media_sample is not None:
            filled = True
        elif S.get("sms") == SMS and view.sample:
            _reset("shield")
            filled = False
        # The segmented control is unmounted in Senior mode. Streamlit will
        # remove its widget key, so keep the active choice independently.
        S.senior_source = S.get("source") if filled or S.get("source") == QR else None
        S.modes = t("shield")
    else:
        S.source = S.pop("senior_source", None) or "Message"


def _source() -> str | None:
    return S.get("senior_source" if S.senior else "source")


def _choose_source(source: str | None) -> None:
    """Open just the requested input, or return to the three choices."""
    _reset("shield")
    S.senior_source = source
    if source == "Voice note":
        S.audio_source = "Record"


def _language_changed() -> None:
    """Keep the same tool open when the labels change."""
    _dismiss()
    old = S.get("previous_language", "English")
    previous = tabs(old)
    active = S.get("modes", previous[0])
    S.modes = tabs(S.language)[previous.index(active) if active in previous else 0]
    # Selectboxes exchange translated labels with the browser. Reassign the stable
    # IDs to send fresh labels even when the underlying selection hasn't changed.
    # A translated expander label also changes its widget ID. Keep help open.
    for key in (
        "scenario",
        "persona",
        "call_topic",
        "difficulty",
        "call_help",
        "advisories",
        "trends",
        "accuracy",
        "case_language",
        "case_label",
    ):
        if key in S:
            S[key] = S[key]
    S.previous_language = S.language


@st.cache_resource
def _workers() -> ThreadPoolExecutor:
    """Share only the bounded worker pool. Each user owns their state and HTTP clients."""
    return ThreadPoolExecutor(max_workers=8, thread_name_prefix="kavach")


def _worker(
    work: Workspace,
    mode: Mode,
    view: View,
    config: Settings,
    value: Input | MediaSample | None,
    target: TranslationCode | None,
) -> None:
    """Run the callback in its own event loop without blocking the Streamlit script."""
    if target is not None:
        try:
            asyncio.run(work.translate_warning(view, config, target))
        except LimitReached as exc:
            view.translation_error = exc.reason
        except (SarvamError, ValueError, TimeoutError):
            view.translation_error = "translate_error"
        return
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
    with st.spinner(t("preparing")):
        return prepare_upload(file.name, file.getvalue(), audio=audio)


def _read_input(mode: Mode) -> Input:
    if mode == "shield":
        if _source() == QR:
            raise ValueError("Use the local QR check")
        if _source() == "Image or PDF":
            return _upload(S.document, audio=False)
        if _source() == "Voice note":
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
    if S.pop("translating", False):
        if job.exception():
            view.translation_error = "translate_error"
        return
    if job.exception():
        view.error = t("retry")
    elif S.senior and S.modes == t(mode) and not (view.error or view.limit or view.preview):
        S.play_once = mode


def _current_view(mode: Mode) -> View:
    work: Workspace = S.work
    if mode == "shield":
        return work.shield(S.language)
    if mode == "drill":
        return work.training(S.language, S.scenario, S.get("difficulty", "standard"))
    return work.counter(S.language, S.persona)


def _submit(mode: Mode, sample: bool = False) -> None:
    """Only fixed samples run immediately. Custom inputs always stop for review."""
    if "job" in S:
        return
    _dismiss()
    fixture = None
    if sample and mode == "shield":
        source = _source()
        if source == QR:
            return
        if source in (MediaSample.DOCUMENT.value, MediaSample.VOICE.value):
            fixture = MediaSample(source)
            _reset("shield")
        else:
            if source != "Message" or S.get("sms") != SMS:
                _reset("shield")
            if S.senior:
                S.senior_source = "Message"
            S.sms = SMS
    elif mode == "shield" and _current_view(mode).sample:
        _reset("shield")
    view = _current_view(mode)
    view.limit = ""
    view.error = ""
    if sample:
        _start(mode, view, fixture)
        return
    try:
        S.pending = Review.prepare(mode, view, _read_input(mode))
    except UploadError:
        view.error = t(
            "audio_invalid" if mode == "drill" or _source() == "Voice note" else "file_invalid"
        )
    except ValidationError:
        view.error = t("invalid")
    except ValueError:
        view.error = t("missing") if mode == "shield" and _source() == "Message" else t("invalid")


def _approve(token: str) -> None:
    """Consume a single approval before handing the reviewed snapshot to the worker."""
    pending: Review | None = S.get("pending")
    if not pending or pending.token != token or "job" in S:
        return
    _dismiss()
    if pending.view is _current_view(pending.mode):
        _start(pending.mode, pending.view, pending.source)


def _translate_warning(view: View, target: TranslationCode) -> None:
    """Use a separate opt-in action so sample clicks never spend translation credits."""
    if "job" not in S and view is _current_view("shield") and view.shield:
        _dismiss()
        _start("shield", view, None, target=target)


def _start(
    mode: Mode,
    view: View,
    value: Input | MediaSample | None,
    *,
    target: TranslationCode | None = None,
) -> None:
    """Run a reviewed input or a built-in example outside the UI thread."""
    try:
        config = Settings().model_copy(update={"mock_tts": S.mock})
    except ValidationError:
        record(Event.SETTINGS)
        view.error = t("check_settings")
        return
    S.budget.configure(config)
    S.working_mode, S.working_view = mode, view
    S.translating = target is not None
    S.progress_label = "translate_warning" if S.translating else PROGRESS[mode]
    with st.spinner(t(S.progress_label), show_time=True):
        S.job = _workers().submit(_worker, S.work, mode, view, config, value, target)
        # Fast previews finish on this rerun. Slower jobs continue while widgets render.
        if wait([S.job], timeout=0.65).done:
            _finish()


def _reset(mode: Mode) -> None:
    _dismiss()
    if mode == "drill":
        S.work.views.pop((mode, S.language, S.scenario, S.get("difficulty", "standard")), None)
    elif mode == "honeypot":
        S.work.views.pop((mode, S.language, S.persona), None)
    else:
        S.pop("qr_check", None)
        for key in list(S.work.views):
            if key[0] == "shield":
                del S.work.views[key]


def _clear() -> None:
    """Forget even inactive languages, uploads and cached model responses."""
    S.work.clear()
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


def _sign_in() -> None:
    """Consume the form values once. Keep only a server-side grant on success."""
    password = S.pop("operator_password", "")
    code = S.pop("operator_code", "")
    S.pop("_operator_session", None)
    try:
        settings = Settings()
        grant = authenticate_operator(
            settings, SessionBudget(settings).counters, password, code, now=time()
        )
    except (ValidationError, LimitReached):
        record(Event.ACCESS_DENIED)
        grant = None
    if grant is not None:
        S["_operator_session"] = grant
    else:
        S["_login_failed"] = True


def _local_metrics(settings: Settings) -> dict[str, int] | None:
    """Render the dedicated operator sign-in only for a configured deployment."""
    grant = S.get("_operator_session")
    if grant is not None:
        metrics = operator_metrics(settings, {}, grant=grant, now=time())
        if metrics is not None:
            st.button(
                "Sign out", key="operator_logout", on_click=S.pop, args=("_operator_session", None)
            )
            return metrics
        S.pop("_operator_session", None)
        st.caption("Sign in again to refresh operator access.")
    with st.form("operator_credentials", clear_on_submit=True):
        st.text_input("Operator password", type="password", key="operator_password", max_chars=128)
        st.text_input(
            "Authenticator code",
            type="password",
            key="operator_code",
            max_chars=6,
            autocomplete="one-time-code",
        )
        st.form_submit_button("Sign in", on_click=_sign_in)
    if S.pop("_login_failed", False):
        st.warning("Sign-in failed. Use a fresh code or wait five minutes and try again.")
    return None


def _organisation_metrics(settings: Settings) -> dict[str, int] | None:
    claims = st.user.to_dict()
    if "is_logged_in" not in claims:
        st.caption("Operator sign-in is unavailable.")
        return None
    if not claims["is_logged_in"]:
        if st.button("Sign in with your organisation", key="operator_login"):
            st.login()
        return None
    if st.button("Sign out", key="operator_logout"):
        st.logout()
        return None
    metrics = operator_metrics(settings, claims, now=time())
    if metrics is None:
        st.warning("Access denied. An authorised account with recent MFA is required.")
    return metrics


def _operations(settings: Settings, budget: SessionBudget) -> None:
    """Keep shared counters behind a fresh server-side MFA decision on every render."""
    if not settings.admin_password_hash:
        S.pop("_operator_session", None)
    if not (settings.admin_subject or settings.admin_password_hash):
        return
    with st.expander("Operator access", key="operations", on_change="rerun") as panel:
        if not panel.open:
            return
        metrics = (
            _local_metrics(settings)
            if settings.admin_password_hash
            else _organisation_metrics(settings)
        )
        if metrics is None:
            return
        try:
            used = budget.counters.spent()
        except LimitReached:
            st.caption(t("storage"))
        else:
            cap = budget.limit
            st.progress(min(1.0, used / cap) if cap else 1.0, text=f"{t('credits')} · {used}/{cap}")
        st.caption("Security events in this process since startup")
        st.json(metrics)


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
        st.toggle(t("mock"), value=settings.mock_tts, key="mock", disabled=busy, on_change=_dismiss)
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
        st.caption(t("clear_notice"))
        _operations(settings, work.budget)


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


def _review(view: View) -> bool:
    """Show only the masked model text or a specific unmasked media disclosure."""
    pending: Review | None = S.get("pending")
    if pending is None or pending.view is not view:
        return False
    with st.container(border=True, key="privacy_review"):
        if isinstance(pending.source, str):
            st.write(t("review_send"))
            st.code(
                pending.preview,
                language=None,
                wrap_lines=True,
                height=200 if len(pending.preview) > 400 else "content",
            )
        else:
            doc = isinstance(pending.source, DocumentRequest)
            st.caption(t("prepared"))
            st.warning(t("doc_notice" if doc else "voice_notice"))
        st.caption(t("clear_notice"))
        allow, cancel = st.columns(2)
        allow.button(
            t("send_once"),
            key="approve_" + pending.token,
            on_click=_approve,
            args=(pending.token,),
            type="primary",
            width="stretch",
            icon=":material/lock:",
        )
        cancel.button(t("cancel"), key="cancel_review", on_click=_dismiss, width="stretch")
    return True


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
    if S.mock:
        st.caption(t("no_speech").format(control=t("mock")))
    elif silent:
        st.caption(t("spoken"))
    else:
        autoplay = S.get("play_once") == mode and not S.get("call_help")
        st.audio(data, format="audio/wav", autoplay=autoplay)


def _senior_choices(busy: bool) -> None:
    """Offer one direct action per medium before showing any input controls."""
    with st.container(key="senior_choices"):
        for column, (source, action) in zip(st.columns(3), SOURCES.items(), strict=True):
            column.button(
                t(action),
                key=action,
                width="stretch",
                disabled=busy,
                on_click=_choose_source,
                args=(source,),
            )
    with st.container(key="choice_help"):
        hear, sample = st.columns(2, gap="small")
        with hear:
            if S.modes == t("shield"):
                prompt = ". ".join(t(action) for action in SOURCES.values())
                listen(S.language, "choices", f"{t('received')} {prompt}.")
        with sample:
            _sample("shield")


def _senior_input(view: View, busy: bool) -> None:
    """Speak only instructions from the selected catalogue, never submitted content."""
    st.button(
        t("change_type"),
        key="change_type",
        icon=":material/arrow_back:",
        on_click=_choose_source,
        args=(None,),
        disabled=busy,
    )
    if S.modes != t("shield") or busy or view.shield:
        return
    if _source() == QR:
        if "qr_check" not in S:
            listen(S.language, "qr_help", t("qr_info"))
        return
    pending: Review | None = S.get("pending")
    if pending and pending.view is view:
        prompt = (
            "review_send"
            if S.senior_source == "Message"
            else ("doc_notice" if S.senior_source == "Image or PDF" else "voice_notice")
        )
        help_text = f"{t(prompt)} {t('send_once')} / {t('cancel')}"
    elif S.senior_source == "Voice note" and S.get("audio_source") == "Record":
        help_text = t("voice_help")
    else:
        prompts = {"Message": "paste", "Image or PDF": "upload_doc", "Voice note": "clip"}
        help_text = f"{t(prompts[S.senior_source])}. {t('analyze')}."
    listen(S.language, "help", help_text)


def _scan_qr(sample: bool = False) -> None:
    """Keep this branch separate from AI jobs and one-time upload permissions."""
    if "job" in S or _source() != QR:
        return
    _reset("shield")
    if sample:
        S.qr_check = EXAMPLE
        return
    file = S.get("document")
    if file is None:
        return
    try:
        with st.spinner(t("preparing")):
            S.qr_check = check_qr(file.name, file.getvalue())
    except UploadError:
        S.work.shield(S.language).error = t("file_invalid")


def _qr_result(result: QRCheck | None, busy: bool) -> None:
    """Show unverified payment direction, without making any part of a QR clickable."""
    if result is None:
        st.html(f"""<div class="empty-result">
            <div class="scan-art" aria-hidden="true"></div>
            <h3>{escape(t("qr"))}</h3><p>{escape(t("qr_intro"))}</p></div>""")
        return
    if result.sample:
        st.badge(t("demo_label"), icon=":material/school:")
    if result.payment is None:
        st.warning(t(result.status))
    else:
        payment = result.payment
        amount = f"₹{payment.amount:,.2f}" if payment.amount else t("qr_unspecified")
        name = f"<bdi>{escape(payment.name)}</bdi>" if payment.name else ""
        st.html(f"""<section class="qr-result">
            <h3>{escape(t("qr_pay"))}</h3><strong>{escape(amount)}</strong>
            <div>{escape(t("qr_payee"))}</div>
            {name}<bdi class="payee-id" dir="ltr">{escape(payment.handle)}</bdi>
            </section>""")
    st.write(t("tip_upi_collect"))
    if S.senior and S.modes == t("shield"):
        listen(S.language, "qr_advice", f"{t(result.status)}. {t('tip_upi_collect')}", advice=True)
    st.button(
        t("qr_practice"),
        key="practice_qr",
        icon=":material/school:",
        width="stretch",
        disabled=busy,
        on_click=_practice,
        args=("upi_collect",),
    )


def _shield(work: Workspace) -> None:
    view = work.shield(S.language)
    busy = "job" in S
    if S.senior and not _source():
        _senior_choices(busy)
        return
    left, right = (
        (st.container(), None)
        if S.senior and not view.shield and _source() != QR
        else st.columns([1.3, 1], gap="small")
    )
    with left, st.container(border=True, key="input_card"):
        if S.senior:
            _senior_input(view, busy)
        else:
            st.segmented_control(
                t("input"),
                [*SOURCES, QR],
                format_func={
                    "Message": t("message"),
                    "Image or PDF": t("document"),
                    "Voice note": t("voice"),
                    QR: t("qr"),
                }.__getitem__,
                default="Message",
                required=True,
                key="source",
                label_visibility="collapsed",
                width="stretch",
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
        if _source() == "Message":
            st.text_area(
                t("suspicious"),
                key="sms",
                height=142,
                max_chars=16000,
                placeholder=t("paste"),
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
            st.caption(t("privacy"))
        elif _source() in ("Image or PDF", QR):
            qr_mode = _source() == QR
            st.caption(t("qr_info" if qr_mode else "upload_privacy"))
            st.file_uploader(
                t("upload_doc"),
                type=list(DOCUMENTS),
                key="document",
                max_upload_size=DOCUMENT_MIB,
                disabled=busy,
                on_change=_reset,
                args=("shield",),
            )
            if S.senior and not qr_mode:
                st.button(
                    t("scan_qr"),
                    key="open_qr",
                    icon=":material/qr_code_scanner:",
                    on_click=_choose_source,
                    args=(QR,),
                    disabled=busy,
                    width="stretch",
                )
        else:
            st.caption(t("upload_privacy"))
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
                    max_upload_size=AUDIO_MIB,
                    on_change=_reset,
                    args=("shield",),
                )
        if _source() == QR:
            scan, sample = st.columns([1.4, 1], gap="small", wrap=False)
            scan.button(
                t("scan_qr"),
                type="primary",
                icon=":material/qr_code_scanner:",
                width="stretch",
                key="scan_qr",
                on_click=_scan_qr,
                disabled=busy or not S.get("document"),
            )
            sample.button(
                t("sample"),
                key="sample_qr",
                icon=":material/bolt:",
                width="stretch",
                on_click=_scan_qr,
                args=(True,),
                disabled=busy,
            )
        elif not _review(view):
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
        if view.error or (view.limit and not view.shield):
            _notice(view)
    if right is None:
        return
    with right, st.container(border=True, key="risk_card"):
        if _source() == QR:
            _qr_result(S.get("qr_check"), busy)
            return
        if view.media_sample is not None:
            media = view.media_sample.source()
            if isinstance(media, DocumentRequest):
                st.badge(f"{t('demo_label')} · {t('document')}", color="blue")
                st.image(media.document, width="stretch")
            elif S.modes == t("shield"):
                st.badge(f"{t('demo_label')} · {t('voice')}", color="blue")
                st.audio(media.audio, format="audio/mpeg")
        result = view.shield
        if not result:
            if S.get("working_view") is view:
                st.caption(t("checking"))
                return
            st.html(f"""<div class="empty-result">
            <div class="inspection" aria-hidden="true"></div>
            <h3>{t("ready")}</h3><p>{t("try")}</p></div>""")
            return
        risk = round(result.risk_score * 100)
        _notice(view)
        if result.review_reason:
            st.html(f'<div class="check-again"><h3>{escape(t("review_needed"))}</h3></div>')
        else:
            tone = "red" if result.risk_score >= 0.70 else "low"
            st.html(f"""<div class="score {tone}">
                <div><small>{t("estimate")}</small><h3>{t(result.category)}</h3></div>
                <strong>{risk}%</strong></div>
                <div class="meter {tone}"><div style="width:{risk}%"></div></div>""")
        st.html(f'<div class="explanation">{escape(result.explanation)}</div>')
        if result.red_flags:
            flags = "".join(f"<li>{escape(flag)}</li>" for flag in result.red_flags)
            st.html(f'<div class="flags"><b>{t("flags")}</b><ul>{flags}</ul></div>')
        with st.expander(t("why_result"), icon=":material/fact_check:"):
            if result.signals:
                labels = "".join(f"<span>{escape(t(key))}</span>" for key in result.signals)
                st.html(
                    f'<b>{escape(t("in_message"))}</b><div class="evidence-list">{labels}</div>'
                )
            st.write(t("estimate_note"))
        if not view.preview:
            _audio("shield", result.audio_bytes, view.silent)
        if S.senior and S.modes == t("shield") and (view.silent or view.preview):
            listen(
                S.language,
                "advice",
                result.explanation
                if result.review_reason or result.category != "safe"
                else t("tip_safe"),
                advice=True,
            )
        st.caption(f"{result.latency_ms:,.0f} ms · {t('fraud')} · 1930 / cybercrime.gov.in")
        if result.category in PRACTICE and not result.review_reason:
            st.button(
                t("practice"),
                key="practice",
                icon=":material/school:",
                width="stretch",
                disabled=busy,
                on_click=_practice,
                args=(PRACTICE[result.category],),
            )
            share_card(view, _translate_warning, busy=busy)
            contribute(view, work.budget.counters, busy=busy)


def _advisories() -> None:
    """Display only bundled public notices. No search, incoming links or model copy."""
    with st.expander(
        t("advisories"), key="advisories", icon=":material/campaign:", on_change="rerun"
    ) as panel:
        if not panel.open:
            return
        st.caption(t("advisory_help"))
        for notice in public_notices():
            with st.container(border=True):
                body, actions = st.columns([2.4, 1], vertical_alignment="center")
                body.caption(f"{notice.publisher} · {notice.published.isoformat()}")
                body.markdown(f"**{t(notice.scenario)}**")
                body.write(t(advice_key(notice.scenario)))
                actions.link_button(
                    f"{t('open_source')} · {notice.publisher}",
                    notice.url,
                    icon=":material/open_in_new:",
                    width="stretch",
                )
                actions.button(
                    t("practice"),
                    key=f"alert_{notice.key}",
                    width="stretch",
                    icon=":material/target:",
                    disabled="job" in S,
                    on_click=_practice,
                    args=(notice.scenario,),
                )


def _retry_last(view: View) -> None:
    """Drop stale audio and approvals. A new answer needs its own consent."""
    session = view.drill
    if (
        "job" in S
        or view is not _current_view("drill")
        or view.sample
        or not session
        or not session.history
        or session.retrying
    ):
        return
    _dismiss()
    session.retry_last()
    view.last_turn = None
    view.error = view.limit = ""


def _drill(work: Workspace) -> None:
    busy = "job" in S
    left, right = st.columns([1.3, 1], gap="small")
    with left, st.container(border=True, key="practice_card"):
        situation, level = st.columns([1.4, 1])
        situation.selectbox(
            t("scenario"),
            list(SCENARIOS),
            format_func=partial(translate, S.language),
            key="scenario",
            disabled=busy,
            on_change=_dismiss,
        )
        level.selectbox(
            t("difficulty"),
            get_args(Difficulty),
            index=1,
            key="difficulty",
            format_func=partial(translate, S.language),
            disabled=busy,
            on_change=_dismiss,
        )
        view = work.training(S.language, S.scenario, S.difficulty)
        session = view.drill
        assert session
        example = t(f"sample_reply_{session.scenario}")
        if session.difficulty == "challenge":
            st.caption(t("challenge_hint"))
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
        if session.retrying:
            st.info(t("retry_hint"))
        elif session.history and session.history[-1].mistakes and not view.sample:
            mistakes = " ".join(t(f"feedback_{item}") for item in session.history[-1].mistakes)
            st.warning(mistakes)
            _bubble(t("coach"), example)
            if S.senior and S.modes == t("drill"):
                listen(S.language, "coach", f"{mistakes} {example}", advice=True)
        if session.difficulty == "guided" and not session.history:
            st.caption(t("guided_hint"))
            _bubble(t("coach"), example)
        if session.history and not (session.retrying or view.sample):
            st.button(
                t("retry_turn"),
                key="retry_turn",
                icon=":material/undo:",
                disabled=busy,
                on_click=_retry_last,
                args=(view,),
            )
        if view.sample:
            st.caption(t("drill_preview"))
        elif session.is_complete:
            st.success(t("complete"))
        elif not _review(view):
            st.caption(t("upload_privacy"))
            st.chat_input(
                t("reply"),
                accept_audio=True,
                accept_file=True,
                file_type=AUDIO,
                max_upload_size=AUDIO_MIB,
                max_chars=4000,
                key="learner",
                disabled=busy,
                on_submit=_submit,
                args=("drill",),
            )
        _notice(view)
        new, sample = st.columns(2)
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
            _sample("drill", disabled=bool(session.history) or session.retrying)
    with right, st.container(border=True, key="training_results"):
        if view.sample:
            st.badge(t("demo_label"), color="blue")
        st.subheader(t("score"), anchor=False)
        st.progress(
            session.turn_count / session.turn_limit,
            text=t("turn").format(n=session.turn_count, max=session.turn_limit),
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
    left, right = st.columns([1.3, 1], gap="small")
    with left, st.container(border=True, key="counter_card"):
        st.selectbox(
            t("persona"),
            list(get_args(PersonaId)),
            format_func=partial(translate, S.language),
            key="persona",
            disabled=busy,
            on_change=_dismiss,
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
        elif not _review(view):
            st.caption(t("privacy"))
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
    st.set_page_config(
        page_title="Kavach AI",
        page_icon=":material/shield:",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.html(stylesheet())
    try:
        settings = Settings()
    except ValidationError:
        record(Event.SETTINGS)
        _emergency_help()
        st.error(t("check_settings"))
        return
    if "budget" not in S:
        S.budget = SessionBudget(settings)
    elif "job" not in S:
        S.budget.configure(settings)
    if "work" not in S:
        S.work = Workspace(settings, S.budget)
    _masthead()
    _emergency_help()
    if "contact_epoch" in S:
        trusted_contacts(S.language, visible=S.contacts_open, epoch=S.contact_epoch)
    _sidebar(S.work, settings)
    if S.senior:
        st.html('<div class="senior-mode" aria-hidden="true"></div>')
    if "job" in S:
        st.status(t(S.progress_label), state="running")
    _intro()
    shield, drill, counter = st.tabs(tabs(S.language), key="modes", on_change=_dismiss)
    with shield:
        _shield(S.work)
        _advisories()
        if not S.senior or S.work.shield(S.language).shield:
            dashboard(S.language, S.budget.counters)
        accuracy_dashboard(S.language)
    with drill:
        _drill(S.work)
    with counter:
        _honeypot(S.work)
    S.pop("play_once", None)


if __name__ == "__main__":
    main()
