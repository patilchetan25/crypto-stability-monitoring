# Stablecoin Risk Monitor

Live risk monitoring for **USDT, USDC and DAI** with explainable risk scores and Merkle-based proof-of-reserves verification.

The dashboard answers one question: **is any stablecoin I hold at risk of depegging or being under-reserved right now?**

**Live:** https://crypto-stability-monitoring-chetz.streamlit.app/

![Overview](docs/images/overview.png)

This is a monitoring tool, **not** a trading bot and **not** financial advice.

## Features
- **Three independent price sources:** CoinGecko, DefiLlama, and Chainlink on-chain oracles. The consensus price is the median, and the dashboard alerts when the sources diverge.
- **Composite risk score (0–100):**
  - Factors: peg, reserve coverage, volatility, liquidity, and source divergence.
  - The breakdown shows how much each factor contributed.
  - Weights are versioned in [`params.yaml`](params.yaml).
- **Backtested on real depegs:**
  - USDC (SVB, Mar 2023) was flagged 4 h *before* it crossed 1%.
  - DAI was flagged at onset.
  - Calm periods had 0% false HIGH.
  - The gate is enforced in CI.
- **Proof of reserves:**
  - Each reserve snapshot is committed to an RFC 6962 Merkle root, with leaf/node domain separation and no duplicate-leaf ambiguity.
  - You can verify any record's inclusion in the UI or through the API.
- **Alerts** on risk-level changes, source divergence and reserve anomalies. They go to Discord or Telegram if configured.
- **Dashboard design:**
  - Insight-first chart titles and a colorblind-safe palette.
  - Light and dark themes, and a mobile layout.
  - Staleness is always visible.

| Proof of Reserves | Methodology & backtest |
|---|---|
| ![PoR](docs/images/proof-of-reserves.png) | ![Methodology](docs/images/methodology.png) |

## Architecture
```mermaid
flowchart LR
  CG[CoinGecko] & DL[DefiLlama] & CL[Chainlink] & AT[Attestations CSV] --> W[Worker]
  W --> RS[Risk scorer v1] & POR[PoR + Merkle]
  RS & POR --> DB[(SQLite / Postgres)]
  RS --> AL[Discord / Telegram]
  DB --> UI[Streamlit dashboard] & API[FastAPI /v1]
```
The full design is in [docs/design/HLD.md](docs/design/HLD.md) and [docs/design/LLD.md](docs/design/LLD.md).

## Quick start (local, no Docker)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # optional: OpenAI key, alert webhooks
streamlit run app/app.py      # with SQLite, the UI collects data itself
```

## Docker (full stack)
```bash
docker compose up --build
# UI   http://localhost:8501
# API  http://localhost:8000/docs
```
This runs Postgres, the collector worker (every 60 s), the read-only UI and the API.

## Production (Streamlit Community Cloud)
1. Create a free Postgres database (e.g. [Neon](https://neon.tech)).
2. In **Streamlit Cloud → App settings → Secrets**, add:
   ```toml
   DATABASE_URL = "postgresql://..."
   UI_SELF_COLLECT = "false"
   ```
3. In **GitHub → Settings → Secrets and variables → Actions**:
   - add the secret `DATABASE_URL`
   - optionally add `OPENAI_API_KEY`, `DISCORD_WEBHOOK_URL`, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`
   - add the variable `COLLECT_ENABLED=true`

   [`collect.yml`](.github/workflows/collect.yml) then runs one collection cycle every 5 minutes.

Without these settings the app still works: it collects on page load into ephemeral SQLite.

## Real reserve data
Issuers publish reserves as PDF reports, not APIs. Transcribe figures into [`data/reference/attestations.csv`](data/reference/attestations.csv):
```csv
coin,attested_at,total_reserves,total_liabilities,composition_json,source_url
tether,2025-12-31,<reserves>,<liabilities>,"{""us_treasury_bills"": <amt>, ""cash_and_deposits"": <amt>}",<link to report>
```
Coins without a row use **simulated** reserves around the real on-chain supply. The UI flags these, and they are never used in the score.

## Commands
```bash
python -m src.worker --once                # one collection cycle
python -m src.worker                       # loop every WORKER_INTERVAL_SEC
uvicorn src.api.main:app --reload          # API
pytest -q                                  # tests incl. backtest gate
ruff check . && ruff format --check .      # lint
python scripts/fetch_backtest_data.py      # refresh backtest price history
```

## API
| Endpoint | Description |
|---|---|
| `GET /health` | Status and data freshness |
| `GET /v1/coins/{coin}/latest` | Latest prices per source, score and coverage (503 if stale) |
| `GET /v1/coins/{coin}/history?range=24h\|7d\|30d` | Score history |
| `GET /v1/por/{coin}/latest` | Merkle root and reserve records |
| `POST /v1/por/verify` | Verify `{record, proof, root}` |
| `GET /v1/alerts?since=` | Recent alerts |

`coin` is one of `tether`, `usd-coin`, `dai`.

## Project structure
```text
app/            Streamlit UI (app.py, data.py, components/)
src/
  sources/      CoinGecko, DefiLlama, Chainlink, attestations
  risk/         features, scorer, backtest
  por/          Merkle tree, snapshot engine, simulator
  storage/      SQLAlchemy repository
  alerts/       Discord / Telegram notifier
  api/          FastAPI service
  worker.py     collection pipeline
data/
  reference/    issuer attestations (manual)
  backtest/     historical price windows for the backtest gate
docker/         Dockerfile
docs/design/    HLD and LLD
tests/
params.yaml     versioned scorer parameters
```

## Limitations
- Reserves are simulated unless attestations are loaded. Attestations lag by weeks; on-chain supply is live.
- With free-tier APIs, production data refreshes about every 5 minutes.
- The backtest uses hourly aggregated prices, where only the peg and volatility factors exist historically. Exchange-level wicks (e.g. USDT's ~5% dip in May 2022) do not appear in this data.
