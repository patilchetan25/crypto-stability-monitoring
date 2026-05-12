"""
SQLite storage for live snapshots.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable, List, Optional

import pandas as pd

from src import config


def get_conn() -> sqlite3.Connection:
    Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            coin TEXT NOT NULL,
            price REAL NOT NULL,
            peg_deviation_pct REAL,
            liquidity_ratio REAL,
            reserve_ratio REAL,
            fetched_at TEXT NOT NULL,
            source TEXT,
            is_mock INTEGER DEFAULT 0
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_snap_coin_time ON snapshots(coin, fetched_at);")
    return conn


def insert_snapshot(rows: Iterable[dict]) -> None:
    conn = get_conn()
    with conn:
        conn.executemany(
            """
            INSERT INTO snapshots
            (coin, price, peg_deviation_pct, liquidity_ratio, reserve_ratio, fetched_at, source, is_mock)
            VALUES (:coin, :price, :peg_deviation_pct, :liquidity_ratio, :reserve_ratio, :fetched_at, :source, :is_mock)
            """,
            rows,
        )


def fetch_history(coin: Optional[str] = None, limit: Optional[int] = None) -> pd.DataFrame:
    conn = get_conn()
    query = "SELECT coin, price, peg_deviation_pct, liquidity_ratio, reserve_ratio, fetched_at, source, is_mock FROM snapshots"
    params: List = []
    if coin:
        query += " WHERE coin = ?"
        params.append(coin)
    query += " ORDER BY datetime(fetched_at)"
    if limit:
        query += f" LIMIT {int(limit)}"
    df = pd.read_sql_query(query, conn, params=params, parse_dates=["fetched_at"])
    return df


def latest_per_coin() -> pd.DataFrame:
    conn = get_conn()
    query = """
    SELECT s1.*
    FROM snapshots s1
    JOIN (
        SELECT coin, MAX(datetime(fetched_at)) AS max_ts
        FROM snapshots
        GROUP BY coin
    ) latest ON s1.coin = latest.coin AND datetime(s1.fetched_at) = latest.max_ts
    ORDER BY s1.coin;
    """
    df = pd.read_sql_query(query, conn, parse_dates=["fetched_at"])
    return df


def clear_history() -> None:
    conn = get_conn()
    with conn:
        conn.execute("DELETE FROM snapshots;")
