"""
Real-time PoR engine with independent coin snapshots and historical persistence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List
from uuid import uuid4

import pandas as pd

from src.por.historical_storage import history, insert_coin_snapshot, latest_by_coin
from src.por.merkle_verifier import generate_merkle_metadata
from src.por.reserve_fetcher import fetch_live_reserve_snapshot
from src.por.reserve_simulator import COINS, simulate_coin_snapshot
from src.por.risk_engine import coverage_status
from src.storage import fetch_history as fetch_market_history
from src.metrics import compute_metrics


def _snapshot_id(ts: datetime, coin: str) -> str:
    return f"POR-{ts.strftime('%Y%m%d-%H%M%S-%f')}-{coin.upper()}"


def _detect_anomalies(coin: str, reserves: float, liabilities: float) -> List[str]:
    rows = history(coin=coin, limit=10)
    alerts: List[str] = []
    if rows.empty:
        return alerts
    prev_res = float(rows.iloc[0]["total_reserves"])
    if prev_res > 0:
        delta = (reserves - prev_res) / prev_res
        if delta > 0.08:
            alerts.append("sudden reserve spike")
        if delta < -0.06:
            alerts.append("abnormal reserve drop")
    prev_cov = float(rows.iloc[0]["coverage_ratio"])
    cov = reserves / max(liabilities, 1e-9)
    if abs(cov - prev_cov) > 0.04:
        alerts.append("inconsistent coverage shift")
    return alerts


def _latest_market_signals() -> Dict[str, Dict]:
    """
    Pull latest peg/vol metrics from market history to avoid static PoR-only risk.
    """
    df = fetch_market_history()
    if df is None or df.empty:
        return {}
    df["fetched_at"] = pd.to_datetime(df["fetched_at"], utc=True, errors="coerce")
    df = df.dropna(subset=["fetched_at", "price"]).sort_values(["coin", "fetched_at"])
    if df.empty:
        return {}
    met = compute_metrics(df)
    latest = met.sort_values("fetched_at").groupby("coin", as_index=False).tail(1)
    out = {}
    for _, r in latest.iterrows():
        out[str(r.get("coin"))] = {
            "peg_deviation_pct": float(r.get("peg_deviation_pct", 0) or 0),
            "rolling_vol": float(r.get("rolling_vol", 0) or 0),
        }
    return out


def _compose_risk(coverage: float, peg: float, vol: float, anomalies: List[str]) -> tuple[str, str]:
    risk = "LOW RISK"
    reasons = []
    if coverage < 1.0:
        risk = "HIGH RISK"
        reasons.append("coverage below 1.0")
    elif coverage <= 1.02:
        risk = "MEDIUM RISK"
        reasons.append("coverage near threshold (1.0-1.02)")

    if abs(peg) > 2.0:
        risk = "HIGH RISK"
        reasons.append("peg deviation > 2%")
    elif abs(peg) > 0.6 and risk == "LOW RISK":
        risk = "MEDIUM RISK"
        reasons.append("peg drift elevated")

    if vol > 0.01 and risk == "LOW RISK":
        risk = "MEDIUM RISK"
        reasons.append("volatility increased")
    elif vol > 0.02:
        risk = "HIGH RISK"
        reasons.append("volatility very high")

    if anomalies:
        reasons.append(f"anomalies: {', '.join(anomalies[:2])}")
        if risk == "LOW RISK":
            risk = "MEDIUM RISK"

    if not reasons:
        reasons.append("peg stable, volatility contained, coverage healthy")
    return risk, "; ".join(reasons)


def run_por_cycle(inject_anomaly: bool = False) -> List[Dict]:
    latest = latest_by_coin()
    prev_map = {str(r["coin"]): r for _, r in latest.iterrows()} if not latest.empty else {}
    market_signals = _latest_market_signals()
    cycle_id = f"EVT-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')}-{uuid4().hex[:8]}"
    out_rows: List[Dict] = []

    for coin in COINS:
        ts = datetime.now(timezone.utc)
        sid = _snapshot_id(ts, coin)
        live = fetch_live_reserve_snapshot(coin)
        snap = live if live else simulate_coin_snapshot(coin, previous=prev_map.get(coin), inject_anomaly=inject_anomaly)
        merkle = generate_merkle_metadata(snap["wallet_records"])
        coverage = float(snap["total_reserves"]) / max(float(snap["total_liabilities"]), 1e-9)
        anomalies = _detect_anomalies(coin, float(snap["total_reserves"]), float(snap["total_liabilities"]))
        c_status = coverage_status(coverage)
        sig = market_signals.get(coin, {"peg_deviation_pct": 0.0, "rolling_vol": 0.0})
        peg = float(sig.get("peg_deviation_pct", 0.0))
        vol = float(sig.get("rolling_vol", 0.0) or 0.0)
        dyn_risk, dyn_reason = _compose_risk(coverage, peg, vol, anomalies)

        row = {
            "event_id": cycle_id,
            "event_label": "NEW_VERIFICATION",
            "snapshot_id": sid,
            "coin": coin,
            "verified_timestamp": ts.isoformat(),
            "merkle_root": merkle["merkle_root"],
            "total_reserves": float(snap["total_reserves"]),
            "total_liabilities": float(snap["total_liabilities"]),
            "coverage_ratio": coverage,
            "coverage_status": c_status,
            "freshness_status": "FRESH",
            "risk_score": dyn_risk,
            "risk_reason": dyn_reason,
            "anomaly_flags": anomalies,
            "reserve_composition": snap["reserve_composition"],
            "proof": {
                "proof_for_index": merkle["proof_for_index"],
                "proof": merkle["proof"],
                "verified": merkle["verified"],
            },
            "record_count": merkle["record_count"],
            "is_mock": int(snap.get("is_mock", 1)),
        }
        insert_coin_snapshot(row)
        out_rows.append(row)
    return out_rows
