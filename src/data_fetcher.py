"""
Live data fetching from CoinGecko with retries.
"""

from __future__ import annotations

import time
from typing import List

import requests

from src import config


def fetch_live_prices(max_retries: int = 3, backoff: float = 1.5) -> List[dict]:
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": config.VS_CURRENCY,
        "ids": ",".join(config.COINS),
        "order": "market_cap_desc",
        "per_page": len(config.COINS),
        "page": 1,
        "sparkline": "false",
    }
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, params=params, timeout=8)
            resp.raise_for_status()
            data = resp.json()
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            rows = []
            for row in data:
                price = row.get("current_price")
                if price is None:
                    continue
                peg_dev_pct = ((price - 1) / 1) * 100
                rows.append(
                    {
                        "coin": row.get("id"),
                        "price": price,
                        "peg_deviation_pct": peg_dev_pct,
                        "liquidity_ratio": None,
                        "reserve_ratio": None,
                        "fetched_at": now,
                        "source": "coingecko",
                        "is_mock": 0,
                    }
                )
            if rows:
                return rows
        except Exception:
            if attempt == max_retries - 1:
                raise
            time.sleep(backoff * (attempt + 1))
    return []
