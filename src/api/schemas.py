"""
Pydantic schemas for the FastAPI layer.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class Tick(BaseModel):
    source: str
    price: float
    volume_24h: float | None = None
    market_cap: float | None = None
    event_time: datetime


class Score(BaseModel):
    score: float
    level: str
    confidence: str
    factors: dict
    reasons: list[str]
    scorer_version: str
    computed_at: datetime


class Coverage(BaseModel):
    coverage_ratio: float
    total_reserves: float
    total_liabilities: float
    is_mock: bool
    attested_at: datetime


class CoinLatest(BaseModel):
    coin: str
    symbol: str
    ticks: list[Tick]
    score: Score | None = None
    coverage: Coverage | None = None


class HistoryPoint(BaseModel):
    time: datetime
    score: float | None = None
    level: str | None = None


class PorLatest(BaseModel):
    coin: str
    source: str
    merkle_root: str
    record_count: int
    records: list[dict]
    coverage_ratio: float
    is_mock: bool
    attested_at: datetime


class PorVerifyRequest(BaseModel):
    record: dict
    proof: list[dict]
    root: str


class PorVerifyResponse(BaseModel):
    verified: bool


class AlertOut(BaseModel):
    coin: str
    kind: str
    severity: str
    message: str
    created_at: datetime
