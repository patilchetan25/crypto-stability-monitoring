"""
Central settings: tracked coins, environment-driven config and scorer params.

Environment variables (or root-level Streamlit secrets, which Streamlit exports
as env vars) override the defaults below.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Coin:
    id: str  # CoinGecko id; primary key used across the system
    symbol: str
    chainlink_feed: str  # Ethereum mainnet <SYMBOL>/USD aggregator


COINS: tuple[Coin, ...] = (
    Coin("tether", "USDT", "0x3E7d1eAB13ad0104d2750B8863b489D65364e32D"),
    Coin("usd-coin", "USDC", "0x8fFfFfd4AfB6115b954Bd326cbe7B4BA576818f6"),
    Coin("dai", "DAI", "0xAed0c38402a5d19df6E4c03F4E2DceD6e29c1ee9"),
)
COIN_IDS: tuple[str, ...] = tuple(c.id for c in COINS)
SYMBOLS: dict[str, str] = {c.id: c.symbol for c in COINS}


def _default_db_url() -> str:
    return f"sqlite:///{ROOT / 'data' / 'monitor.db'}"


DATABASE_URL = os.getenv("DATABASE_URL") or _default_db_url()
ETH_RPC_URL = os.getenv("ETH_RPC_URL", "https://ethereum-rpc.publicnode.com")
COINGECKO_API_BASE = os.getenv("COINGECKO_API_BASE", "https://api.coingecko.com/api/v3")
HTTP_TIMEOUT_SEC = float(os.getenv("HTTP_TIMEOUT_SEC", "10"))

# Data older than this is shown as stale (worker runs every 5 min on GitHub Actions).
STALE_AFTER_MIN = int(os.getenv("STALE_AFTER_MIN", "15"))
WORKER_INTERVAL_SEC = int(os.getenv("WORKER_INTERVAL_SEC", "60"))

# When no external worker writes to the DB (e.g. local SQLite), the UI runs a
# collection cycle itself whenever data is stale.
UI_SELF_COLLECT = os.getenv("UI_SELF_COLLECT", "auto").lower()

ATTESTATIONS_PATH = Path(os.getenv("ATTESTATIONS_PATH", str(ROOT / "data" / "reference" / "attestations.csv")))
PARAMS_PATH = ROOT / "params.yaml"

DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")


def ui_self_collect_enabled() -> bool:
    if UI_SELF_COLLECT in ("1", "true", "yes"):
        return True
    if UI_SELF_COLLECT in ("0", "false", "no"):
        return False
    return DATABASE_URL.startswith("sqlite")


@lru_cache(maxsize=1)
def params() -> dict:
    """Versioned scorer parameters from params.yaml."""
    with PARAMS_PATH.open() as f:
        return yaml.safe_load(f)
