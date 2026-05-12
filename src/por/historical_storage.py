"""
Persistent storage for live Proof-of-Reserves snapshots.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

DB_PATH = Path("data/por_live.db")


def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS por_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT,
            event_label TEXT,
            snapshot_id TEXT NOT NULL,
            coin TEXT NOT NULL,
            verified_timestamp TEXT NOT NULL,
            merkle_root TEXT NOT NULL,
            total_reserves REAL NOT NULL,
            total_liabilities REAL NOT NULL,
            coverage_ratio REAL NOT NULL,
            coverage_status TEXT NOT NULL,
            freshness_status TEXT NOT NULL,
            risk_score TEXT NOT NULL,
            risk_reason TEXT NOT NULL,
            anomaly_flags TEXT,
            reserve_composition_json TEXT,
            proof_json TEXT,
            record_count INTEGER NOT NULL,
            is_mock INTEGER DEFAULT 1
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_por_coin_ts ON por_snapshots(coin, verified_timestamp)")
    conn.execute("DROP INDEX IF EXISTS idx_por_snapshot_unique")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_por_snapshot ON por_snapshots(snapshot_id)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_por_coin_snapshot_unique ON por_snapshots(coin, snapshot_id)")
    # Backward-compatible schema evolution
    cols = {r[1] for r in conn.execute("PRAGMA table_info(por_snapshots)").fetchall()}
    if "event_id" not in cols:
        conn.execute("ALTER TABLE por_snapshots ADD COLUMN event_id TEXT")
    if "event_label" not in cols:
        conn.execute("ALTER TABLE por_snapshots ADD COLUMN event_label TEXT")
    return conn


def insert_coin_snapshot(row: Dict) -> None:
    conn = _conn()
    # Deduplicate and enforce monotonic timestamps per coin
    last = conn.execute(
        "SELECT verified_timestamp, total_reserves, total_liabilities, risk_score FROM por_snapshots WHERE coin = ? "
        "ORDER BY datetime(verified_timestamp) DESC LIMIT 1",
        (row["coin"],),
    ).fetchone()
    if last:
        last_ts = pd.to_datetime(last[0], utc=True, errors="coerce")
        cur_ts = pd.to_datetime(row["verified_timestamp"], utc=True, errors="coerce")
        if pd.notna(last_ts) and pd.notna(cur_ts) and cur_ts <= last_ts:
            return
        # Skip truly identical state to avoid fake event spam
        if (
            abs(float(row["total_reserves"]) - float(last[1])) < 1e-6
            and abs(float(row["total_liabilities"]) - float(last[2])) < 1e-6
            and str(row["risk_score"]) == str(last[3])
        ):
            return

    with conn:
        conn.execute(
            """
            INSERT INTO por_snapshots (
                event_id, event_label,
                snapshot_id, coin, verified_timestamp, merkle_root, total_reserves, total_liabilities,
                coverage_ratio, coverage_status, freshness_status, risk_score, risk_reason, anomaly_flags,
                reserve_composition_json, proof_json, record_count, is_mock
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row.get("event_id"),
                row.get("event_label"),
                row["snapshot_id"],
                row["coin"],
                row["verified_timestamp"],
                row["merkle_root"],
                row["total_reserves"],
                row["total_liabilities"],
                row["coverage_ratio"],
                row["coverage_status"],
                row["freshness_status"],
                row["risk_score"],
                row["risk_reason"],
                json.dumps(row.get("anomaly_flags", [])),
                json.dumps(row.get("reserve_composition", {})),
                json.dumps(row.get("proof", {})),
                int(row.get("record_count", 0)),
                int(row.get("is_mock", 1)),
            ),
        )


def latest_by_coin() -> pd.DataFrame:
    conn = _conn()
    q = """
    SELECT s1.*
    FROM por_snapshots s1
    JOIN (
        SELECT coin, MAX(datetime(verified_timestamp)) AS max_ts
        FROM por_snapshots
        GROUP BY coin
    ) latest
    ON s1.coin = latest.coin AND datetime(s1.verified_timestamp) = latest.max_ts
    ORDER BY s1.coin;
    """
    return pd.read_sql_query(q, conn, parse_dates=["verified_timestamp"])


def history(coin: Optional[str] = None, limit: int = 500) -> pd.DataFrame:
    conn = _conn()
    q = "SELECT * FROM por_snapshots"
    params: List = []
    if coin:
        q += " WHERE coin = ?"
        params.append(coin)
    q += " ORDER BY datetime(verified_timestamp) DESC LIMIT ?"
    params.append(limit)
    return pd.read_sql_query(q, conn, params=params, parse_dates=["verified_timestamp"])
