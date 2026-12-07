"""
Download historical hourly prices for the backtest windows into data/backtest/.

Usage:
    python scripts/fetch_backtest_data.py
"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.risk.backtest import FIXTURES, WINDOWS  # noqa: E402
from src.sources.defillama import fetch_price_history  # noqa: E402


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, (coin, start, hours, _kind) in WINDOWS.items():
        df = fetch_price_history(coin, datetime.fromisoformat(start.replace("Z", "+00:00")), hours)
        df.to_csv(FIXTURES / f"{name}.csv", index=False)
        print(f"{name}: {len(df)} rows, price range {df['price'].min():.4f}-{df['price'].max():.4f}")
        time.sleep(2)  # be polite to the free API


if __name__ == "__main__":
    main()
