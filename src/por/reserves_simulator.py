"""
Simulated reserve dataset for proof-of-reserves demo.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import List


@dataclass
class ReserveRecord:
    account: str
    asset: str
    balance: float
    timestamp: str


def generate_sample_reserves(n: int = 5, asset: str = "USD") -> List[ReserveRecord]:
    """Create n pseudo-reserve records."""
    base = 100_000_000  # base balance in smallest units for demo purposes
    records: List[ReserveRecord] = []
    for i in range(n):
        records.append(
            ReserveRecord(
                account=f"custodian_{i+1}",
                asset=asset,
                balance=base + (i * 5_000_000),
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        )
    return records


def to_dicts(records: List[ReserveRecord]):
    return [asdict(r) for r in records]


__all__ = ["ReserveRecord", "generate_sample_reserves", "to_dicts"]
