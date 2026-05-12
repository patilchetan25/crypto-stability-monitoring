"""
Streamlit dashboard for Stablecoin Risk Monitoring & PoR demo.
Run from project root:
    streamlit run app/app.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_autorefresh import st_autorefresh

# Ensure src/ is importable when running via `streamlit run app/app.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config
from src.ai_agent.generator import generate_summary
from src.por.collector import start_por_collector_once
from src.por.historical_storage import history as por_history
from src.por.historical_storage import latest_by_coin as por_latest_by_coin
from src.por.framework import build_coin_risk_assessments
from src.scheduler import start_collector_once
from src.storage import clear_history, fetch_history
from src.metrics import compute_metrics
from src.risk_engine import score_dataframe


def latest_per_asset(df: pd.DataFrame, time_col: str = "fetched_at") -> pd.DataFrame:
    return (
        df.sort_values(time_col)
        .groupby("coin", as_index=False)
        .tail(1)
        .reset_index(drop=True)
    )


def section_header(title: str):
    st.markdown(f"### {title}")


def format_ts(ts: pd.Series) -> pd.Series:
    """Format timestamps nicely in local time (America/New_York)."""
    return (
        pd.to_datetime(ts, utc=True, errors="coerce")
        .dt.tz_convert("America/New_York")
        .dt.strftime("%b %d, %I:%M %p")
    )


def filter_history_window(df: pd.DataFrame, window_label: str) -> pd.DataFrame:
    if df.empty or window_label == "All":
        return df
    now = pd.Timestamp.now(tz="UTC")
    mapping = {"1m": 1, "5m": 5, "15m": 15, "1h": 60}
    mins = mapping.get(window_label)
    if mins is None:
        return df
    cutoff = now - pd.Timedelta(minutes=mins)
    return df[df["fetched_at"] >= cutoff]


def apply_chart_theme(fig, y_title: str):
    # Only line/scatter-like traces support `line.shape`; bar traces do not.
    fig.update_traces(line={"width": 2.2, "shape": "spline"}, selector={"type": "scatter"})
    fig.update_traces(line={"width": 2.2, "shape": "spline"}, selector={"type": "scattergl"})
    fig.update_layout(
        yaxis_title=y_title,
        template="plotly_dark",
        legend_title_text="Coin",
        margin={"l": 20, "r": 20, "t": 50, "b": 30},
        hovermode="x unified",
    )


def format_risk_value(value) -> str:
    """Safe formatter for risk_score values shown in metric cards."""
    if value is None or pd.isna(value):
        return "LOW CONFIDENCE"
    if isinstance(value, str):
        return value.upper()
    if isinstance(value, (int, float)):
        return f"{value:.2f}" if isinstance(value, float) else str(value)
    return str(value)


def format_risk_help(value) -> Optional[str]:
    """Safe formatter for metric help text. Streamlit expects str or None."""
    if value is None or pd.isna(value):
        return "ESTIMATED RISK (partial dataset)"
    text = str(value).strip()
    return text if text else "ESTIMATED RISK (partial dataset)"


def enforce_latest_risk_schema(df: pd.DataFrame) -> pd.DataFrame:
    """
    Ensure UI-required columns always exist to prevent KeyError at render time.
    """
    out = df.copy() if df is not None else pd.DataFrame()
    defaults = {
        "coin": "unknown",
        "risk_score": "LOW CONFIDENCE",
        "risk_reasons": "ESTIMATED RISK (partial dataset)",
        # Accept either risk_reasons or risk_reason from upstream and normalize.
        "risk_reason": "ESTIMATED RISK (partial dataset)",
        "reserve_status": "UNKNOWN",
        "fetched_at": pd.Timestamp.now(tz="UTC"),
    }
    for col, default in defaults.items():
        if col not in out.columns:
            out[col] = default

    # Normalize to one canonical reason column used by UI.
    out["risk_reasons"] = out["risk_reasons"].fillna(out["risk_reason"]).fillna("ESTIMATED RISK (partial dataset)")
    out["risk_score"] = out["risk_score"].fillna("LOW CONFIDENCE")
    out["reserve_status"] = out["reserve_status"].fillna("UNKNOWN")
    out["coin"] = out["coin"].fillna("unknown").astype(str)
    return out


def validate_por_history(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    alerts = []
    if df is None or df.empty:
        return pd.DataFrame(), alerts
    out = df.copy()
    for col, default in [("event_id", "UNKNOWN_EVENT"), ("event_label", "RESERVE_UPDATE")]:
        if col not in out.columns:
            out[col] = default
    out["verified_timestamp"] = pd.to_datetime(out["verified_timestamp"], utc=True, errors="coerce")
    out = out.dropna(subset=["coin", "verified_timestamp", "snapshot_id"]).sort_values(["coin", "verified_timestamp"])

    dup_sid = out.duplicated(subset=["coin", "snapshot_id"], keep=False)
    if dup_sid.any():
        alerts.append("Duplicate snapshot_id per coin detected in PoR history.")
        out = out.drop_duplicates(subset=["coin", "snapshot_id"], keep="last")

    dup_ts = out.duplicated(subset=["coin", "verified_timestamp"], keep=False)
    if dup_ts.any():
        alerts.append("Duplicate verified_timestamp per coin detected.")
        out = out.drop_duplicates(subset=["coin", "verified_timestamp"], keep="last")

    # Strict increasing check per coin
    bad_order = False
    for _, g in out.groupby("coin"):
        diffs = g["verified_timestamp"].diff().dropna()
        if (diffs <= pd.Timedelta(0)).any():
            bad_order = True
            break
    if bad_order:
        alerts.append("Non-monotonic timestamp ordering detected in PoR events.")
        out = out.sort_values(["coin", "verified_timestamp"])
    return out, alerts


def main():
    st.set_page_config(
        page_title="Stablecoin Risk & PoR",
        layout="wide",
    )
    st.title("Stablecoin Risk Monitoring, Proof-of-Reserves & AI Summary")
    st.caption("USDT · USDC · DAI — Monitoring peg stability, liquidity signals, PoR demo, and AI risk notes.")

    # start collectors once
    start_collector_once()
    start_por_collector_once()

    # auto-refresh
    auto_refresh = st.sidebar.checkbox("Auto-refresh", value=True)
    st.sidebar.write(f"Refresh every {config.UI_REFRESH_MS/1000:.1f}s")
    if auto_refresh:
        st_autorefresh(interval=config.UI_REFRESH_MS, key="auto_refresh")
    window_label = st.sidebar.selectbox("Chart Window", ["1m", "5m", "15m", "1h", "All"], index=1)

    history = fetch_history()
    history["fetched_at"] = pd.to_datetime(history["fetched_at"], utc=True, errors="coerce")
    history = history.dropna(subset=["fetched_at", "price"]).sort_values(["coin", "fetched_at"])
    history = history.drop_duplicates(subset=["coin", "fetched_at"], keep="last")
    history_view = filter_history_window(history, window_label)
    metrics_df = compute_metrics(history_view)
    risk_df = score_dataframe(metrics_df)

    st.divider()
    col_time, col_clear = st.columns([2, 1])
    with col_time:
        if not history.empty:
            last_ts = history["fetched_at"].max()
            age_seconds = (pd.Timestamp.now(tz="UTC") - last_ts).total_seconds()
            live_status = "Live" if age_seconds <= (config.REFRESH_INTERVAL_SEC * 3) else "Stale"
            st.write(
                f"Market Data Status: **{live_status}**  |  Last updated: **{format_ts(pd.Series([last_ts])).iloc[0]}**"
                f"  |  Source: **CoinGecko**  |  Window: **{window_label}**"
            )
            if live_status == "Stale":
                st.warning("Collector appears stale. Keep app open and confirm internet connectivity.")
        else:
            st.write("Last updated at: n/a | Source: waiting for live data")
    with col_clear:
        if st.button("Clear local history"):
            clear_history()
            st.rerun()

    if metrics_df is None or metrics_df.empty:
        st.warning("No data yet. The live collector runs every 10s; leave the app open to accumulate history.")
        st.stop()

    # Overview metrics
    section_header("Latest Risk Snapshot")
    if risk_df is not None and not risk_df.empty:
        latest_risk = (
            risk_df.sort_values("fetched_at")
            .groupby("coin", as_index=False)
            .tail(1)
            .reset_index(drop=True)
        )
        # Always render all tracked stablecoins
        expected = pd.DataFrame({"coin": ["tether", "usd-coin", "dai"]})
        latest_risk = expected.merge(latest_risk, on="coin", how="left")
        latest_risk = enforce_latest_risk_schema(latest_risk)
        cols = st.columns(len(latest_risk))
        for col, (_, row) in zip(cols, latest_risk.iterrows()):
            col.metric(
                label=f"{row['coin'].upper()}",
                value=format_risk_value(row.get("risk_score")),
                help=format_risk_help(row.get("risk_reasons")),
            )
        st.markdown(
            "\n".join(
                [
                    f"- **{str(row.get('coin', 'n/a')).upper()}** is **{format_risk_value(row.get('risk_score'))}** "
                    f"because {format_risk_help(row.get('risk_reasons')) or 'no reason available'}"
                    for _, row in latest_risk.iterrows()
                ]
            )
        )
    else:
        st.info("Risk scores not available yet. Run `scripts/score_risk.py`.")

    # Charts
    section_header("Price & Peg Deviation")
    col1, col2 = st.columns(2)

    with col1:
        fig_price = px.line(
            metrics_df.sort_values("fetched_at"),
            x="fetched_at",
            y="price",
            color="coin",
            title="Price over time",
            markers=False,
        )
        price_min = float(metrics_df["price"].min())
        price_max = float(metrics_df["price"].max())
        spread = max(price_max - price_min, 0.00005)
        pad = spread * 0.35
        fig_price.update_yaxes(range=[price_min - pad, price_max + pad])
        apply_chart_theme(fig_price, "Price (USD)")
        st.plotly_chart(fig_price, use_container_width=True)

    with col2:
        fig_peg = px.line(
            metrics_df.sort_values("fetched_at"),
            x="fetched_at",
            y="peg_deviation_pct",
            color="coin",
            title="Peg deviation (%)",
            markers=False,
        )
        peg_abs = float(metrics_df["peg_deviation_pct"].abs().max())
        peg_bound = max(peg_abs * 1.2, 0.01)
        fig_peg.update_yaxes(range=[-peg_bound, peg_bound])
        apply_chart_theme(fig_peg, "% from $1")
        st.plotly_chart(fig_peg, use_container_width=True)

    section_header("Rolling Volatility")
    vol_df = metrics_df.dropna(subset=["rolling_vol"])
    if vol_df.empty:
        st.info("Collecting live history for volatility calculation. It will appear automatically after enough samples.")
    else:
        fig_vol = px.line(
            vol_df.sort_values("fetched_at"),
            x="fetched_at",
            y="rolling_vol",
            color="coin",
            title="Rolling volatility (std dev of returns)",
            markers=False,
        )
        apply_chart_theme(fig_vol, "Std dev (returns)")
        st.plotly_chart(fig_vol, use_container_width=True)

    # PoR section
    section_header("Proof-of-Reserves Verification Framework")
    st.caption("PoR Status: Live Simulation with continuous snapshots | Market Data Status: Live")
    enhanced_risk_for_ai = latest_risk.copy() if "latest_risk" in locals() else pd.DataFrame()
    por_latest = por_latest_by_coin()
    por_hist = por_history(limit=300)
    if por_latest is not None and not por_latest.empty:
        por_hist, integrity_alerts = validate_por_history(por_hist)
        st.write("Independent reserve/liability verification per stablecoin with rolling Merkle metadata.")
        por_latest["verified_timestamp"] = pd.to_datetime(por_latest["verified_timestamp"], utc=True, errors="coerce")
        latest_ts = por_latest["verified_timestamp"].max()
        st.write(f"Latest verified timestamp: **{format_ts(pd.Series([latest_ts])).iloc[0]} UTC**")
        for a in integrity_alerts:
            st.warning(a)

        kcols = st.columns(len(por_latest))
        for col, (_, row) in zip(kcols, por_latest.iterrows()):
            coin = str(row.get("coin", "unknown")).upper()
            cov = float(row.get("coverage_ratio", 0) or 0)
            status = str(row.get("coverage_status", "UNKNOWN"))
            sid = str(row.get("snapshot_id", "n/a"))
            root = str(row.get("merkle_root", "n/a"))
            col.metric(f"{coin} Coverage", f"{cov:.4f}", help=f"{status} | Snapshot: {sid} | Root: {root[:22]}...")

        # coverage trend by coin
        if por_hist is not None and not por_hist.empty:
            por_hist["verified_timestamp"] = pd.to_datetime(por_hist["verified_timestamp"], utc=True, errors="coerce")
            fig_cov = px.line(
                por_hist.sort_values("verified_timestamp"),
                x="verified_timestamp",
                y="coverage_ratio",
                color="coin",
                title="Reserve Coverage Ratio Trend",
            )
            fig_cov.add_hline(y=1.00, line_dash="dash", line_color="red")
            fig_cov.add_hline(y=1.02, line_dash="dot", line_color="green")
            apply_chart_theme(fig_cov, "Coverage Ratio")
            st.plotly_chart(fig_cov, use_container_width=True)

        # reserve trend
        if por_hist is not None and not por_hist.empty:
            fig_res = px.line(
                por_hist.sort_values("verified_timestamp"),
                x="verified_timestamp",
                y="total_reserves",
                color="coin",
                title="Total Reserves Trend",
            )
            apply_chart_theme(fig_res, "Reserves")
            st.plotly_chart(fig_res, use_container_width=True)

        # composition + anomalies
        section_header("Reserve Composition & Alerts")
        comp_rows = []
        anomaly_messages = []
        for _, row in por_latest.iterrows():
            coin = str(row.get("coin", "unknown"))
            comp = row.get("reserve_composition_json")
            try:
                comp_dict = json.loads(comp) if isinstance(comp, str) else {}
            except Exception:
                comp_dict = {}
            for asset, amount in comp_dict.items():
                comp_rows.append({"coin": coin, "asset": asset, "amount": amount})
            raw_anom = row.get("anomaly_flags")
            try:
                flags = json.loads(raw_anom) if isinstance(raw_anom, str) else []
            except Exception:
                flags = []
            for f in flags:
                anomaly_messages.append(f"{coin.upper()}: {f}")

        if comp_rows:
            comp_df = pd.DataFrame(comp_rows)
            fig_comp = px.bar(comp_df, x="coin", y="amount", color="asset", barmode="stack", title="Reserve Asset Composition")
            apply_chart_theme(fig_comp, "Amount")
            st.plotly_chart(fig_comp, use_container_width=True)

        if anomaly_messages:
            for msg in anomaly_messages:
                st.warning(msg)
        else:
            st.success("No real-time reserve anomalies detected.")

        # snapshot table
        section_header("Reserve Snapshot History")
        hist_cols = ["event_id", "event_label", "snapshot_id", "coin", "verified_timestamp", "merkle_root", "coverage_ratio", "coverage_status", "risk_score"]
        st.dataframe(por_hist[hist_cols].head(60) if not por_hist.empty else pd.DataFrame())

        # integrated risk for AI using per-coin coverage
        if "latest_risk" in locals() and not latest_risk.empty:
            por_cov = {str(r["coin"]): float(r.get("coverage_ratio", 1.0) or 1.0) for _, r in por_latest.iterrows()}
            por_anom = {}
            for _, r in por_latest.iterrows():
                raw = r.get("anomaly_flags")
                try:
                    por_anom[str(r["coin"])] = json.loads(raw) if isinstance(raw, str) else []
                except Exception:
                    por_anom[str(r["coin"])] = []

            integrated_rows = []
            for _, r in latest_risk.iterrows():
                coin = str(r.get("coin", "unknown"))
                coverage = por_cov.get(coin, 1.0)
                anomalies = por_anom.get(coin, [])
                one = build_coin_risk_assessments(
                    [{"coin": coin, "peg_deviation_pct": r.get("peg_deviation_pct", 0), "rolling_vol": r.get("rolling_vol", 0)}],
                    coverage,
                    anomalies,
                )[0]
                integrated_rows.append(one)
            por_assess_df = pd.DataFrame(integrated_rows)
            section_header("Integrated Risk View")
            st.dataframe(por_assess_df)
            enhanced_risk_for_ai = por_assess_df
    else:
        st.info("PoR snapshots are initializing. Keep app running for live reserve ingestion.")

    # AI summary
    section_header("AI Risk Summary")
    if enhanced_risk_for_ai is not None and not enhanced_risk_for_ai.empty:
        summary_text = generate_summary(enhanced_risk_for_ai)
        st.write(summary_text)
    else:
        st.info("Risk data not available; cannot generate summary.")


if __name__ == "__main__":
    main()
