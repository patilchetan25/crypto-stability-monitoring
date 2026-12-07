"""
Cached, read-only data access for the dashboard.

The UI never writes, except in self-collect mode (local SQLite with no external
worker), where it runs one collection cycle when data is stale.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime, timedelta

import pandas as pd
import streamlit as st

from src import settings
from src.risk.backtest import run_all
from src.storage.repo import Repository

logger = logging.getLogger(__name__)
RANGES = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}
TTL = 60


@st.cache_resource
def repo() -> Repository:
    return Repository()


@st.cache_resource
def _collect_lock() -> threading.Lock:
    return threading.Lock()


def ensure_fresh() -> None:
    if not settings.ui_self_collect_enabled():
        return
    last = repo().last_update()
    if last and datetime.now(UTC) - last < timedelta(seconds=settings.WORKER_INTERVAL_SEC):
        return
    lock = _collect_lock()
    if not lock.acquire(blocking=False):
        return  # another session is already collecting
    try:
        from src.worker import run_once

        with st.spinner("Fetching live data…"):
            run_once(repo())
        st.cache_data.clear()
    except Exception:
        logger.exception("self-collect cycle failed")
    finally:
        lock.release()


def _since(range_key: str) -> datetime:
    return datetime.now(UTC) - RANGES[range_key]


@st.cache_data(ttl=TTL)
def last_update() -> datetime | None:
    return repo().last_update()


@st.cache_data(ttl=TTL)
def latest_scores() -> pd.DataFrame:
    df = repo().latest_scores()
    df["symbol"] = df["coin"].map(settings.SYMBOLS)
    return df


@st.cache_data(ttl=TTL)
def score_24h_ago() -> dict[str, float | None]:
    at = datetime.now(UTC) - timedelta(hours=24)
    return {c: repo().score_at_or_before(c, at) for c in settings.COIN_IDS}


@st.cache_data(ttl=TTL)
def score_history(range_key: str) -> dict[str, list[float]]:
    """Score series per coin for card sparklines (downsampled to <= 60 points)."""
    df = repo().scores(since=_since(range_key))
    out = {}
    for coin, g in df.groupby("coin"):
        step = max(1, len(g) // 60)
        out[coin] = g["score"].iloc[::step].round(1).tolist()
    return out


@st.cache_data(ttl=TTL)
def peg_history(range_key: str) -> pd.DataFrame:
    """Consensus (median across sources) peg deviation per collection cycle."""
    ticks = repo().ticks(since=_since(range_key) - timedelta(hours=1))
    if ticks.empty:
        return pd.DataFrame(columns=["time", "coin", "symbol", "peg_pct"])
    ticks["time"] = ticks["ingested_at"].dt.floor("min")
    peg = ticks.groupby(["coin", "time"], as_index=False)["price"].median()
    peg = peg[peg["time"] >= _since(range_key)]
    peg["peg_pct"] = (peg["price"] - 1) * 100
    peg["symbol"] = peg["coin"].map(settings.SYMBOLS)
    return peg.sort_values("time")


@st.cache_data(ttl=TTL)
def latest_ticks() -> pd.DataFrame:
    return repo().latest_ticks()


@st.cache_data(ttl=TTL)
def latest_reserves() -> pd.DataFrame:
    return repo().latest_reserves()


@st.cache_data(ttl=TTL)
def reserve_history(coin: str, range_key: str) -> pd.DataFrame:
    df = repo().reserves(since=_since(range_key), coin=coin)
    return df.drop(columns=["records"], errors="ignore")


@st.cache_data(ttl=TTL)
def alerts(range_key: str) -> pd.DataFrame:
    df = repo().alerts(since=_since(range_key))
    df["symbol"] = df["coin"].map(settings.SYMBOLS)
    return df.sort_values("created_at", ascending=False)


@st.cache_data(ttl=TTL)
def source_health() -> pd.DataFrame:
    return repo().latest_source_runs()


@st.cache_data(ttl=3600)
def ai_summary(scores_key: str, _scores: pd.DataFrame) -> str:
    # Cached on a fingerprint of the scores (the DataFrame itself is not hashed),
    # so the LLM is only called when levels or rounded scores change.
    from src.ai_agent.generator import generate_summary

    return generate_summary(_scores)


@st.cache_data(ttl=24 * 3600)
def backtest_results() -> pd.DataFrame:
    return pd.DataFrame([r.__dict__ for r in run_all()])
