"""
Chainlink <SYMBOL>/USD price feeds on Ethereum mainnet, read via a public RPC.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from src import settings
from src.domain.models import MarketTick
from src.settings import Coin
from src.sources.base import request_json

LATEST_ROUND_DATA = "0xfeaf968c"  # latestRoundData() selector
FEED_DECIMALS = 8  # all Chainlink X/USD feeds use 8 decimals


def decode_latest_round_data(result_hex: str) -> tuple[float, datetime]:
    """Return (answer, updatedAt) from the ABI-encoded latestRoundData() result."""
    raw = bytes.fromhex(result_hex.removeprefix("0x"))
    if len(raw) < 160:
        raise ValueError("latestRoundData result too short")
    words = [raw[i : i + 32] for i in range(0, 160, 32)]
    answer = int.from_bytes(words[1], "big", signed=True)
    updated_at = int.from_bytes(words[3], "big")
    return answer / 10**FEED_DECIMALS, datetime.fromtimestamp(updated_at, tz=UTC)


class ChainlinkSource:
    name = "chainlink"

    def fetch_prices(self, coins: Sequence[Coin]) -> list[MarketTick]:
        batch = [
            {"jsonrpc": "2.0", "id": i, "method": "eth_call", "params": [{"to": c.chainlink_feed, "data": LATEST_ROUND_DATA}, "latest"]}
            for i, c in enumerate(coins)
        ]
        responses = request_json("POST", settings.ETH_RPC_URL, json=batch)
        by_id = {r["id"]: r for r in responses}
        ticks = []
        for i, coin in enumerate(coins):
            result = by_id.get(i, {}).get("result")
            if not result:
                continue
            price, updated_at = decode_latest_round_data(result)
            if price > 0:
                ticks.append(MarketTick(coin=coin.id, source=self.name, price=price, event_time=updated_at))
        return ticks
