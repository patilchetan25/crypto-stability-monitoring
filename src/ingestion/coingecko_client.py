"""
Simple CoinGecko client for stablecoin market snapshots.
"""

from __future__ import annotations

import os
from typing import Dict, List

import requests

COINGECKO_API_BASE = os.getenv("COINGECKO_API_BASE", "https://api.coingecko.com/api/v3")

# CoinGecko coin IDs for the three stablecoins we track
STABLECOIN_IDS = ["tether", "usd-coin", "dai"]


def fetch_market_data(vs_currency: str = "usd") -> List[Dict]:
    """
    Fetch market data for the tracked stablecoins.

    Returns a list of dicts with key fields:
    id, symbol, current_price, market_cap, total_volume, price_change_percentage_24h, last_updated
    """
    endpoint = f"{COINGECKO_API_BASE}/coins/markets"
    params = {
        "vs_currency": vs_currency,
        "ids": ",".join(STABLECOIN_IDS),
        "order": "market_cap_desc",
        "per_page": len(STABLECOIN_IDS),
        "page": 1,
        "sparkline": "false",
        "price_change_percentage": "24h",
    }

    resp = requests.get(endpoint, params=params, timeout=10)
    resp.raise_for_status()
    data = resp.json()

    # Keep only a small set of fields to simplify downstream processing
    cleaned = []
    for row in data:
        cleaned.append(
            {
                "id": row.get("id"),
                "symbol": row.get("symbol"),
                "name": row.get("name"),
                "current_price": row.get("current_price"),
                "market_cap": row.get("market_cap"),
                "total_volume": row.get("total_volume"),
                "price_change_percentage_24h": row.get("price_change_percentage_24h"),
                "last_updated": row.get("last_updated"),
            }
        )
    return cleaned


__all__ = ["fetch_market_data", "STABLECOIN_IDS"]
