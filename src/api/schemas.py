"""
Pydantic schemas for the FastAPI layer.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel


class Metric(BaseModel):
    id: str
    symbol: str
    name: str
    current_price: float
    market_cap: float
    total_volume: float
    price_change_percentage_24h: float
    fetched_at: str
    peg_deviation: float
    peg_deviation_pct: float
    volume_to_mc: float
    rolling_vol: float


class Risk(BaseModel):
    id: str
    risk_score: str
    risk_reasons: str
    fetched_at: str


class PorRootResponse(BaseModel):
    root: str
    record_count: int


class PorVerifyRequest(BaseModel):
    record: dict
    proof: List[dict]
    root: str


class PorVerifyResponse(BaseModel):
    verified: bool


class AiSummary(BaseModel):
    summary: str
    generated_from: List[str]
