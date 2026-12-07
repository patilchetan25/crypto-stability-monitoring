"""
FastAPI service over the same repository the dashboard reads.

    uvicorn src.api.main:app --reload
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from src import settings
from src.api.schemas import (
    AlertOut,
    CoinLatest,
    Coverage,
    HistoryPoint,
    PorLatest,
    PorVerifyRequest,
    PorVerifyResponse,
    Score,
    Tick,
)
from src.por.merkle import hash_leaf, verify_proof
from src.storage.repo import Repository

app = FastAPI(title="Stablecoin Risk Monitoring API", version="1.0.0")
RANGES = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}


@lru_cache(maxsize=1)
def get_repo() -> Repository:
    return Repository()


def _check_coin(coin: str) -> None:
    if coin not in settings.COIN_IDS:
        raise HTTPException(status_code=404, detail=f"unknown coin '{coin}'; expected one of {list(settings.COIN_IDS)}")


def _stale_since(repo: Repository) -> datetime | None:
    last = repo.last_update()
    if last is None or datetime.now(UTC) - last > timedelta(minutes=settings.STALE_AFTER_MIN):
        return last
    return None


@app.get("/health")
def health(repo: Repository = Depends(get_repo)):
    last = repo.last_update()
    return {"status": "ok", "last_update": last, "stale": _stale_since(repo) is not None or last is None}


@app.get("/v1/coins/{coin}/latest", response_model=CoinLatest)
def coin_latest(coin: str, repo: Repository = Depends(get_repo)):
    _check_coin(coin)
    last = repo.last_update()
    if last is None or _stale_since(repo) is not None:
        return JSONResponse(
            status_code=503,
            content={"detail": "data is stale", "stale_since": last.isoformat() if last else None},
        )
    ticks = repo.latest_ticks(coin)
    scores = repo.latest_scores(coin)
    reserves = repo.latest_reserves(coin)
    return CoinLatest(
        coin=coin,
        symbol=settings.SYMBOLS[coin],
        ticks=[Tick(**r) for r in ticks.to_dict("records")],
        score=Score(**scores.iloc[0].to_dict()) if not scores.empty else None,
        coverage=Coverage(**reserves.iloc[0].to_dict()) if not reserves.empty else None,
    )


@app.get("/v1/coins/{coin}/history", response_model=list[HistoryPoint])
def coin_history(coin: str, range: Literal["24h", "7d", "30d"] = "24h", repo: Repository = Depends(get_repo)):
    _check_coin(coin)
    since = datetime.now(UTC) - RANGES[range]
    scores = repo.scores(since=since, coin=coin)
    return [HistoryPoint(time=r["computed_at"], score=r["score"], level=r["level"]) for r in scores.to_dict("records")]


@app.get("/v1/por/{coin}/latest", response_model=PorLatest)
def por_latest(coin: str, repo: Repository = Depends(get_repo)):
    _check_coin(coin)
    df = repo.latest_reserves(coin)
    if df.empty:
        raise HTTPException(status_code=404, detail="no reserve snapshot yet")
    r = df.iloc[0].to_dict()
    return PorLatest(**r, record_count=len(r["records"]))


@app.post("/v1/por/verify", response_model=PorVerifyResponse)
def por_verify(payload: PorVerifyRequest):
    try:
        root = bytes.fromhex(payload.root.removeprefix("0x"))
        ok = verify_proof(hash_leaf(payload.record), payload.proof, root)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=f"malformed proof or root: {exc}") from exc
    return PorVerifyResponse(verified=ok)


@app.get("/v1/alerts", response_model=list[AlertOut])
def list_alerts(since: datetime | None = Query(default=None), repo: Repository = Depends(get_repo)):
    since = since or datetime.now(UTC) - timedelta(days=7)
    return [AlertOut(**r) for r in repo.alerts(since=since).to_dict("records")]
