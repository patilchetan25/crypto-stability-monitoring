"""
Repository over SQLAlchemy Core. Works with SQLite (default) and Postgres via DATABASE_URL.

Writes take domain models; reads return pandas DataFrames with UTC timestamps
and parsed JSON columns, which is what the UI and API consume.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

from src import settings
from src.domain.models import Alert, MarketTick, ReserveSnapshot, RiskScore, SourceRun

metadata = MetaData()

market_ticks = Table(
    "market_ticks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("coin", String(32), nullable=False),
    Column("source", String(32), nullable=False),
    Column("price", Float, nullable=False),
    Column("volume_24h", Float),
    Column("market_cap", Float),
    Column("event_time", DateTime(timezone=True), nullable=False),
    Column("ingested_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("coin", "source", "event_time", name="uq_tick"),
    Index("ix_ticks_coin_time", "coin", "event_time"),
)

reserve_snapshots = Table(
    "reserve_snapshots",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("coin", String(32), nullable=False),
    Column("source", String(32), nullable=False),
    Column("total_reserves", Float, nullable=False),
    Column("total_liabilities", Float, nullable=False),
    Column("circulating_supply", Float),
    Column("coverage_ratio", Float, nullable=False),
    Column("composition_json", Text, nullable=False),
    Column("records_json", Text, nullable=False),
    Column("merkle_root", String(80), nullable=False),
    Column("attested_at", DateTime(timezone=True), nullable=False),
    Column("ingested_at", DateTime(timezone=True), nullable=False),
    Column("is_mock", Boolean, nullable=False),
    Index("ix_reserves_coin_time", "coin", "ingested_at"),
)

risk_scores = Table(
    "risk_scores",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("coin", String(32), nullable=False),
    Column("score", Float, nullable=False),
    Column("level", String(8), nullable=False),
    Column("confidence", String(8), nullable=False),
    Column("factors_json", Text, nullable=False),
    Column("reasons_json", Text, nullable=False),
    Column("scorer_version", String(16), nullable=False),
    Column("computed_at", DateTime(timezone=True), nullable=False),
    Index("ix_scores_coin_time", "coin", "computed_at"),
)

alerts = Table(
    "alerts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("coin", String(32), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("severity", String(16), nullable=False),
    Column("message", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_alerts_time", "created_at"),
)

source_runs = Table(
    "source_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("source", String(32), nullable=False),
    Column("ok", Boolean, nullable=False),
    Column("latency_ms", Integer, nullable=False),
    Column("error", Text),
    Column("ran_at", DateTime(timezone=True), nullable=False),
    Index("ix_runs_time", "ran_at"),
)

JSON_COLUMNS = {"composition_json", "records_json", "factors_json", "reasons_json"}
TIME_COLUMNS = {"event_time", "ingested_at", "attested_at", "computed_at", "created_at", "ran_at"}


def _to_utc(value) -> datetime | None:
    """SQLite hands back naive datetimes (or strings); treat them as UTC."""
    if value is None:
        return None
    ts = pd.Timestamp(value)
    return (ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")).to_pydatetime()


def normalize_url(url: str) -> str:
    # Neon/Heroku style URLs default to psycopg2; we ship psycopg 3.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def make_engine(url: str | None = None) -> Engine:
    url = normalize_url(url or settings.DATABASE_URL)
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, pool_pre_ping=True)


class Repository:
    def __init__(self, engine: Engine | None = None):
        self.engine = engine or make_engine()
        metadata.create_all(self.engine)

    # ---------- writes ----------

    def _insert_ignore(self, table: Table, rows: list[dict]) -> None:
        if not rows:
            return
        insert = pg_insert if self.engine.dialect.name == "postgresql" else sqlite_insert
        with self.engine.begin() as conn:
            conn.execute(insert(table).on_conflict_do_nothing(), rows)

    def add_ticks(self, ticks: list[MarketTick]) -> None:
        self._insert_ignore(market_ticks, [t.model_dump() for t in ticks])

    def add_reserve_snapshot(self, s: ReserveSnapshot) -> None:
        row = s.model_dump(exclude={"composition", "records"})
        row.update(
            coverage_ratio=s.coverage_ratio,
            composition_json=json.dumps(s.composition),
            records_json=json.dumps(s.records),
        )
        with self.engine.begin() as conn:
            conn.execute(reserve_snapshots.insert(), [row])

    def add_score(self, s: RiskScore) -> None:
        row = s.model_dump(exclude={"factors", "reasons"})
        row.update(factors_json=json.dumps(s.factors), reasons_json=json.dumps(s.reasons))
        with self.engine.begin() as conn:
            conn.execute(risk_scores.insert(), [row])

    def add_alert(self, a: Alert) -> None:
        with self.engine.begin() as conn:
            conn.execute(alerts.insert(), [a.model_dump()])

    def add_source_runs(self, runs: list[SourceRun]) -> None:
        if runs:
            with self.engine.begin() as conn:
                conn.execute(source_runs.insert(), [r.model_dump() for r in runs])

    # ---------- reads ----------

    def _df(self, stmt) -> pd.DataFrame:
        with self.engine.connect() as conn:
            df = pd.read_sql(stmt, conn)
        for col in df.columns:
            if col in TIME_COLUMNS:
                df[col] = pd.to_datetime(df[col], utc=True, format="mixed")
            elif col in JSON_COLUMNS:
                df[col.removesuffix("_json")] = df.pop(col).map(json.loads)
        return df

    def _latest_per_coin(self, table: Table, time_col: str, coin: str | None = None) -> pd.DataFrame:
        latest = select(table.c.coin, func.max(table.c[time_col]).label("max_t")).group_by(table.c.coin).subquery()
        stmt = select(table).join(latest, (table.c.coin == latest.c.coin) & (table.c[time_col] == latest.c.max_t))
        if coin:
            stmt = stmt.where(table.c.coin == coin)
        return self._df(stmt.order_by(table.c.coin, table.c.id)).drop_duplicates("coin", keep="last")

    def _since(self, table: Table, time_col: str, since: datetime | None, coin: str | None) -> pd.DataFrame:
        stmt = select(table)
        if since is not None:
            stmt = stmt.where(table.c[time_col] >= since)
        if coin:
            stmt = stmt.where(table.c.coin == coin)
        return self._df(stmt.order_by(table.c[time_col]))

    def ticks(self, since: datetime | None = None, coin: str | None = None) -> pd.DataFrame:
        return self._since(market_ticks, "event_time", since, coin)

    def latest_ticks(self, coin: str | None = None) -> pd.DataFrame:
        """Newest tick per (coin, source). Oracle ticks can be hours old yet current, so no time window."""
        latest = (
            select(market_ticks.c.coin, market_ticks.c.source, func.max(market_ticks.c.event_time).label("max_t"))
            .group_by(market_ticks.c.coin, market_ticks.c.source)
            .subquery()
        )
        stmt = select(market_ticks).join(
            latest,
            (market_ticks.c.coin == latest.c.coin)
            & (market_ticks.c.source == latest.c.source)
            & (market_ticks.c.event_time == latest.c.max_t),
        )
        if coin:
            stmt = stmt.where(market_ticks.c.coin == coin)
        return self._df(stmt.order_by(market_ticks.c.coin, market_ticks.c.source))

    def recent_prices(self, coin: str, source: str, limit: int) -> pd.Series:
        stmt = (
            select(market_ticks.c.price)
            .where((market_ticks.c.coin == coin) & (market_ticks.c.source == source))
            .order_by(market_ticks.c.event_time.desc())
            .limit(limit)
        )
        with self.engine.connect() as conn:
            prices = [r[0] for r in conn.execute(stmt)]
        return pd.Series(list(reversed(prices)), dtype=float)

    def latest_reserves(self, coin: str | None = None) -> pd.DataFrame:
        return self._latest_per_coin(reserve_snapshots, "ingested_at", coin)

    def reserves(self, since: datetime | None = None, coin: str | None = None) -> pd.DataFrame:
        return self._since(reserve_snapshots, "ingested_at", since, coin)

    def latest_scores(self, coin: str | None = None) -> pd.DataFrame:
        return self._latest_per_coin(risk_scores, "computed_at", coin)

    def scores(self, since: datetime | None = None, coin: str | None = None) -> pd.DataFrame:
        return self._since(risk_scores, "computed_at", since, coin)

    def score_at_or_before(self, coin: str, at: datetime) -> float | None:
        stmt = (
            select(risk_scores.c.score)
            .where((risk_scores.c.coin == coin) & (risk_scores.c.computed_at <= at))
            .order_by(risk_scores.c.computed_at.desc())
            .limit(1)
        )
        with self.engine.connect() as conn:
            row = conn.execute(stmt).first()
        return None if row is None else float(row[0])

    def alerts(self, since: datetime | None = None, coin: str | None = None) -> pd.DataFrame:
        return self._since(alerts, "created_at", since, coin)

    def last_alert_time(self, coin: str, kind: str) -> datetime | None:
        stmt = select(func.max(alerts.c.created_at)).where((alerts.c.coin == coin) & (alerts.c.kind == kind))
        with self.engine.connect() as conn:
            value = conn.execute(stmt).scalar()
        return _to_utc(value)

    def latest_source_runs(self) -> pd.DataFrame:
        latest = select(source_runs.c.source, func.max(source_runs.c.ran_at).label("max_t")).group_by(source_runs.c.source).subquery()
        stmt = select(source_runs).join(latest, (source_runs.c.source == latest.c.source) & (source_runs.c.ran_at == latest.c.max_t))
        return self._df(stmt.order_by(source_runs.c.source))

    def last_update(self) -> datetime | None:
        """Ingestion time of the newest market tick, i.e. when the worker last succeeded."""
        with self.engine.connect() as conn:
            value = conn.execute(select(func.max(market_ticks.c.ingested_at))).scalar()
        return _to_utc(value)
