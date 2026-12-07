"""
Collection worker: fetch sources -> validate -> score -> store -> alert.

    python -m src.worker            # loop every WORKER_INTERVAL_SEC (Docker / local)
    python -m src.worker --once     # single cycle (GitHub Actions cron)
"""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from src import settings
from src.alerts.notifier import notify
from src.domain.models import Alert, MarketTick, ReserveSnapshot, RiskScore, SourceRun
from src.por.engine import build_snapshot, detect_reserve_anomalies
from src.risk.features import ScoreInputs, consensus_price, divergence_pct, latest_volatility, peg_pct
from src.risk.scorer import WeightedScorer
from src.sources.attestations import latest_attestations
from src.sources.base import PriceSource, SupplySource
from src.sources.chainlink import ChainlinkSource
from src.sources.coingecko import CoinGeckoSource
from src.sources.defillama import DefiLlamaSource
from src.storage.repo import Repository

logger = logging.getLogger(__name__)
PRIMARY_SOURCE = "coingecko"  # carries volume/market cap and is polled every cycle


@dataclass
class CycleResult:
    ticks: list[MarketTick] = field(default_factory=list)
    scores: list[RiskScore] = field(default_factory=list)
    alerts: list[Alert] = field(default_factory=list)
    runs: list[SourceRun] = field(default_factory=list)


def default_price_sources() -> list[PriceSource]:
    return [CoinGeckoSource(), DefiLlamaSource(), ChainlinkSource()]


def _timed(name: str, fn):
    start = time.perf_counter()
    try:
        result = fn()
        return result, SourceRun(source=name, ok=True, latency_ms=int((time.perf_counter() - start) * 1000))
    except Exception as exc:  # isolate each source's failure
        logger.error("source %s failed: %s", name, exc)
        run = SourceRun(source=name, ok=False, latency_ms=int((time.perf_counter() - start) * 1000), error=str(exc)[:500])
        return None, run


def _snapshot_from_row(row) -> ReserveSnapshot:
    return ReserveSnapshot(
        coin=row["coin"],
        source=row["source"],
        total_reserves=row["total_reserves"],
        total_liabilities=row["total_liabilities"],
        circulating_supply=row["circulating_supply"],
        composition=row["composition"],
        records=row["records"],
        merkle_root=row["merkle_root"],
        attested_at=row["attested_at"],
        ingested_at=row["ingested_at"],
        is_mock=bool(row["is_mock"]),
    )


def run_once(
    repo: Repository | None = None,
    price_sources: Sequence[PriceSource] | None = None,
    supply_source: SupplySource | None = None,
    scorer: WeightedScorer | None = None,
    now: datetime | None = None,
) -> CycleResult:
    repo = repo or Repository()
    price_sources = price_sources if price_sources is not None else default_price_sources()
    supply_source = supply_source or DefiLlamaSource()
    scorer = scorer or WeightedScorer()
    now = now or datetime.now(UTC)
    cfg = scorer.p
    coins = settings.COINS
    out = CycleResult()

    # 1. Fetch all sources in parallel; each failure is isolated and recorded.
    jobs = [(s.name, lambda s=s: s.fetch_prices(coins)) for s in price_sources]
    jobs.append((f"{supply_source.name}_supply", lambda: supply_source.fetch_supply(coins)))
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        results = list(pool.map(lambda job: _timed(*job), jobs))
    supply: dict[str, float] = results[-1][0] or {}
    for ticks, _run in results[:-1]:
        out.ticks.extend(ticks or [])
    out.runs = [run for _, run in results]
    repo.add_ticks(out.ticks)
    repo.add_source_runs(out.runs)

    # 2. Reserve snapshots (attestation if available, else simulated around live supply).
    attestations = latest_attestations()
    prev_reserves = {r["coin"]: _snapshot_from_row(r) for _, r in repo.latest_reserves().iterrows()}
    reserves: dict[str, ReserveSnapshot] = {}
    for coin in coins:
        prev = prev_reserves.get(coin.id)
        snap = build_snapshot(coin.id, now, supply.get(coin.id), attestations.get(coin.id), prev)
        if snap is None:
            continue
        reserves[coin.id] = snap
        repo.add_reserve_snapshot(snap)
        if not snap.is_mock:
            for msg in detect_reserve_anomalies(snap, prev, cfg["alerts"]):
                out.alerts.append(Alert(coin=coin.id, kind="reserve_anomaly", severity="warning", message=msg, created_at=now))

    # 3. Score each coin from this cycle's prices.
    prev_scores = {r["coin"]: r for _, r in repo.latest_scores().iterrows()}
    vol_cfg = cfg["volatility"]
    for coin in coins:
        prices = [t.price for t in out.ticks if t.coin == coin.id]
        if not prices:
            logger.warning("no prices for %s this cycle; skipping score", coin.symbol)
            continue
        primary = next((t for t in out.ticks if t.coin == coin.id and t.source == PRIMARY_SOURCE), None)
        liquidity = primary.volume_24h / primary.market_cap if primary and primary.volume_24h and primary.market_cap else None
        snap = reserves.get(coin.id)
        div = divergence_pct(prices)
        inputs = ScoreInputs(
            coin=coin.id,
            at=now,
            peg_pct=peg_pct(consensus_price(prices)),
            volatility=latest_volatility(
                repo.recent_prices(coin.id, PRIMARY_SOURCE, vol_cfg["window"] + 1), vol_cfg["window"], vol_cfg["min_periods"]
            ),
            liquidity=liquidity,
            coverage=snap.coverage_ratio if snap and not snap.is_mock else None,
            divergence_pct=div,
        )
        score = scorer.score(inputs)
        repo.add_score(score)
        out.scores.append(score)

        prev = prev_scores.get(coin.id)
        if prev is not None and prev["level"] != score.level:
            severity = {"HIGH": "critical", "MEDIUM": "warning", "LOW": "info"}[score.level]
            out.alerts.append(
                Alert(
                    coin=coin.id,
                    kind="level_change",
                    severity=severity,
                    message=f"risk {prev['level']} → {score.level} (score {score.score:.0f}): {'; '.join(score.reasons)}",
                    created_at=now,
                )
            )
        if div is not None and div >= cfg["alerts"]["source_divergence_pct"]:
            last = repo.last_alert_time(coin.id, "source_divergence")
            if last is None or now - last >= timedelta(minutes=cfg["alerts"]["dedupe_minutes"]):
                out.alerts.append(
                    Alert(
                        coin=coin.id,
                        kind="source_divergence",
                        severity="warning",
                        message=f"price sources disagree by {div:.2f}%",
                        created_at=now,
                    )
                )

    # 4. Persist and deliver alerts.
    for a in out.alerts:
        repo.add_alert(a)
    notify(out.alerts)
    logger.info("cycle done: %d ticks, %d scores, %d alerts", len(out.ticks), len(out.scores), len(out.alerts))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Stablecoin risk collection worker")
    parser.add_argument("--once", action="store_true", help="run a single cycle and exit")
    parser.add_argument("--interval", type=int, default=settings.WORKER_INTERVAL_SEC)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    repo = Repository()
    if args.once:
        run_once(repo)
        return
    while True:
        try:
            run_once(repo)
        except Exception:
            logger.exception("cycle failed")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
