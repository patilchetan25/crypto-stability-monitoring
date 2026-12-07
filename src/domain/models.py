"""
Domain models shared by sources, scorer, storage, API and UI.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Level = Literal["LOW", "MEDIUM", "HIGH"]
Confidence = Literal["HIGH", "LOW"]
Severity = Literal["info", "warning", "critical"]


def utcnow() -> datetime:
    return datetime.now(UTC)


def _as_utc(v: datetime) -> datetime:
    return v.replace(tzinfo=UTC) if v.tzinfo is None else v.astimezone(UTC)


class MarketTick(BaseModel):
    coin: str
    source: str
    price: float = Field(gt=0)
    volume_24h: float | None = None
    market_cap: float | None = None
    event_time: datetime
    ingested_at: datetime = Field(default_factory=utcnow)

    @field_validator("event_time", "ingested_at")
    @classmethod
    def to_utc(cls, v: datetime) -> datetime:
        return _as_utc(v)


class ReserveSnapshot(BaseModel):
    coin: str
    source: str  # "attestation" or "simulated"
    total_reserves: float = Field(ge=0)
    total_liabilities: float = Field(gt=0)
    circulating_supply: float | None = None  # live on-chain supply, for context
    composition: dict[str, float] = Field(default_factory=dict)
    records: list[dict] = Field(default_factory=list)  # Merkle leaves
    merkle_root: str
    attested_at: datetime
    ingested_at: datetime = Field(default_factory=utcnow)
    is_mock: bool

    @field_validator("attested_at", "ingested_at")
    @classmethod
    def to_utc(cls, v: datetime) -> datetime:
        return _as_utc(v)

    @property
    def coverage_ratio(self) -> float:
        return self.total_reserves / self.total_liabilities


class RiskScore(BaseModel):
    coin: str
    score: float = Field(ge=0, le=100)
    level: Level
    confidence: Confidence
    factors: dict[str, float]  # weighted contribution per factor, sums to the pre-override score
    reasons: list[str]
    scorer_version: str
    computed_at: datetime = Field(default_factory=utcnow)

    @field_validator("computed_at")
    @classmethod
    def to_utc(cls, v: datetime) -> datetime:
        return _as_utc(v)


class Alert(BaseModel):
    coin: str
    kind: str  # level_change | source_divergence | reserve_anomaly
    severity: Severity
    message: str
    created_at: datetime = Field(default_factory=utcnow)

    @field_validator("created_at")
    @classmethod
    def to_utc(cls, v: datetime) -> datetime:
        return _as_utc(v)


class SourceRun(BaseModel):
    source: str
    ok: bool
    latency_ms: int
    error: str | None = None
    ran_at: datetime = Field(default_factory=utcnow)
