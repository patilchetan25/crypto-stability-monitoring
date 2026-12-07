"""
Number formatting and the dashboard color language.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

# Status colors (colorblind-safe): ok / warn / alert, plus primary and context grey.
PRIMARY = "#0077BB"
OK = "#009988"
WARN = "#EE7733"
ALERT = "#CC3311"
GREY = "#8A8F98"

# Categorical series colors, deliberately distinct from the status colors.
COIN_COLORS = {"USDT": "#4477AA", "USDC": "#66CCEE", "DAI": "#CCBB44"}

LEVEL_BADGE = {"LOW": "green", "MEDIUM": "orange", "HIGH": "red"}
LEVEL_COLOR = {"LOW": OK, "MEDIUM": WARN, "HIGH": ALERT}


def fmt_usd(x: float | None) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    for div, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= div:
            return f"${x / div:.1f}{suffix}"
    return f"${x:,.0f}"


def fmt_pct(x: float | None, digits: int = 2, signed: bool = True) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    x = round(x, digits) + 0.0  # avoid "-0.00%"
    return f"{x:+.{digits}f}%" if signed else f"{x:.{digits}f}%"


def fmt_ratio(x: float | None) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    return f"{x:.3f}×"


def fmt_age(ts: datetime | None) -> str:
    if ts is None:
        return "never"
    secs = int((datetime.now(UTC) - ts).total_seconds())
    if secs < 90:
        return f"{secs}s ago"
    if secs < 5400:
        return f"{secs // 60} min ago"
    return f"{secs // 3600}h ago"
