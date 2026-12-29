"""Explore the bundled Shield test set without invoking a model or reading user sessions."""

from collections import Counter
from collections.abc import Sequence
from functools import partial
from html import escape
from typing import get_args

import streamlit as st

from app.evaluate import CASES, OUTCOMES, Case, Report, export_cases, published_report
from app.i18n import translate
from app.languages import CODES, MIXES, Language, display_name
from app.models.schemas import ScamCategory

_PAGE_SIZE = 6
_LABELS: tuple[ScamCategory, ...] = get_args(ScamCategory)


def _move(page: int = 0) -> None:
    st.session_state.case_page = page


def _metrics(rows: Sequence[tuple[str, str | int]]) -> None:
    cells = "".join(
        f"<div><dt>{escape(title)}</dt><dd>{escape(str(value))}</dd></div>" for title, value in rows
    )
    st.html(f'<dl class="bench-metrics">{cells}</dl>')


def _results(language: Language, cases: list[Case], report: Report) -> None:
    """Compute rates over actual decisions. Never silently treat a review as a success."""
    t = partial(translate, language)
    counts = report.breakdown(cases)
    decided = len(cases) - counts["review"] - counts["error"]
    rate = f"{counts['correct'] / decided:.1%}" if decided else "—"
    st.caption(f"Shield · {report.completed_at.date().isoformat()}")
    _metrics(
        [
            (t("bench_accuracy"), rate),
            (t("bench_decided"), f"{decided} / {len(cases)}"),
            *((t("error" if key == "error" else "bench_" + key), counts[key]) for key in OUTCOMES),
        ]
    )


def _examples(language: Language, cases: list[Case], report: Report | None) -> None:
    t = partial(translate, language)
    pages = (len(cases) + _PAGE_SIZE - 1) // _PAGE_SIZE
    page = min(st.session_state.get("case_page", 0), pages - 1)
    rows = []
    for case in cases[page * _PAGE_SIZE : (page + 1) * _PAGE_SIZE]:
        tag = "bench_safe" if case.expected == "safe" else case.expected
        result = ""
        if report:
            status = report.cases[case.name]
            result = " · " + t("error" if status == "error" else "bench_" + status)
        rows.append(
            f'<article class="bench-row"><header><b>{escape(t(tag))}</b>'
            f"<small>{escape(display_name(case.language) + result)}</small></header>"
            f'<p lang="{CODES[case.language]}">{escape(case.text)}</p></article>'
        )
    st.html('<section class="bench-cases">' + "".join(rows) + "</section>")
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.button(
            t("bench_prev"),
            key="case_prev",
            disabled=page == 0,
            icon=":material/chevron_left:",
            on_click=_move,
            args=(page - 1,),
        )
        st.caption(f"{page + 1} / {pages}")
        st.button(
            t("bench_next"),
            key="case_next",
            disabled=page + 1 == pages,
            icon=":material/chevron_right:",
            icon_position="right",
            on_click=_move,
            args=(page + 1,),
        )
        st.download_button(
            t("bench_export"),
            export_cases(cases, report),
            file_name="kavach-shield-cases.csv",
            mime="text/csv",
            key="case_download",
            icon=":material/download:",
            on_click="ignore",
        )


def accuracy_dashboard(language: Language) -> None:
    """Browse labelled examples and display metrics only for a matching report."""
    t = partial(translate, language)
    with st.expander(
        t("bench"), icon=":material/fact_check:", key="accuracy", on_change="rerun"
    ) as panel:
        if not panel.open:
            return
        report = published_report()
        if report is None:
            st.caption(t("bench_offline"))
        left, right = st.columns(2)
        lang = left.selectbox(
            t("language"),
            (None, *CODES),
            key="case_language",
            on_change=_move,
            format_func=lambda value: display_name(value) if value else t("bench_any"),
        )
        label = right.selectbox(
            t("bench_label"),
            (None, *_LABELS),
            key="case_label",
            on_change=_move,
            format_func=lambda value: t("bench_safe" if value == "safe" else value or "bench_any"),
        )
        selected = [
            c
            for c in CASES
            if (lang is None or lang == c.language) and (label is None or label == c.expected)
        ]
        if not selected:
            st.info(t("none"))
            return
        counts = Counter(c.expected for c in selected)
        _metrics(
            [
                (t("bench_total"), len(selected)),
                (t("bench_scam"), len(selected) - counts["safe"]),
                (t("bench_safe"), counts["safe"]),
                (t("bench_languages"), len({c.language for c in selected})),
            ]
        )
        if report:
            _results(language, selected, report)
        # Show both scams and safe examples on the first page of each language.
        native = MIXES.get(language, language)
        ordered = sorted(selected, key=lambda c: (c.language != native, c.language, c.name[-2:]))
        _examples(language, ordered, report)
