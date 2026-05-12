"""
Data cleaning and feature engineering for stablecoin market data.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd


def load_raw(csv_path: Path) -> pd.DataFrame:
    """Load the append-only raw CSV produced by scripts/fetch_data.py."""
    df = pd.read_csv(csv_path)
    if df.empty:
        raise ValueError("Raw data file is empty.")
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Basic cleaning: drop rows missing critical fields and parse timestamps."""
    required_cols = ["id", "current_price", "total_volume", "market_cap", "fetched_at"]
    df = df.dropna(subset=required_cols).copy()
    df["fetched_at"] = pd.to_datetime(df["fetched_at"], utc=True, errors="coerce")
    df = df.dropna(subset=["fetched_at"])
    return df


def add_features(
    df: pd.DataFrame,
    price_target: float = 1.0,
    rolling_window: int = 24,
    min_periods: Optional[int] = None,
) -> pd.DataFrame:
    """
    Add derived metrics:
    - peg_deviation: price - 1
    - peg_deviation_pct: percentage deviation from 1
    - volume_to_mc: liquidity proxy (volume / market cap)
    - rolling_vol: rolling std of price per asset (window in samples, default 24)
    """
    df = df.copy()
    df.sort_values(["id", "fetched_at"], inplace=True)

    df["peg_deviation"] = df["current_price"] - price_target
    df["peg_deviation_pct"] = (df["peg_deviation"] / price_target) * 100
    df["volume_to_mc"] = df["total_volume"] / df["market_cap"]

    window = rolling_window
    min_p = min_periods if min_periods is not None else max(1, window // 2)
    df["rolling_vol"] = (
        df.groupby("id")["current_price"]
        .transform(lambda s: s.rolling(window=window, min_periods=min_p).std())
    )

    return df


def process(csv_path: Path, out_path: Path, rolling_window: int = 24) -> None:
    """End-to-end processing pipeline: load, clean, feature-engineer, save."""
    df = load_raw(csv_path)
    df = clean(df)
    df = add_features(df, rolling_window=rolling_window)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path, index=False)


__all__ = ["process", "load_raw", "clean", "add_features"]
