"""
Backtest the scorer on historical price windows (real depegs and calm periods).

Only price-derived factors exist historically (peg, volatility), so coverage,
liquidity and divergence are missing and their weights are rescaled.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src import settings
from src.risk.features import ScoreInputs, peg_pct, rolling_volatility
from src.risk.scorer import WeightedScorer

FIXTURES = settings.ROOT / "data" / "backtest"

# name -> (coin, start UTC, hours, kind)
WINDOWS = {
    "usdc_svb_2023": ("usd-coin", "2023-03-09T00:00:00Z", 120, "depeg"),
    "dai_svb_2023": ("dai", "2023-03-09T00:00:00Z", 120, "depeg"),
    # Hourly aggregate never crossed 1% (the ~5% dip was exchange-level), so it is a stress window.
    "usdt_terra_2022": ("tether", "2022-05-10T00:00:00Z", 120, "stress"),
    "usdc_calm_2024": ("usd-coin", "2024-02-01T00:00:00Z", 168, "calm"),
    "usdt_calm_2024": ("tether", "2024-06-01T00:00:00Z", 168, "calm"),
    "dai_calm_2024": ("dai", "2024-09-01T00:00:00Z", 168, "calm"),
}


@dataclass
class WindowResult:
    name: str
    kind: str
    samples: int
    max_abs_peg_pct: float
    onset: pd.Timestamp | None
    first_high: pd.Timestamp | None
    lag_hours: float | None
    high_rate: float
    max_score: float


def score_series(df: pd.DataFrame, coin: str, scorer: WeightedScorer | None = None) -> pd.DataFrame:
    scorer = scorer or WeightedScorer()
    vol_cfg = scorer.p["volatility"]
    df = df.sort_values("timestamp").reset_index(drop=True)
    vol = rolling_volatility(df["price"], vol_cfg["window"], vol_cfg["min_periods"])
    rows = []
    for ts, price, v in zip(df["timestamp"], df["price"], vol, strict=True):
        s = scorer.score(ScoreInputs(coin=coin, at=ts.to_pydatetime(), peg_pct=peg_pct(price), volatility=None if pd.isna(v) else float(v)))
        rows.append({"timestamp": ts, "price": price, "peg_pct": peg_pct(price), "score": s.score, "level": s.level})
    return pd.DataFrame(rows)


def evaluate_window(name: str, df: pd.DataFrame, coin: str, kind: str, gate: dict) -> WindowResult:
    scored = score_series(df, coin)
    big = scored[scored["peg_pct"].abs() >= gate["depeg_threshold_pct"]]
    high = scored[scored["level"] == "HIGH"]
    onset = big["timestamp"].iloc[0] if not big.empty else None
    first_high = high["timestamp"].iloc[0] if not high.empty else None
    lag = None
    if onset is not None and first_high is not None:
        lag = (first_high - onset).total_seconds() / 3600
    return WindowResult(
        name=name,
        kind=kind,
        samples=len(scored),
        max_abs_peg_pct=float(scored["peg_pct"].abs().max()),
        onset=onset,
        first_high=first_high,
        lag_hours=lag,
        high_rate=float((scored["level"] == "HIGH").mean()),
        max_score=float(scored["score"].max()),
    )


def load_fixture(name: str, folder: Path = FIXTURES) -> pd.DataFrame:
    df = pd.read_csv(folder / f"{name}.csv")
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df


def run_all(folder: Path = FIXTURES) -> list[WindowResult]:
    gate = settings.params()["backtest_gate"]
    return [
        evaluate_window(name, load_fixture(name, folder), coin, kind, gate)
        for name, (coin, _start, _hours, kind) in WINDOWS.items()
        if (folder / f"{name}.csv").exists()
    ]
