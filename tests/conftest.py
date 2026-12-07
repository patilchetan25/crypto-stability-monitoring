from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.domain.models import MarketTick  # noqa: E402
from src.storage.repo import Repository, make_engine  # noqa: E402

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def repo(tmp_path) -> Repository:
    return Repository(make_engine(f"sqlite:///{tmp_path / 'test.db'}"))


@pytest.fixture(autouse=True)
def no_attestations(tmp_path, monkeypatch):
    monkeypatch.setattr("src.settings.ATTESTATIONS_PATH", tmp_path / "missing.csv")


@pytest.fixture(autouse=True)
def no_alert_delivery(monkeypatch):
    monkeypatch.setattr("src.settings.DISCORD_WEBHOOK_URL", "")
    monkeypatch.setattr("src.settings.TELEGRAM_BOT_TOKEN", "")


class FakePriceSource:
    def __init__(self, name: str, prices: dict[str, float], volume: float | None = None, mcap: float | None = None):
        self.name, self.prices, self.volume, self.mcap = name, prices, volume, mcap
        self.calls = 0

    def fetch_prices(self, coins):
        self.calls += 1
        return [
            MarketTick(
                coin=c.id,
                source=self.name,
                price=self.prices[c.id],
                volume_24h=self.volume,
                market_cap=self.mcap,
                event_time=datetime.now(UTC),
            )
            for c in coins
            if c.id in self.prices
        ]


class FailingSource:
    name = "broken"

    def fetch_prices(self, coins):
        raise ConnectionError("boom")


class FakeSupplySource:
    name = "fake"

    def __init__(self, supply: dict[str, float]):
        self.supply = supply

    def fetch_supply(self, coins):
        return self.supply
