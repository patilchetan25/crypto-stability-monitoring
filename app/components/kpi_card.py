"""
Per-coin KPI card: risk score as the headline, with peg, coverage and
liquidity as smaller supporting figures.
"""

from __future__ import annotations

import streamlit as st

from components.format import LEVEL_BADGE, fmt_pct, fmt_ratio

SUB_KPI_HELP = {
    "Peg": "Median price across sources vs $1",
    "Coverage": "Reserves / liabilities",
    "Coverage (sim)": "Simulated reserves; shown for context, not used in the score",
    "Liquidity": "24h volume / market cap",
}


def _sub_kpis(items: list[tuple[str, str]]) -> None:
    cells = "".join(
        f'<div title="{SUB_KPI_HELP.get(label, "")}" style="flex:1;min-width:0">'
        f'<div style="font-size:0.8rem;opacity:0.65">{label}</div>'
        f'<div style="font-size:1.15rem;font-weight:600;white-space:nowrap">{value}</div></div>'
        for label, value in items
    )
    st.markdown(f'<div style="display:flex;gap:1rem">{cells}</div>', unsafe_allow_html=True)


def kpi_card(card: dict) -> None:
    """card keys: symbol, score, level, confidence, delta_24h, score_spark, peg_pct, coverage, coverage_mock, liquidity, reasons."""
    with st.container(border=True):
        head = st.container(horizontal=True, vertical_alignment="center")
        head.markdown(f"#### {card['symbol']}")
        if card.get("level"):
            head.badge(f"{card['level']} RISK", color=LEVEL_BADGE[card["level"]])
        if card.get("confidence") == "LOW":
            head.badge("low confidence", color="gray", help="Some inputs are missing; see reasons below.")

        if card.get("score") is None:
            st.info("Waiting for first score…")
            return
        delta = card.get("delta_24h")
        st.metric(
            "Risk score (0–100)",
            f"{card['score']:.0f}",
            delta=None if delta is None else f"{delta:+.0f} vs 24h",
            delta_color="inverse",
            chart_data=card.get("score_spark") or None,
            chart_type="area",
            help="Weighted composite of peg, reserve coverage, volatility, liquidity and source divergence. See Methodology.",
        )
        liq = card.get("liquidity")
        _sub_kpis(
            [
                ("Peg", fmt_pct(card.get("peg_pct"))),
                ("Coverage (sim)" if card.get("coverage_mock") else "Coverage", fmt_ratio(card.get("coverage"))),
                ("Liquidity", "–" if liq is None else f"{liq:.1%}"),
            ]
        )
        if card.get("reasons"):
            st.caption(" · ".join(card["reasons"]))
