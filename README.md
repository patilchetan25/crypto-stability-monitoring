# AI-Assisted Stablecoin Risk Monitoring and Merkle-Based Proof-of-Reserves Verification Framework

## Overview
This project is a local, real-time monitoring system for USDT, USDC, and DAI.

It combines:
- live market monitoring (price, peg deviation, volatility)
- event-driven Proof-of-Reserves (PoR) verification with Merkle roots
- reserve coverage and anomaly analytics
- AI-generated risk summaries

This is **not** a trading bot and does **not** provide financial advice.

## Key Capabilities
- Continuous market ingestion from CoinGecko
- Continuous PoR event ingestion (live simulation fallback when direct issuer APIs are unavailable)
- Independent reserve/liability states per coin (`tether`, `usd-coin`, `dai`)
- Coverage ratio tracking: `coverage_ratio = total_reserves / total_liabilities`
- Coverage risk levels:
  - `< 1.0` -> `HIGH RISK`
  - `1.0-1.02` -> `MEDIUM RISK`
  - `> 1.02` -> `HEALTHY`
- Merkle metadata per PoR event:
  - `snapshot_id`
  - `verified_timestamp`
  - `merkle_root`
  - inclusion proof
- Historical trend charts and anomaly alerts
- Fault-tolerant risk engine with schema normalization and fallback logic

## Architecture
### Market Pipeline
- `src/data_fetcher.py` -> fetches live market prices
- `src/storage.py` -> persists market snapshots to SQLite (`data/live.db`)
- `src/metrics.py` -> computes rolling metrics
- `src/risk_engine.py` -> resilient risk scoring and fallback handling
- `src/scheduler.py` -> background market collector

### PoR Pipeline
- `src/por/reserve_fetcher.py` -> reserved for real issuer/API integration
- `src/por/reserve_simulator.py` -> dynamic reserve simulation per coin
- `src/por/merkle_verifier.py` -> Merkle root/proof generation and verification
- `src/por/por_engine.py` -> event-driven PoR cycle orchestration
- `src/por/historical_storage.py` -> persistent PoR event storage (`data/por_live.db`)
- `src/por/collector.py` -> background PoR collector

### UI + AI
- `app/app.py` -> Streamlit dashboard (live charts, PoR analytics, alerts)
- `src/ai_agent/generator.py` -> AI/deterministic risk summary generation

## Data Stores
- `data/live.db` -> market snapshots
- `data/por_live.db` -> PoR event snapshots
- `data/raw/`, `data/processed/` -> script outputs and intermediate artifacts

## Quick Start
```bash
cd "/Users/chetz/Desktop/Stablecoin Risk and Proof-of-Reserves Moni sys"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Optional AI key:
```bash
cp .env.example .env
# set OPENAI_API_KEY in .env if you want LLM summaries
```

Run dashboard:
```bash
streamlit run app/app.py
```

## Useful Commands
Run tests:
```bash
python -m pytest -q
```

Compile check:
```bash
python -m compileall app src scripts tests
```

Run PoR demo snapshot generator:
```bash
python scripts/por_demo.py --count 6 --prove-index 0 --liabilities 520000000 --output data/processed/por_demo.json
```

## Dashboard Sections
- Live market status and refresh window
- Latest risk cards (always rendered for USDT/USDC/DAI)
- Price / peg deviation / rolling volatility charts
- PoR verification panel with per-coin coverage metrics
- Reserve coverage trend and reserve trend charts
- Reserve asset composition
- Real-time anomaly alerts
- Snapshot history table with event metadata
- AI risk summary

## Reliability Design
- Schema normalization before risk computation to prevent `KeyError`
- Graceful fallback scoring when data is missing/partial
- Default risk labels such as `LOW CONFIDENCE` and `ESTIMATED RISK (partial dataset)`
- Deduplication and monotonic timestamp checks for PoR events
- Safe rendering defaults to avoid UI crashes

## Project Structure
```text
app/
data/
notebooks/
scripts/
src/
  ai_agent/
  analytics/
  api/
  ingestion/
  por/
  risk/
tests/
```

## Notes
- PoR is currently a **live simulation framework** unless direct issuer reserve APIs are integrated.
- Keep secrets in `.env`; do not commit credentials.

## Link
https://crypto-stability-monitoring-chetz.streamlit.app/
