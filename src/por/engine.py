"""
Proof-of-reserves engine: builds a Merkle-committed reserve snapshot per coin
and flags reserve anomalies against the previous snapshot.
"""

from __future__ import annotations

from datetime import datetime

from src.domain.models import ReserveSnapshot
from src.por.merkle import root_hex
from src.por.simulator import simulate_reserves
from src.sources.attestations import Attestation


def attestation_records(att: Attestation) -> list[dict]:
    return [
        {"coin": att.coin, "bucket": bucket, "amount_usd": amount, "as_of": att.attested_at.isoformat()}
        for bucket, amount in sorted(att.composition.items())
    ] or [{"coin": att.coin, "bucket": "total", "amount_usd": att.total_reserves, "as_of": att.attested_at.isoformat()}]


def build_snapshot(
    coin: str,
    at: datetime,
    supply: float | None,
    attestation: Attestation | None,
    previous: ReserveSnapshot | None = None,
) -> ReserveSnapshot | None:
    """Prefer a real attestation; otherwise simulate around live supply. None if neither is possible."""
    if attestation is not None:
        records = attestation_records(attestation)
        return ReserveSnapshot(
            coin=coin,
            source="attestation",
            total_reserves=attestation.total_reserves,
            total_liabilities=attestation.total_liabilities,
            circulating_supply=supply,
            composition=attestation.composition,
            records=records,
            merkle_root=root_hex(records),
            attested_at=attestation.attested_at,
            is_mock=False,
        )

    liabilities = supply or (previous.total_liabilities if previous else None)
    if not liabilities:
        return None
    prev_cov = previous.coverage_ratio if previous and previous.is_mock else None
    sim = simulate_reserves(coin, liabilities, at, prev_cov)
    return ReserveSnapshot(
        coin=coin,
        source="simulated",
        total_reserves=sim["total_reserves"],
        total_liabilities=liabilities,
        circulating_supply=supply,
        composition=sim["composition"],
        records=sim["records"],
        merkle_root=root_hex(sim["records"]),
        attested_at=at,
        is_mock=True,
    )


def detect_reserve_anomalies(current: ReserveSnapshot, previous: ReserveSnapshot | None, cfg: dict) -> list[str]:
    if previous is None or previous.total_reserves <= 0:
        return []
    delta_pct = (current.total_reserves - previous.total_reserves) / previous.total_reserves * 100
    out = []
    if delta_pct <= -cfg["reserve_drop_pct"]:
        out.append(f"reserves dropped {delta_pct:.1f}% since last snapshot")
    if delta_pct >= cfg["reserve_spike_pct"]:
        out.append(f"reserves jumped {delta_pct:.1f}% since last snapshot")
    if previous.coverage_ratio >= 1.0 > current.coverage_ratio:
        out.append(f"coverage fell below 1.0 ({current.coverage_ratio:.3f})")
    return out
