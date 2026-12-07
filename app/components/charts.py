"""
Plotly figures. Each builder returns (insight_title, figure) so chart titles
state the finding rather than the metric name.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from components.format import ALERT, COIN_COLORS, GREY, OK, WARN, fmt_pct

LAYOUT = dict(margin=dict(l=8, r=8, t=8, b=8), height=300, legend=dict(orientation="h", y=-0.2), hovermode="x unified")
BUCKET_LABELS = {"us_treasury_bills": "US Treasury bills"}
FACTOR_COLORS = {"peg": "#4477AA", "coverage": "#228833", "volatility": "#AA3377", "liquidity": "#66CCEE", "anomaly": GREY}


def peg_trend(peg: pd.DataFrame, peg_med: float = 0.2, peg_high: float = 0.5) -> tuple[str, go.Figure]:
    """peg: DataFrame[time, symbol, peg_pct]."""
    fig = go.Figure()
    if peg.empty:
        return "No price history yet", fig
    lo, hi = peg["peg_pct"].min(), peg["peg_pct"].max()
    span = max(abs(lo), abs(hi), peg_high) * 1.15
    # Shaded tolerance bands: amber beyond ±peg_med, red beyond ±peg_high.
    for y0, y1, color in ((peg_med, peg_high, WARN), (-peg_high, -peg_med, WARN), (peg_high, span, ALERT), (-span, -peg_high, ALERT)):
        fig.add_hrect(y0=y0, y1=y1, fillcolor=color, opacity=0.08, line_width=0)
    fig.add_hline(y=0, line_color=GREY, line_width=1)
    for symbol, g in peg.groupby("symbol"):
        fig.add_trace(go.Scatter(x=g["time"], y=g["peg_pct"], name=symbol, mode="lines", line=dict(color=COIN_COLORS.get(symbol), width=2)))
    fig.update_layout(**LAYOUT, yaxis=dict(title="deviation from $1 (%)", range=[-span, span], ticksuffix="%"))

    worst = peg.loc[peg["peg_pct"].abs().idxmax()]
    if abs(worst["peg_pct"]) < peg_med:
        title = f"All pegs held within ±{max(abs(lo), abs(hi)):.2f}%"
    else:
        title = f"{worst['symbol']} peaked at {fmt_pct(worst['peg_pct'])} from $1"
    return title, fig


def risk_breakdown(scores: pd.DataFrame) -> tuple[str, go.Figure]:
    """scores: latest score rows with symbol, score, factors (dict of contributions)."""
    fig = go.Figure()
    if scores.empty:
        return "No risk scores yet", fig
    rows = scores.sort_values("score")
    factors = list(FACTOR_COLORS)
    for f in factors:
        fig.add_trace(
            go.Bar(
                y=rows["symbol"],
                x=[r.get(f, 0) for r in rows["factors"]],
                name=f,
                orientation="h",
                marker_color=FACTOR_COLORS[f],
                hovertemplate=f"{f}: %{{x:.1f}} pts<extra></extra>",
            )
        )
    fig.update_layout(**{**LAYOUT, "hovermode": "y unified"}, barmode="stack", xaxis=dict(title="risk points (0–100)", range=[0, 100]))

    top = rows.iloc[-1]
    contrib = top["factors"] or {}
    if not contrib or top["score"] < 1:
        return "Risk scores near zero across the board", fig
    driver = max(contrib, key=contrib.get)
    share = contrib[driver] / max(sum(contrib.values()), 1e-9)
    return f"{top['symbol']} risk driven mostly by {driver} ({share:.0%})", fig


def coverage_trend(reserves: pd.DataFrame, healthy: float = 1.02) -> tuple[str, go.Figure]:
    """reserves: DataFrame[ingested_at, coverage_ratio, is_mock] for one coin."""
    fig = go.Figure()
    if reserves.empty:
        return "No reserve snapshots yet", fig
    fig.add_hline(y=1.0, line_color=ALERT, line_dash="dash", annotation_text="1.00× fully backed")
    fig.add_hline(y=healthy, line_color=OK, line_dash="dot", annotation_text=f"{healthy:.2f}× healthy buffer")
    fig.add_trace(
        go.Scatter(
            x=reserves["ingested_at"], y=reserves["coverage_ratio"], mode="lines", line=dict(color="#4477AA", width=2), name="coverage"
        )
    )
    lo = min(reserves["coverage_ratio"].min(), 0.99)
    hi = max(reserves["coverage_ratio"].max(), healthy) * 1.01
    fig.update_layout(**LAYOUT, yaxis=dict(title="reserves / liabilities", range=[lo, hi], ticksuffix="×"), showlegend=False)
    last = reserves.iloc[-1]["coverage_ratio"]
    verdict = "above healthy buffer" if last >= healthy else ("thin buffer" if last >= 1 else "UNDER-COLLATERALIZED")
    return f"Coverage at {last:.3f}× — {verdict}", fig


def composition(comp: dict[str, float]) -> tuple[str, go.Figure]:
    fig = go.Figure()
    if not comp:
        return "No composition data", fig
    items = sorted(((_bucket_label(k), v) for k, v in comp.items()), key=lambda kv: kv[1])
    total = sum(v for _, v in items) or 1
    fig.add_trace(
        go.Bar(
            y=[k for k, _ in items],
            x=[v / total * 100 for _, v in items],
            orientation="h",
            marker_color=[GREY] * (len(items) - 1) + ["#4477AA"],
            text=[f"{v / total:.0%}" for _, v in items],
            textposition="auto",
            hovertemplate="%{y}: %{x:.1f}%<extra></extra>",
        )
    )
    fig.update_layout(**{**LAYOUT, "hovermode": "closest"}, xaxis=dict(title="share of reserves", ticksuffix="%"), showlegend=False)
    top_name, top_val = items[-1]
    return f"{top_name} make up {top_val / total:.0%} of reserves", fig


def _bucket_label(key: str) -> str:
    label = BUCKET_LABELS.get(key, key.replace("_", " "))
    return label[0].upper() + label[1:]
