"""
Metric calculations: rolling volatility, peg deviation convenience, etc.
"""

from __future__ import annotations

import pandas as pd

from src import config


def compute_metrics(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    df.sort_values(["coin", "fetched_at"], inplace=True)
    # Rolling volatility using percent returns
    df["return"] = df.groupby("coin")["price"].pct_change()
    # Use adaptive window so volatility appears as history builds up.
    def _rolling_std(series: pd.Series) -> pd.Series:
        # pct_change adds one NaN at the beginning, so use full length to size the window
        n = int(len(series))
        window = max(5, min(config.VOL_WINDOW, n))
        # Require at least 3 return points, but never more than available non-NaN returns
        max_effective = max(2, window - 1)
        min_periods = max(3, min(config.VOL_MIN_PERIODS, max_effective))
        return series.rolling(window=window, min_periods=min_periods).std()

    df["rolling_vol"] = df.groupby("coin")["return"].transform(_rolling_std)
    return df
