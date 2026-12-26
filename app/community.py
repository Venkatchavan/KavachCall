"""Optional regional statistics and family cards built from fixed, translated copy."""

from collections import Counter
from dataclasses import dataclass
from functools import partial
from html import escape
from pathlib import Path
from urllib.parse import urlencode

import streamlit as st
from streamlit.components.v2 import component

from app.core.usage import CATEGORIES, REGIONS, Counters, Counts, LimitReached
from app.i18n import translate
from app.languages import VOICES, Language
from app.models.schemas import ScamCategory
from app.prompts.scenarios import ScenarioId
from app.ui_session import View

PRACTICE: dict[ScamCategory, ScenarioId] = {
    "digital_arrest": "digital_arrest",
    "upi_collect": "upi_collect",
    "kyc_phishing": "kyc_urgent",
    "job_scam": "job_scam",
}

_BUTTON = """button {font: inherit; font-size:1rem; font-weight:600; cursor:pointer; width:100%;
padding:.72rem; border-radius:.7rem; color:#085748; background:#e3f6ec; border:1px solid #a7d8c6}
button:hover {background:#d3efdf}
button:focus-visible {outline:3px solid #227e6e;outline-offset:-4px}
span {display:block;line-height:1.6}"""
_card = component(
    "kavach_warning",
    html='<button type="button"></button>',
    css=_BUTTON,
    js=Path(__file__).with_name("card.js").read_text(encoding="utf-8"),
)
_listen = component(
    "kavach_listen",
    html='<button type="button"></button><span role="status"></span>',
    css=_BUTTON + "button {font-size:1.15rem;min-height:54px}",
    js=Path(__file__).with_name("listen.js").read_text(encoding="utf-8"),
)


def listen(language: Language, key: str, prompt: str, *, advice: bool = False) -> None:
    """Offer user-initiated device playback of instructions or a stock warning."""
    t = partial(translate, language)
    _listen(
        key=f"listen_{key}",
        data={
            "text": prompt,
            "lang": VOICES[language],
            "listen": t("listen_tip" if advice else "listen"),
            "stop": t("stop"),
            "unavailable": t("unavailable"),
        },
    )


@dataclass(frozen=True)
class Warning:
    """Only a fixed category and language can enter an outbound link or image."""

    category: ScamCategory
    language: Language

    def __post_init__(self) -> None:
        if self.category not in PRACTICE:
            raise ValueError("No warning card for this category")

    @property
    def message(self) -> str:
        """Build an inspectable message without the underlying evidence."""
        t = partial(translate, self.language)
        return (
            f"Kavach AI · {t(self.category)}\n\n{t('tip_' + self.category)}\n\n"
            f"{t('fraud')} · 1930 · cybercrime.gov.in"
        )

    @property
    def whatsapp(self) -> str:
        """Open a draft without choosing a recipient or sending anything."""
        return "https://wa.me/?" + urlencode({"text": self.message})


def share_card(warning: Warning) -> None:
    """Show the exact public advice before offering any sharing action."""
    t = partial(translate, warning.language)
    with st.expander(t("share"), icon=":material/share:"):
        st.html(f'<div class="family-warning">{escape(warning.message)}</div>')
        st.caption(t("review"))
        st.link_button(t("whatsapp"), warning.whatsapp, icon=":material/chat:", width="stretch")
        _card(
            key="save_warning",
            data={
                "title": t(warning.category),
                "tip": t("tip_" + warning.category),
                "family": t("share"),
                "report": t("fraud"),
                "save": t("png") + " · PNG",
            },
        )


def contribute(view: View, counters: Counters, *, busy: bool) -> None:
    """Require a deliberate button press on an eligible live result."""
    if not view.can_contribute or not view.shield or view.sample or view.preview:
        return
    t = partial(translate, view.language)
    if view.contributed:
        st.caption(t("added"))
        return
    with st.expander(t("contribute"), icon=":material/bar_chart:"):
        st.caption(t("consent"))
        region = st.selectbox(
            t("region"),
            REGIONS,
            index=None,
            placeholder=t("select"),
            format_func=t,
            key="contribute_region",
            disabled=busy,
        )
        if st.button(
            t("contribute"), key="contribute", disabled=busy or not region, width="stretch"
        ):
            try:
                if region is None:
                    return
                counters.record(region, view.shield.category)
            except LimitReached:
                st.error(t("storage"))
            else:
                view.contributed = True
                st.rerun()


def demo_counts() -> Counts:
    """Illustrative values never enter the live store."""
    series = (
        (14, 24, 17, 8),
        (9, 32, 23, 15),
        (11, 18, 21, 6),
        (15, 29, 13, 11),
        (7, 14, 12, 9),
        (5, 8, 11, 4),
    )
    return Counter(
        {
            (region, category): n
            for region, row in zip(REGIONS, series, strict=True)
            for category, n in zip(CATEGORIES, row, strict=True)
        }
    )


def _bars(title: str, counts: Counter[str], language: Language) -> None:
    """Accessible labelled bars include counts even with CSS disabled."""
    high = max(counts.values())
    rows = "".join(
        f'<div class="trend-row"><div>{escape(translate(language, name))} <b>{value}</b></div>'
        f'<div class="meter"><div style="width:{100 * value / high:.2f}%"></div></div></div>'
        for name, value in counts.most_common()
    )
    st.html(f'<section class="trend"><h3>{title}</h3>{rows}</section>')


def dashboard(language: Language, counters: Counters) -> None:
    """Display voluntary broad-region counts separately from fictional sample data."""
    t = partial(translate, language)
    with st.expander(
        t("regional"), icon=":material/monitoring:", key="trends", on_change="rerun"
    ) as panel:
        if not panel.open:
            return
        region = st.selectbox(t("region"), ("all", *REGIONS), format_func=t, key="filter_region")
        demo = st.toggle(t("demo"), key="demo_trends")
        if demo:
            data = demo_counts()
            st.warning(t("demo_tag"))
        else:
            st.caption(t("community"))
            try:
                data = counters.regional()
            except LimitReached:
                st.error(t("storage"))
                return
        types: Counter[str] = Counter()
        regions: Counter[str] = Counter()
        for (area, category), count in data.items():
            if region == "all" or region == area:
                types[category] += count
                regions[area] += count
        if not types:
            st.info(t("empty"))
            return
        left, right = st.columns(2)
        left.metric(t("total"), types.total())
        right.metric(t("common"), t(types.most_common(1)[0][0]))
        with left:
            _bars(t("category"), types, language)
        with right:
            _bars(t("region"), regions, language)
