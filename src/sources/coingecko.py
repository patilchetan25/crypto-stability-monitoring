"""
CoinGecko market data: price, 24h volume and market cap.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from src import settings
from src.domain.models import MarketTick
from src.settings import Coin
from src.sources.base import request_json


class CoinGeckoSource:
    name = "coingecko"

    def fetch_prices(self, coins: Sequence[Coin]) -> list[MarketTick]:
        data = request_json(
            "GET",
            f"{settings.COINGECKO_API_BASE}/coins/markets",
            params={"vs_currency": "usd", "ids": ",".join(c.id for c in coins), "sparkline": "false"},
        )
        now = datetime.now(UTC)
        ticks = []
        for row in data:
            if row.get("id") not in {c.id for c in coins} or not row.get("current_price"):
                continue
            updated = row.get("last_updated")
            ticks.append(
                MarketTick(
                    coin=row["id"],
                    source=self.name,
                    price=float(row["current_price"]),
                    volume_24h=row.get("total_volume"),
                    market_cap=row.get("market_cap"),
                    event_time=datetime.fromisoformat(updated.replace("Z", "+00:00")) if updated else now,
                )
            )
        return ticks
