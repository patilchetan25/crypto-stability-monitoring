"""
FastAPI app exposing metrics, risk scores, PoR verification, and a placeholder AI summary.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

import pandas as pd
from fastapi import FastAPI, HTTPException

from src.api.schemas import AiSummary, Metric, PorRootResponse, PorVerifyRequest, PorVerifyResponse, Risk
from src.por.merkle import hash_leaf, verify_proof
from src.ai_agent.generator import generate_summary

DATA_METRICS = Path("data/processed/metrics.parquet")
DATA_RISK = Path("data/processed/risk_scores.parquet")
POR_JSON = Path("data/processed/por_demo.json")

app = FastAPI(title="Stablecoin Risk Monitoring API", version="0.1.0")


def _require_file(path: Path) -> None:
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Required data not found: {path}")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics", response_model=List[Metric])
def get_metrics():
    _require_file(DATA_METRICS)
    df = pd.read_parquet(DATA_METRICS)
    if df.empty:
        raise HTTPException(status_code=404, detail="No metrics available.")
    latest = (
        df.sort_values("fetched_at")
        .groupby("id", as_index=False)
        .tail(1)
        .reset_index(drop=True)
    )
    return latest.to_dict(orient="records")


@app.get("/risk", response_model=List[Risk])
def get_risk():
    _require_file(DATA_RISK)
    df = pd.read_parquet(DATA_RISK)
    if df.empty:
        raise HTTPException(status_code=404, detail="No risk scores available.")
    latest = (
        df.sort_values("fetched_at")
        .groupby("id", as_index=False)
        .tail(1)
        .reset_index(drop=True)
    )
    return latest[["id", "risk_score", "risk_reasons", "fetched_at"]].to_dict(orient="records")


@app.get("/por/root", response_model=PorRootResponse)
def get_por_root():
    _require_file(POR_JSON)
    data = json.loads(POR_JSON.read_text())
    return {"root": data["root"], "record_count": len(data.get("records", []))}


@app.post("/por/verify", response_model=PorVerifyResponse)
def post_por_verify(payload: PorVerifyRequest):
    try:
        leaf = hash_leaf(payload.record)
    except Exception as exc:  # narrow enough for user input issues
        raise HTTPException(status_code=400, detail=f"Invalid record format: {exc}")
    try:
        verified = verify_proof(leaf, payload.proof, bytes.fromhex(payload.root))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Verification failed: {exc}")
    return {"verified": bool(verified)}


@app.get("/ai/summary", response_model=AiSummary)
def get_ai_summary():
    _require_file(DATA_RISK)
    df = pd.read_parquet(DATA_RISK)
    if df.empty:
        raise HTTPException(status_code=404, detail="No risk scores available.")
    latest = (
        df.sort_values("fetched_at")
        .groupby("id", as_index=False)
        .tail(1)
        .reset_index(drop=True)
    )
    summary = generate_summary(latest)
    return {"summary": summary, "generated_from": latest["id"].tolist()}


# Convenience root
@app.get("/")
def root():
    return {"message": "Stablecoin Risk Monitoring API", "endpoints": ["/metrics", "/risk", "/por/root", "/por/verify", "/ai/summary"]}
