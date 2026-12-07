"""
Stablecoin Risk Monitor dashboard.

    streamlit run app/app.py

Answers one question: is any tracked stablecoin at risk of depegging or being
under-reserved right now?
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

# Ensure src/ is importable when running via `streamlit run app/app.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import data  # noqa: E402
from components import charts  # noqa: E402
from components.format import fmt_age, fmt_ratio, fmt_usd  # noqa: E402
from components.kpi_card import kpi_card  # noqa: E402
from src import settings  # noqa: E402
from src.por.merkle import hash_leaf, proof_for, verify_proof  # noqa: E402

st.set_page_config(page_title="Stablecoin Risk Monitor", page_icon="🛡️", layout="wide")

SOURCE_LABELS = {
    "coingecko": "CoinGecko",
    "defillama": "DefiLlama",
    "chainlink": "Chainlink",
    "defillama_supply": "DefiLlama supply",
}


# ---------------------------------------------------------------- header + filters
top = st.container(horizontal=True, vertical_alignment="bottom")
top.title("Stablecoin Risk Monitor", anchor=False)
coin_symbol = top.segmented_control("Coin", list(settings.SYMBOLS.values()), default="USDT", required=True, key="coin")
range_key = top.segmented_control("Range", list(data.RANGES), default="24h", required=True, key="range")
coin = {v: k for k, v in settings.SYMBOLS.items()}[coin_symbol]


def build_cards(scores: pd.DataFrame, peg: pd.DataFrame, reserves: pd.DataFrame, ticks: pd.DataFrame) -> list[dict]:
    ago = data.score_24h_ago()
    history = data.score_history(range_key)
    cards = []
    for c in settings.COINS:
        s = scores[scores["coin"] == c.id]
        r = reserves[reserves["coin"] == c.id]
        p = peg[peg["coin"] == c.id]
        primary = ticks[(ticks["coin"] == c.id) & (ticks["source"] == "coingecko")] if not ticks.empty else ticks
        card = {"symbol": c.symbol, "score": None}
        if not s.empty:
            row = s.iloc[0]
            card.update(
                score=row["score"],
                level=row["level"],
                confidence=row["confidence"],
                reasons=row["reasons"],
                delta_24h=None if ago.get(c.id) is None else row["score"] - ago[c.id],
                score_spark=history.get(c.id, []),
            )
        if not p.empty:
            card["peg_pct"] = p["peg_pct"].iloc[-1]
        if not r.empty:
            card.update(coverage=r.iloc[0]["coverage_ratio"], coverage_mock=bool(r.iloc[0]["is_mock"]))
        if not primary.empty and primary.iloc[0]["market_cap"]:
            card["liquidity"] = primary.iloc[0]["volume_24h"] / primary.iloc[0]["market_cap"]
        cards.append(card)
    return cards


def status_banner(scores: pd.DataFrame, last: datetime | None) -> None:
    if last is None:
        st.info("No data collected yet. Run `python -m src.worker --once`, or wait for the first collection cycle.")
        return
    if datetime.now(UTC) - last > timedelta(minutes=settings.STALE_AFTER_MIN):
        st.warning(f"Data is stale: last successful update {fmt_age(last)}. The collector may be down.", icon="⏱️")
    if scores.empty:
        return
    high = scores[scores["level"] == "HIGH"]["symbol"].tolist()
    med = scores[scores["level"] == "MEDIUM"]["symbol"].tolist()
    if high:
        st.error(f"**{', '.join(high)} at HIGH risk.** Check the drivers below.", icon="🚨")
    elif med:
        st.warning(f"**{', '.join(med)} showing elevated risk.** Others stable.", icon="⚠️")
    else:
        st.success(f"**All {len(scores)} stablecoins healthy.** Pegs and buffers within normal range.", icon="✅")


def overview_tab(scores, peg, reserves) -> None:
    p = settings.params()
    left, right = st.columns([3, 2])
    with left:
        title, fig = charts.peg_trend(peg, peg_med=0.2, peg_high=0.5)
        st.subheader(title, anchor=False)
        st.caption(f"Deviation from $1, median across sources · last {range_key}")
        st.plotly_chart(fig, key="peg")
    with right:
        title, fig = charts.risk_breakdown(scores)
        st.subheader(title, anchor=False)
        st.caption("Points each factor adds to the risk score")
        st.plotly_chart(fig, key="breakdown")

    left, right = st.columns([3, 2])
    hist = data.reserve_history(coin, range_key)
    latest = reserves[reserves["coin"] == coin]
    is_mock = not latest.empty and bool(latest.iloc[0]["is_mock"])
    with left:
        title, fig = charts.coverage_trend(hist, healthy=p["normalization"]["coverage_healthy"])
        st.subheader(f"{coin_symbol}: {title}", anchor=False)
        if is_mock:
            st.badge("SIMULATED reserves (no attestation loaded)", color="gray", icon=":material/science:")
        st.plotly_chart(fig, key="coverage")
    with right:
        comp = latest.iloc[0]["composition"] if not latest.empty else {}
        title, fig = charts.composition(comp)
        st.subheader(f"{coin_symbol}: {title}", anchor=False)
        if not latest.empty:
            snap = latest.iloc[0]
            st.caption(f"Total reserves {fmt_usd(snap['total_reserves'])} vs liabilities {fmt_usd(snap['total_liabilities'])}")
        st.plotly_chart(fig, key="composition")

    left, right = st.columns([3, 2])
    with left:
        al = data.alerts(range_key)
        st.subheader(f"{len(al)} alerts in the last {range_key}" if len(al) else f"No alerts in the last {range_key}", anchor=False)
        st.caption("Raised on risk-level changes, price-source divergence and real reserve anomalies")
        if not al.empty:
            st.dataframe(
                al[["created_at", "symbol", "severity", "kind", "message"]],
                hide_index=True,
                height=260,
                column_config={
                    "created_at": st.column_config.DatetimeColumn("Time (UTC)", format="MMM D, HH:mm"),
                    "symbol": "Coin",
                    "severity": "Severity",
                    "kind": "Type",
                    "message": st.column_config.TextColumn("Details", width="large"),
                },
            )
    with right:
        with st.expander("AI risk summary", expanded=True, icon=":material/smart_toy:"):
            if scores.empty:
                st.write("No scores yet.")
            else:
                key = scores[["coin", "level", "score"]].round(0).to_json()
                st.markdown(data.ai_summary(key, scores))
                st.caption("LLM summary if OPENAI_API_KEY is set, otherwise rule-based. Not financial advice.")


def por_tab(reserves: pd.DataFrame) -> None:
    latest = reserves[reserves["coin"] == coin]
    if latest.empty:
        st.info("No reserve snapshot for this coin yet.")
        return
    snap = latest.iloc[0]
    records = snap["records"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Coverage", fmt_ratio(snap["coverage_ratio"]), border=True)
    c2.metric("Reserves", fmt_usd(snap["total_reserves"]), border=True)
    c3.metric("Liabilities", fmt_usd(snap["total_liabilities"]), border=True)
    c4.metric("On-chain supply", fmt_usd(snap["circulating_supply"]), border=True, help="Live circulating supply from DefiLlama")
    if snap["is_mock"]:
        st.warning(
            "Reserves are **simulated** around the real on-chain supply because no issuer attestation is loaded for this coin. "
            "Add a row to `data/reference/attestations.csv` to use real figures.",
            icon=":material/science:",
        )

    st.subheader("Merkle commitment", anchor=False)
    st.caption(f"{len(records)} reserve records · as of {snap['attested_at']:%Y-%m-%d %H:%M} UTC · RFC 6962 hashing")
    st.code(snap["merkle_root"], language=None)

    left, right = st.columns(2)
    with left:
        st.markdown("**Reserve records (leaves)**")
        st.dataframe(
            pd.DataFrame(records).drop(columns=["coin", "as_of"], errors="ignore"),
            height=280,
            column_config={"amount_usd": st.column_config.NumberColumn("Amount (USD)", format="dollar")},
        )
    with right:
        st.markdown("**Verify a record's inclusion**")
        mode = st.segmented_control(
            "Record", ["Pick from list", "Paste my own"], default="Pick from list", required=True, label_visibility="collapsed"
        )
        if mode == "Pick from list":
            idx = st.number_input("Leaf index", 0, len(records) - 1, 0)
            record, proof = records[idx], proof_for(records, idx)
            st.json(record)
        else:
            record_text = st.text_area("Record JSON", json.dumps(records[0]), height=100)
            proof_text = st.text_area("Proof JSON", json.dumps(proof_for(records, 0)), height=100)
            try:
                record, proof = json.loads(record_text), json.loads(proof_text)
            except json.JSONDecodeError as exc:
                st.error(f"Invalid JSON: {exc}")
                return
        with st.popover("Show proof path"):
            st.json(proof)
        if st.button("Verify against root", type="primary"):
            ok = verify_proof(hash_leaf(record), proof, bytes.fromhex(snap["merkle_root"].removeprefix("0x")))
            (st.success if ok else st.error)("✅ Record is included in this snapshot" if ok else "❌ Proof does not match the root")

    st.subheader("Snapshot history", anchor=False)
    hist = data.reserve_history(coin, range_key)
    if not hist.empty:
        st.dataframe(
            hist.sort_values("ingested_at", ascending=False).head(50)[
                ["ingested_at", "source", "coverage_ratio", "total_reserves", "merkle_root"]
            ],
            hide_index=True,
            column_config={
                "ingested_at": st.column_config.DatetimeColumn("Time (UTC)", format="MMM D, HH:mm"),
                "coverage_ratio": st.column_config.NumberColumn("Coverage", format="%.4f×"),
                "total_reserves": st.column_config.NumberColumn("Reserves", format="compact"),
            },
        )


def methodology_tab() -> None:
    p = settings.params()
    st.subheader(f"Risk score ({p['scorer_version']})", anchor=False)
    w = p["weights"]
    st.latex(
        rf"\text{{score}} = {w['peg']}\,f_{{peg}} + {w['coverage']}\,f_{{coverage}} + {w['volatility']}\,f_{{vol}} + "
        rf"{w['liquidity']}\,f_{{liq}} + {w['anomaly']}\,f_{{divergence}}"
    )
    n, crit, lv = p["normalization"], p["critical"], p["levels"]
    st.markdown(
        f"""
Each factor is scaled to 0–1:

| Factor | 0 when | 1 when |
|---|---|---|
| Peg | price = $1 | \\|deviation\\| ≥ {n["peg_pct"]}% |
| Coverage | ≥ {n["coverage_healthy"]}× | ≤ {n["coverage_floor"]}× (real attestations only) |
| Volatility | flat | return std ≥ {n["volatility"]} |
| Liquidity | volume/mcap ≥ {n["liquidity_healthy"]:.1%} | no volume |
| Divergence | sources agree | spread ≥ {n["divergence_pct"]}% |

* Missing factors are dropped and the rest rescaled; confidence is marked **low**.
* A peg move ≥ {crit["peg_pct"]}% or real coverage < {crit["coverage"]}× forces the score to at least {crit["score"]}.
* Levels: **LOW** < {lv["medium"]} ≤ **MEDIUM** < {lv["high"]} ≤ **HIGH**.
"""
    )

    st.subheader("Backtest on real depegs", anchor=False)
    bt = data.backtest_results()
    if not bt.empty:
        bt["result"] = bt.apply(_backtest_verdict, axis=1)
        st.dataframe(
            bt[["name", "kind", "max_abs_peg_pct", "onset", "first_high", "lag_hours", "high_rate", "max_score", "result"]],
            hide_index=True,
            column_config={
                "name": "Window",
                "kind": "Type",
                "onset": st.column_config.DatetimeColumn("≥1% depeg at", format="YYYY-MM-DD HH:mm"),
                "first_high": st.column_config.DatetimeColumn("First HIGH at", format="YYYY-MM-DD HH:mm"),
                "max_abs_peg_pct": st.column_config.NumberColumn("Max |peg| %", format="%.2f"),
                "lag_hours": st.column_config.NumberColumn("Lag (h)", format="%.1f", help="Negative = flagged before the 1% onset"),
                "high_rate": st.column_config.NumberColumn("HIGH share", format="percent"),
                "max_score": st.column_config.NumberColumn("Max score", format="%.0f"),
                "result": "Gate",
            },
        )
        st.caption("Hourly DefiLlama prices; only peg and volatility are available historically. Gate enforced in CI.")

    st.subheader("Data sources", anchor=False)
    health = data.source_health()
    rows = [
        ("CoinGecko", "price, 24h volume, market cap", "coingecko"),
        ("DefiLlama", "aggregated price, circulating supply", "defillama"),
        ("Chainlink", "on-chain USD oracle (Ethereum)", "chainlink"),
        ("Issuer attestations", "reserves & composition (manual CSV)", None),
    ]
    table = []
    for name, provides, key in rows:
        h = health[health["source"] == key] if key and not health.empty else pd.DataFrame()
        status = "–" if h.empty else ("✅ ok" if h.iloc[0]["ok"] else f"❌ {h.iloc[0]['error'][:60]}")
        latency = "" if h.empty else f"{h.iloc[0]['latency_ms']} ms"
        table.append({"Source": name, "Provides": provides, "Last run": status, "Latency": latency})
    st.dataframe(pd.DataFrame(table), hide_index=True)

    st.subheader("Limitations", anchor=False)
    st.markdown(
        """
* Reserve figures are **simulated** unless an attestation row exists; simulated coverage is never used in the score.
* Attestations are point-in-time and lag by weeks; on-chain supply is live.
* Free-tier APIs: data refreshes every ~5 minutes in production.
* This is a monitoring tool, **not financial advice**.
"""
    )


def _backtest_verdict(r) -> str:
    gate = settings.params()["backtest_gate"]
    if r["kind"] == "depeg":
        return "✅ detected" if r["lag_hours"] is not None and r["lag_hours"] <= gate["max_detection_lag_hours"] else "❌ missed"
    if r["kind"] == "calm":
        return "✅ quiet" if r["high_rate"] <= gate["max_false_alert_rate"] else "❌ noisy"
    return "✅ elevated" if r["max_score"] >= settings.params()["levels"]["medium"] else "❌ not elevated"


def footer(last: datetime | None, reserves: pd.DataFrame) -> None:
    health = data.source_health()
    parts = []
    for r in health.to_dict("records"):
        parts.append(f"{SOURCE_LABELS.get(r['source'], r['source'])} {'●' if r['ok'] else '○ down'}")
    mock = not reserves.empty and reserves["is_mock"].any()
    st.divider()
    st.caption(
        " · ".join(parts + [f"Last update {fmt_age(last)}", f"Refreshes every {data.TTL}s"])
        + (" · Reserve data partly SIMULATED" if mock else "")
        + " · Not financial advice"
    )


@st.fragment(run_every=f"{data.TTL}s")
def dashboard() -> None:
    data.ensure_fresh()
    last = data.last_update()
    scores = data.latest_scores()
    peg = data.peg_history(range_key)
    reserves = data.latest_reserves()
    ticks = data.latest_ticks()

    top_line = st.container(horizontal=True)
    top_line.caption(f"Data as of {last:%H:%M} UTC ({fmt_age(last)})" if last else "No data yet")
    status_banner(scores, last)

    cols = st.columns(len(settings.COINS))
    for col, card in zip(cols, build_cards(scores, peg, reserves, ticks), strict=True):
        with col:
            kpi_card(card)

    overview, por, method = st.tabs(["Overview", "Proof of Reserves", "Methodology"])
    with overview:
        overview_tab(scores, peg, reserves)
    with por:
        por_tab(reserves)
    with method:
        methodology_tab()
    footer(last, reserves)


dashboard()
