"""Optional regional statistics and family cards built from fixed, translated copy."""

from collections import Counter
from collections.abc import Callable
from functools import partial
from html import escape
from pathlib import Path

import streamlit as st
from streamlit.components.v2 import component

from app.core.usage import CATEGORIES, REGIONS, Counters, Counts, LimitReached
from app.family import FAMILY_LANGUAGES
from app.family import PRACTICE as PRACTICE
from app.family import Warning as Warning
from app.i18n import translate
from app.languages import VOICES, Language, TranslationCode
from app.ui_session import View

_BUTTON = """button {font: inherit; font-size:1rem; font-weight:600; cursor:pointer; width:100%;
padding:.72rem; border-radius:2rem; color:#252b50; background:#eef1fb; border:1px solid #ccd4f0}
button:hover {background:#e3e8fa}
button:focus-visible {outline:3px solid #d75522;outline-offset:-4px}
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


def share_card(view: View, start: Callable[[View, TranslationCode], None], *, busy: bool) -> None:
    """Preview exactly what the recipient will see and require a deliberate translation."""
    assert view.shield
    t = partial(translate, view.language)
    source = VOICES[view.language]
    # A slow translation rerenders the tabs when the background job finishes.
    # Keep the reader's open/closed choice across both reruns.
    with st.expander(t("share"), icon=":material/share:", key="family_card", on_change="rerun"):
        options = list(FAMILY_LANGUAGES)
        target = st.selectbox(
            t("family_language"),
            options,
            index=options.index(source),
            format_func=FAMILY_LANGUAGES.__getitem__,
            key=f"family_target_{source}",
            on_change=view.clear_translation,
            disabled=busy,
        )
        result = view.translation
        if result and result.target_language_code != target:
            result = None
        if target != source:
            st.caption(t("translate_notice"))
            if result is None:
                st.button(
                    t("translate_warning"),
                    icon=":material/translate:",
                    key="translate_warning",
                    on_click=start,
                    args=(view, target),
                    width="stretch",
                    disabled=busy,
                )
                if view.translation_error:
                    st.warning(t(view.translation_error))
        warning = Warning(view.shield.category, view.language, result)
        labels = warning.labels
        language = FAMILY_LANGUAGES[result.target_language_code if result else source]
        st.caption(f"{language} · Sarvam Translate" if result else language)
        st.html(f'<div class="family-warning">{escape(warning.message)}</div>')
        st.caption(t("review"))
        st.link_button(t("whatsapp"), warning.whatsapp, icon=":material/chat:", width="stretch")
        _card(
            key="save_warning",
            data={
                "title": labels[warning.category],
                "tip": warning.tip,
                "family": labels["share"],
                "report": labels["fraud"],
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
