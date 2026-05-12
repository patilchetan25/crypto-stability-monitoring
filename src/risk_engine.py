"""
Rule-based risk engine.
"""

from __future__ import annotations

import logging
import pandas as pd

from src import config

logger = logging.getLogger(__name__)
EXPECTED_COINS = ["tether", "usd-coin", "dai"]


def _to_float(v, default: float) -> float:
    try:
        if v is None or pd.isna(v):
            return default
        return float(v)
    except Exception:
        return default


def normalize_schema(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalize incoming dataframe schema before risk computation.
    Prevents KeyError and enables graceful degradation.
    """
    if df is None or df.empty:
        base = pd.DataFrame({"coin": EXPECTED_COINS})
        base["price"] = 1.0
        base["peg_deviation_pct"] = 0.0
        base["rolling_vol"] = 0.0
        base["liquidity_ratio"] = 0.01
        base["reserve_ratio"] = 1.0
        base["fetched_at"] = pd.Timestamp.now(tz="UTC")
        return base

    out = df.copy()
    rename_map = {"id": "coin", "symbol": "coin"}
    out = out.rename(columns=rename_map)

    required_cols = {
        "coin": "unknown",
        "price": 1.0,
        "peg_deviation_pct": 0.0,
        "rolling_vol": 0.0,
        "liquidity_ratio": 0.01,
        "reserve_ratio": 1.0,
        "fetched_at": pd.Timestamp.now(tz="UTC"),
    }
    for col, default in required_cols.items():
        if col not in out.columns:
            logger.warning("risk_engine: missing field '%s', using fallback default.", col)
            out[col] = default

    out["coin"] = out["coin"].astype(str).str.strip().replace("", "unknown")
    out["price"] = pd.to_numeric(out["price"], errors="coerce")
    out["peg_deviation_pct"] = pd.to_numeric(out["peg_deviation_pct"], errors="coerce")
    out["rolling_vol"] = pd.to_numeric(out["rolling_vol"], errors="coerce")
    out["liquidity_ratio"] = pd.to_numeric(out["liquidity_ratio"], errors="coerce")
    out["reserve_ratio"] = pd.to_numeric(out["reserve_ratio"], errors="coerce")
    out["fetched_at"] = pd.to_datetime(out["fetched_at"], utc=True, errors="coerce")

    # Price fallback: use last known valid price per coin, else peg default 1.0
    out = out.sort_values(["coin", "fetched_at"])
    out["price"] = out.groupby("coin")["price"].transform(lambda s: s.ffill().bfill())
    missing_price = out["price"].isna()
    if missing_price.any():
        logger.warning("risk_engine: missing prices after fill, using 1.0 for %d rows.", int(missing_price.sum()))
        out.loc[missing_price, "price"] = 1.0

    for c, default in [("peg_deviation_pct", 0.0), ("rolling_vol", 0.0), ("liquidity_ratio", 0.01), ("reserve_ratio", 1.0)]:
        mask = out[c].isna()
        if mask.any():
            logger.warning("risk_engine: missing %s values, fallback applied to %d rows.", c, int(mask.sum()))
            out.loc[mask, c] = default

    return out


def score_row(row: pd.Series) -> pd.Series:
    reasons = []
    fallback_flags = []

    peg = abs(_to_float(row.get("peg_deviation_pct"), 0.0))
    vol = abs(_to_float(row.get("rolling_vol"), 0.0))
    liq = _to_float(row.get("liquidity_ratio"), 0.01)
    res = row.get("reserve_ratio")
    reserve_known = not (res is None or pd.isna(res))
    reserve_ratio = _to_float(res, 1.0)

    peg_flag = "low"
    if peg > config.PEG_HIGH:
        peg_flag = "high"
        reasons.append(f"peg deviation {peg:.3f}% > {config.PEG_HIGH}%")
    elif peg > config.PEG_MED:
        peg_flag = "medium"
        reasons.append(f"peg deviation {peg:.3f}% > {config.PEG_MED}%")

    vol_flag = "low"
    if vol and vol > config.VOL_HIGH:
        vol_flag = "high"
        reasons.append(f"volatility {vol:.4f} > {config.VOL_HIGH:.4f}")
    elif vol and vol > config.VOL_MED:
        vol_flag = "medium"
        reasons.append(f"volatility {vol:.4f} > {config.VOL_MED:.4f}")

    liq_flag = "low"
    if liq < config.LIQ_HIGH:
        liq_flag = "high"
        reasons.append(f"liquidity ratio {liq:.4f} < {config.LIQ_HIGH:.4f}")
    elif liq < config.LIQ_MED:
        liq_flag = "medium"
        reasons.append(f"liquidity ratio {liq:.4f} < {config.LIQ_MED:.4f}")

    reserve_status = "SAFE"
    reserve_flag = "low"
    if reserve_known:
        if reserve_ratio < 1.0:
            reserve_status = "PARTIAL"
            reserve_flag = "high"
            reasons.append("reserve coverage ratio below 1.0")
        elif reserve_ratio <= 1.02:
            reserve_status = "PARTIAL"
            reserve_flag = "medium"
            reasons.append("reserve coverage near threshold")
    else:
        reserve_status = "UNKNOWN"
        fallback_flags.append("reserve data missing")

    flags = [peg_flag, vol_flag, liq_flag, reserve_flag]
    if "high" in flags:
        risk = "HIGH RISK"
    elif "medium" in flags:
        risk = "MEDIUM RISK"
    else:
        risk = "LOW RISK"

    if not reasons:
        reasons.append("price near $1 and volatility stable")

    if fallback_flags:
        reasons.append(f"ESTIMATED RISK (partial dataset): {', '.join(fallback_flags)}")
        if risk == "LOW RISK":
            risk = "LOW CONFIDENCE"

    return pd.Series(
        {
            "risk_score": risk,
            "risk_reasons": "; ".join(reasons),
            "reserve_status": reserve_status,
        }
    )


def score_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    normalized = normalize_schema(df)
    scored = normalized.apply(score_row, axis=1)
    out = pd.concat([normalized.reset_index(drop=True), scored], axis=1)

    # Ensure all tracked stablecoins are always present
    existing = set(out["coin"].astype(str).tolist())
    missing = [c for c in EXPECTED_COINS if c not in existing]
    if missing:
        logger.warning("risk_engine: missing stablecoins in input, synthesizing fallback rows: %s", missing)
    for coin in missing:
        fallback_row = {
            "coin": coin,
            "price": 1.0,
            "peg_deviation_pct": 0.0,
            "rolling_vol": 0.0,
            "liquidity_ratio": 0.01,
            "reserve_ratio": 1.0,
            "fetched_at": pd.Timestamp.now(tz="UTC"),
            "risk_score": "LOW CONFIDENCE",
            "risk_reasons": "ESTIMATED RISK (partial dataset): no market rows available for coin",
            "reserve_status": "UNKNOWN",
        }
        out = pd.concat([out, pd.DataFrame([fallback_row])], ignore_index=True)
    return out
