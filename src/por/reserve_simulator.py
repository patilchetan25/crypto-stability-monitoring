"""
Live-like reserve simulation for USDT/USDC/DAI when issuer APIs are unavailable.
"""

from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Dict

COINS = ["tether", "usd-coin", "dai"]
ASSET_BUCKETS = ["cash", "treasury_bills", "btc_collateral", "eth_collateral", "commercial_paper"]


def _base_state() -> Dict[str, Dict]:
    return {
        "tether": {"liabilities": 112_000_000_000.0, "coverage": 1.011},
        "usd-coin": {"liabilities": 38_000_000_000.0, "coverage": 1.018},
        "dai": {"liabilities": 5_200_000_000.0, "coverage": 1.028},
    }


def _composition(total_reserves: float) -> Dict[str, float]:
    weights = {
        "cash": 0.23,
        "treasury_bills": 0.42,
        "btc_collateral": 0.14,
        "eth_collateral": 0.11,
        "commercial_paper": 0.10,
    }
    return {k: round(total_reserves * v, 2) for k, v in weights.items()}


def simulate_coin_snapshot(coin: str, previous: Dict | None = None, inject_anomaly: bool = False) -> Dict:
    base = _base_state()[coin]
    now = datetime.now(timezone.utc).isoformat()

    has_prev = previous is not None
    prev_liab = float(previous.get("total_liabilities")) if has_prev else base["liabilities"]
    prev_res = float(previous.get("total_reserves")) if has_prev else base["liabilities"] * base["coverage"]

    liab_noise = random.uniform(-0.0018, 0.0018)
    res_noise = random.uniform(-0.0025, 0.0025)
    liabilities = max(prev_liab * (1 + liab_noise), 1_000_000.0)
    reserves = max(prev_res * (1 + res_noise), 1_000_000.0)

    if inject_anomaly and random.random() < 0.2:
        reserves *= random.uniform(0.93, 0.97)

    wallets = [
        {"account": f"{coin}_wallet_hot", "asset": "USD", "balance": reserves * 0.22, "timestamp": now},
        {"account": f"{coin}_wallet_cold", "asset": "USD", "balance": reserves * 0.34, "timestamp": now},
        {"account": f"{coin}_custodian_1", "asset": "USDC", "balance": reserves * 0.16, "timestamp": now},
        {"account": f"{coin}_custodian_2", "asset": "USDT", "balance": reserves * 0.14, "timestamp": now},
        {"account": f"{coin}_custodian_3", "asset": "DAI", "balance": reserves * 0.14, "timestamp": now},
    ]

    return {
        "coin": coin,
        "verified_timestamp": now,
        "total_reserves": round(reserves, 2),
        "total_liabilities": round(liabilities, 2),
        "reserve_composition": _composition(reserves),
        "wallet_records": wallets,
        "is_mock": 1,
        "source": "simulated_attestation",
    }
