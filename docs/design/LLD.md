# Low-Level Design: Stablecoin Risk Monitor

## Modules
```
src/
  settings.py          tracked coins, env config, params.yaml loader
  domain/models.py     MarketTick, ReserveSnapshot, RiskScore, Alert, SourceRun (pydantic, UTC-normalized)
  sources/
    base.py            PriceSource / SupplySource protocols, request_json (retry + jitter)
    coingecko.py       price, 24h volume, market cap
    defillama.py       aggregated price, circulating supply, hourly history (backtest)
    chainlink.py       latestRoundData() via JSON-RPC batch
    attestations.py    latest issuer attestation per coin from CSV
  por/
    merkle.py          RFC 6962 tree: 0x00 leaf / 0x01 node prefixes, odd node promoted
    engine.py          build_snapshot (attestation > simulation), detect_reserve_anomalies
    simulator.py       synthetic reserves around real supply (is_mock=True)
  risk/
    features.py        ScoreInputs + feature helpers shared by the worker and the backtest
    scorer.py          WeightedScorer (v1)
    backtest.py        historical windows, detection lag / false-alert metrics
  storage/repo.py      Repository over SQLAlchemy Core (SQLite or Postgres)
  alerts/notifier.py   Discord / Telegram delivery; never raises
  worker.py            run_once() orchestration + CLI (--once | loop)
  api/main.py          FastAPI /v1
  ai_agent/generator.py LLM summary with deterministic fallback
app/
  app.py               layout: filters, status banner, KPI cards, tabs, footer
  data.py              cached read-only loaders, self-collect
  components/          kpi_card, charts (each returns insight title + figure), format
```

**SOLID notes**
- Each source has one job (single responsibility).
- New sources plug in through protocols without touching the worker (open/closed).
- The worker depends on abstractions (`PriceSource`, `Repository`) that tests replace with fakes (dependency inversion).

## Design patterns
| Pattern | Where | Why |
|---|---|---|
| Strategy / Protocol | `sources/base.py` | Swap or add data sources. Tests inject fakes. |
| Repository | `storage/repo.py` | Hides SQL. The same code runs on SQLite and Postgres. |
| Adapter | each `sources/*.py` | Normalizes a vendor payload into `MarketTick`. |
| Template-ish pipeline | `worker.run_once` | Fixed sequence: fetch → validate → snapshot → score → alert. |
| Config-as-data | `params.yaml` | Scorer weights and thresholds are versioned, and every score stores `scorer_version`. |

## Database schema
```sql
market_ticks(id PK, coin, source, price, volume_24h, market_cap, event_time, ingested_at)
  UNIQUE(coin, source, event_time)             -- idempotent inserts
  INDEX ix_ticks_coin_time(coin, event_time)

reserve_snapshots(id PK, coin, source, total_reserves, total_liabilities, circulating_supply,
  coverage_ratio, composition_json, records_json, merkle_root, attested_at, ingested_at, is_mock)
  INDEX ix_reserves_coin_time(coin, ingested_at)

risk_scores(id PK, coin, score, level, confidence, factors_json, reasons_json, scorer_version, computed_at)
  INDEX ix_scores_coin_time(coin, computed_at)

alerts(id PK, coin, kind, severity, message, created_at)
  INDEX ix_alerts_time(created_at)

source_runs(id PK, source, ok, latency_ms, error, ran_at)
  INDEX ix_runs_time(ran_at)
```
- All timestamps are UTC.
- JSON is stored as text, for portability across SQLite and Postgres.
- Tables are created on start with `metadata.create_all`.

## Risk scorer (v1)
- Formula: `score = Σ wᵢ·fᵢ / Σ wᵢ × 100` over the factors that are available. Weights: peg 40, coverage 25, volatility 15, liquidity 10, divergence 10.
- Normalization:
  - `f_peg = |dev|/1%`
  - `f_cov = (1.02 − cov)/(1.02 − 0.97)`
  - `f_vol = σ/0.01`
  - `f_liq = (0.5% − v/mcap)/0.5%`
  - `f_div = spread/0.5%`
  - Each factor is clipped to [0, 1].
- Critical floor: if |peg| ≥ 1% or real coverage < 1.0, then score ≥ 75.
- Levels: LOW < 30 ≤ MEDIUM < 60 ≤ HIGH.
- Confidence is LOW when coverage is missing or two or more factors are missing.
- **Backtest gate** (CI), run on hourly DefiLlama history:
  - Depeg windows: the score must reach HIGH no more than 1 h after the first ≥ 1% deviation.
  - Calm windows: at most 2% of samples may be HIGH.
  - Current results:
    - USDC (SVB, Mar 2023) was flagged 4 h *before* the 1% onset.
    - DAI (Mar 2023) was flagged at the onset.
    - Calm windows had 0% false HIGH.

## API contract (`/v1`)
| Method | Path | Success | Errors |
|---|---|---|---|
| GET | `/health` | `{status, last_update, stale}` | – |
| GET | `/v1/coins/{coin}/latest` | latest tick per source + score + coverage | 404 unknown coin, 503 `{detail, stale_since}` when data is older than 15 min |
| GET | `/v1/coins/{coin}/history?range=24h\|7d\|30d` | `[{time, score, level}]` | 404, 422 bad range |
| GET | `/v1/por/{coin}/latest` | root, records, coverage, `is_mock` | 404 |
| POST | `/v1/por/verify` | `{verified: bool}` | 422 malformed root/proof |
| GET | `/v1/alerts?since=` | `[{coin, kind, severity, message, created_at}]` | 422 bad timestamp |

## Sequence: worker cycle
```mermaid
sequenceDiagram
  participant S as Scheduler (cron / loop)
  participant W as worker.run_once
  participant P as Price sources
  participant D as DefiLlama supply
  participant R as Repository
  participant N as Notifier
  S->>W: trigger
  par parallel fetch
    W->>P: fetch_prices(coins)
    W->>D: fetch_supply(coins)
  end
  W->>R: add_ticks, add_source_runs
  W->>R: latest_reserves (previous)
  W->>R: add_reserve_snapshot (Merkle root)
  W->>R: latest_scores (previous), recent_prices
  W->>W: WeightedScorer.score(ScoreInputs)
  W->>R: add_score
  alt level changed / divergence / reserve anomaly
    W->>R: add_alert
    W->>N: notify
  end
```

## Sequence: verify a record's inclusion
```mermaid
sequenceDiagram
  participant U as User (UI or API client)
  participant A as App / API
  participant M as merkle.py
  U->>A: record + proof + root
  A->>M: hash_leaf(record) = SHA256(0x00 || json)
  loop each proof step
    M->>M: SHA256(0x01 || left || right)
  end
  M-->>A: computed == root ?
  A-->>U: verified true/false
```

## Edge cases and validation
| Case | Handling |
|---|---|
| Source returns a bad or non-positive price | pydantic `price > 0` rejects it, and the source run is marked failed |
| Duplicate ticks (cron overlap, unchanged oracle) | ignored by the UNIQUE constraint |
| Oracle tick hours old but still current | `latest_ticks` takes the newest per source without a time window |
| Too few samples for volatility | factor missing, weights rescaled |
| Supply of 0 or missing | `total_liabilities > 0` is enforced; no snapshot is built without liabilities |
| Single-leaf Merkle tree | root = leaf hash, empty proof |
| Odd leaf count | the odd node is promoted, so `[a,b,c]` and `[a,b,c,c]` have different roots |
| Naive datetimes from SQLite | normalized to UTC on read |
| Neon `postgres://` URL | rewritten to `postgresql+psycopg://` |
