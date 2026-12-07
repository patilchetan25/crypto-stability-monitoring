# High-Level Design: Stablecoin Risk Monitor

## Purpose
A dashboard that answers one question: **is any tracked stablecoin (USDT, USDC, DAI) at risk of depegging or being under-reserved right now?**

- **Audience:** crypto risk analysts and treasury users who hold stablecoins.
- **Archetype:** real-time monitoring, refreshed every 60 s in the UI.

## Requirements

### Functional
- Collect prices from three independent sources: CoinGecko, DefiLlama and Chainlink.
- Collect live circulating supply from DefiLlama.
- Compute a 0–100 composite risk score per coin with explainable factor contributions.
- Track reserve coverage. Use real figures when an issuer attestation is loaded; otherwise run a clearly labelled simulation.
- Commit each reserve snapshot to a Merkle root (RFC 6962), so anyone can verify that a record is included.
- Raise alerts on:
  - risk-level changes
  - divergence between price sources
  - anomalies in real reserves
- Deliver alerts to Discord or Telegram when configured.
- Serve a read-only Streamlit dashboard and a FastAPI REST API over the same store.

### Non-functional
| Concern | Target |
|---|---|
| Users | fewer than 50 at the same time |
| Freshness | 5 min in production (GitHub Actions cron); 60 s locally |
| Dashboard load | p95 under 2 s (cached reads, `ttl=60s`) |
| Storage | about 3 coins × 3 sources × 288 cycles/day ≈ 2.6k ticks/day, well under 50 MB/year |
| Cost | free tiers only: Streamlit Community Cloud, Neon Postgres, GitHub Actions |
| Availability | best effort; staleness is always visible in the UI |

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    CG[CoinGecko<br/>price, volume, mcap]
    DL[DefiLlama<br/>price, supply]
    CL[Chainlink oracle<br/>via public RPC]
    AT[Attestations CSV<br/>manual]
  end
  W[Worker<br/>src/worker.py] --> CG & DL & CL & AT
  W --> V[Pydantic validation]
  V --> RS[WeightedScorer v1<br/>params.yaml]
  V --> POR[PoR engine<br/>Merkle RFC 6962]
  RS & POR --> DB[(SQLite / Postgres)]
  RS --> AL[Notifier<br/>Discord / Telegram]
  DB --> UI[Streamlit dashboard<br/>read-only]
  DB --> API[FastAPI /v1]
```

### Deployment
| Environment | Worker | Database | UI | API |
|---|---|---|---|---|
| Production | GitHub Actions cron `*/5`, `python -m src.worker --once` | Neon Postgres | Streamlit Community Cloud | not deployed |
| Local (Docker) | `worker` container, loops every 60 s | `postgres:16` container | `ui` container :8501 | `api` container :8000 |
| Local (bare) | the UI runs a cycle itself when data is stale (`UI_SELF_COLLECT=auto`) | SQLite | `streamlit run` | `uvicorn` |

## Key data flow (one worker cycle)
1. Fetch all price sources and the supply source in parallel. Each fetch has a timeout and retries with jittered backoff. A failure is isolated to its source and recorded in `source_runs`.
2. Validate the results into `MarketTick` models and insert them. Duplicates are ignored through `UNIQUE(coin, source, event_time)`.
3. Build a reserve snapshot per coin from an attestation, or from a simulation around the live supply. Merkle-commit it and store it.
4. Score each coin:
   - consensus price = median across sources
   - divergence = spread across sources
   - volatility from recent CoinGecko ticks
   - liquidity = volume / market cap
   - coverage from real attestations only
5. Compare with the previous level. A change raises an alert. Divergence alerts are deduplicated within a 60-minute window.
6. Persist the alerts and deliver them.

## Trade-offs
- **Separate worker instead of threads inside Streamlit.** The UI is stateless and read-only, and a collector crash no longer takes the UI down. The cost is a second process. Self-collect mode keeps the zero-setup local experience.
- **SQL instead of NoSQL.** The data is small, relational time series. SQLAlchemy Core makes SQLite and Postgres interchangeable.
- **Polling instead of streaming (Kafka).** The load is tiny and the sources are REST/RPC only.
- **Eventual consistency.** The UI always shows "data as of" and a stale banner, so a 5-minute lag is acceptable.
- **A deterministic baseline scorer instead of ML.** It is explainable, testable, and gated by a backtest. An ML anomaly layer can be added later as the `anomaly` factor.

## Failure modes
| Failure | Behaviour |
|---|---|
| One source down | The other sources still score. The run is recorded as failed and the footer shows "○ down". |
| All price sources down | No new scores. After 15 min the UI shows a stale banner and the API returns 503 with `stale_since`. |
| Sources disagree by 0.3% or more | `source_divergence` alert, deduplicated hourly. |
| No attestation loaded | Reserves are simulated, flagged `is_mock` and labelled in the UI, and excluded from the score (confidence LOW). |
| Worker dead | Stale banner, `/health` reports `stale: true`. |
| Alert webhook down | The failure is logged. The cycle still completes. |

## Scaling plan
- More coins: add a `Coin` entry in `src/settings.py`.
- More sources: implement the `PriceSource` / `SupplySource` protocol.
- Higher frequency: move the worker from the cron job to an always-on container (Render, Fly.io) and keep the Postgres store.
- Many readers: put a cache (e.g. Redis) in front of the API. The UI is already cached per process.
