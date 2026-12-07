"""
DefiLlama stablecoins API: circulating supply (on-chain liabilities) and an
independent aggregated price. Also serves historical prices for backtests.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import pandas as pd

from src.domain.models import MarketTick
from src.settings import Coin
from src.sources.base import request_json

STABLECOINS_URL = "https://stablecoins.llama.fi/stablecoins"
CHART_URL = "https://coins.llama.fi/chart/coingecko:{coin}"


class DefiLlamaSource:
    name = "defillama"

    def _assets(self, coins: Sequence[Coin]) -> dict[str, dict]:
        data = request_json("GET", STABLECOINS_URL)
        wanted = {c.id for c in coins}
        return {a["gecko_id"]: a for a in data.get("peggedAssets", []) if a.get("gecko_id") in wanted}

    def fetch_prices(self, coins: Sequence[Coin]) -> list[MarketTick]:
        now = datetime.now(UTC)
        return [
            MarketTick(coin=coin, source=self.name, price=float(a["price"]), event_time=now)
            for coin, a in self._assets(coins).items()
            if a.get("price")
        ]

    def fetch_supply(self, coins: Sequence[Coin]) -> dict[str, float]:
        return {
            coin: float(a["circulating"]["peggedUSD"])
            for coin, a in self._assets(coins).items()
            if a.get("circulating", {}).get("peggedUSD")
        }


def fetch_price_history(coin: str, start: datetime, hours: int) -> pd.DataFrame:
    """Hourly historical prices: DataFrame[timestamp (UTC), price]."""
    data = request_json(
        "GET",
        CHART_URL.format(coin=coin),
        params={"start": int(start.timestamp()), "span": hours, "period": "1h"},
    )
    prices = data["coins"][f"coingecko:{coin}"]["prices"]
    df = pd.DataFrame(prices)
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)
    return df[["timestamp", "price"]]
