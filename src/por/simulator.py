"""
Reserve simulator, used only when no attestation is available for a coin.

Liabilities are the real on-chain circulating supply; reserves and their
custody breakdown are synthetic. Snapshots are flagged is_mock=True and the
scorer ignores their coverage.
"""

from __future__ import annotations

import random
from datetime import datetime

# Indicative buckets/weights only; not any issuer's real composition.
BUCKET_WEIGHTS = {
    "cash_and_deposits": 0.10,
    "us_treasury_bills": 0.70,
    "reverse_repo": 0.12,
    "other_investments": 0.08,
}
BASE_COVERAGE = {"tether": 1.04, "usd-coin": 1.03, "dai": 1.5}
CUSTODIANS = 4


def simulate_reserves(coin: str, liabilities: float, at: datetime, previous_coverage: float | None = None) -> dict:
    base = BASE_COVERAGE.get(coin, 1.02)
    prev = previous_coverage if previous_coverage else base
    # Mean-reverting random walk around the base coverage.
    coverage = max(prev + 0.2 * (base - prev) + random.gauss(0, 0.002), 0.9)
    reserves = liabilities * coverage
    composition = {k: round(reserves * w, 2) for k, w in BUCKET_WEIGHTS.items()}
    records = [
        {
            "coin": coin,
            "account": f"{coin}-custodian-{i + 1}",
            "bucket": bucket,
            "amount_usd": round(amount / CUSTODIANS, 2),
            "as_of": at.isoformat(),
        }
        for bucket, amount in composition.items()
        for i in range(CUSTODIANS)
    ]
    return {"total_reserves": round(reserves, 2), "composition": composition, "records": records}
