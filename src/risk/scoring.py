"""
Rule-based risk scoring for stablecoins.

Inputs: DataFrame with fields from processing step:
- peg_deviation_pct
- rolling_vol
- volume_to_mc

Outputs:
- risk_score: "low" | "medium" | "high"
- risk_reasons: short textual reasons joined by "; "
"""

from __future__ import annotations

from typing import List

import pandas as pd


def score_row(row: pd.Series) -> pd.Series:
    reasons: List[str] = []

    # Peg deviation thresholds (percent from $1)
    peg_dev = abs(row.get("peg_deviation_pct", 0) or 0)
    if peg_dev > 0.5:
        reasons.append(f"peg deviation {peg_dev:.3f}% > 0.5%")
        peg_flag = "high"
    elif peg_dev > 0.2:
        reasons.append(f"peg deviation {peg_dev:.3f}% > 0.2%")
        peg_flag = "medium"
    else:
        peg_flag = "low"

    # Rolling volatility thresholds (absolute price std; ~dollars since price ≈1)
    rolling_vol = row.get("rolling_vol", 0) or 0
    if rolling_vol > 0.01:  # >1 cent std
        reasons.append(f"volatility {rolling_vol:.4f} > 0.0100")
        vol_flag = "high"
    elif rolling_vol > 0.005:  # 0.5 cent std
        reasons.append(f"volatility {rolling_vol:.4f} > 0.0050")
        vol_flag = "medium"
    else:
        vol_flag = "low"

    # Liquidity proxy: volume / market cap
    vt_mc = row.get("volume_to_mc", 0) or 0
    if vt_mc < 0.002:
        reasons.append(f"liquidity ratio {vt_mc:.4f} < 0.0020")
        liq_flag = "high"
    elif vt_mc < 0.005:
        reasons.append(f"liquidity ratio {vt_mc:.4f} < 0.0050")
        liq_flag = "medium"
    else:
        liq_flag = "low"

    flags = [peg_flag, vol_flag, liq_flag]
    if "high" in flags:
        score = "high"
    elif "medium" in flags:
        score = "medium"
    else:
        score = "low"

    return pd.Series(
        {
            "risk_score": score,
            "risk_reasons": "; ".join(reasons) if reasons else "within normal ranges",
        }
    )


def apply_scores(df: pd.DataFrame) -> pd.DataFrame:
    """Apply scoring to the entire DataFrame and return with added columns."""
    scored = df.apply(score_row, axis=1)
    return pd.concat([df.reset_index(drop=True), scored], axis=1)


__all__ = ["apply_scores", "score_row"]
