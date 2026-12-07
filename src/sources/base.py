"""
Source contracts and a shared HTTP helper with retry + jitter.
"""

from __future__ import annotations

import random
import time
from collections.abc import Sequence
from typing import Protocol

import requests

from src import settings
from src.domain.models import MarketTick
from src.settings import Coin


class PriceSource(Protocol):
    name: str

    def fetch_prices(self, coins: Sequence[Coin]) -> list[MarketTick]: ...


class SupplySource(Protocol):
    name: str

    def fetch_supply(self, coins: Sequence[Coin]) -> dict[str, float]: ...


def request_json(method: str, url: str, *, retries: int = 3, backoff: float = 1.0, **kwargs):
    """HTTP request returning parsed JSON. Retries transient failures with jittered backoff."""
    kwargs.setdefault("timeout", settings.HTTP_TIMEOUT_SEC)
    for attempt in range(retries):
        try:
            resp = requests.request(method, url, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            retryable = status is None or status == 429 or status >= 500
            if not retryable or attempt == retries - 1:
                raise
            time.sleep(backoff * (2**attempt) + random.uniform(0, backoff))
    raise RuntimeError("unreachable")
