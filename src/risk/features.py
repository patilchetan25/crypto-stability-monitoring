"""
Feature computation shared by the live worker and the backtest, so both score
identical inputs (no train/serve skew).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime

import pandas as pd


@dataclass(frozen=True)
class ScoreInputs:
    coin: str
    at: datetime
    peg_pct: float  # signed (price - 1) * 100, median across sources
    volatility: float | None = None
    liquidity: float | None = None  # 24h volume / market cap
    coverage: float | None = None  # only from real (non-mock) reserve data
    divergence_pct: float | None = None  # max - min across sources, percent


def peg_pct(price: float) -> float:
    return (price - 1.0) * 100


def consensus_price(prices: list[float]) -> float:
    return statistics.median(prices)


def divergence_pct(prices: list[float]) -> float | None:
    return (max(prices) - min(prices)) * 100 if len(prices) >= 2 else None


def rolling_volatility(prices: pd.Series, window: int, min_periods: int) -> pd.Series:
    """Rolling std of per-sample returns."""
    return prices.pct_change().rolling(window=window, min_periods=min_periods).std()


def latest_volatility(prices: pd.Series, window: int, min_periods: int) -> float | None:
    if len(prices) < min_periods + 1:
        return None
    value = rolling_volatility(prices.tail(window + 1), window, min_periods).iloc[-1]
    return None if pd.isna(value) else float(value)
