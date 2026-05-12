"""
CLI script to fetch stablecoin market data from CoinGecko and store a snapshot locally.

Usage:
    python scripts/fetch_data.py
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

# Ensure project root is importable when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ingestion.coingecko_client import fetch_market_data


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch stablecoin market data and persist locally.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("data/raw"),
        help="Directory to store snapshots (default: data/raw)",
    )
    parser.add_argument(
        "--currency",
        type=str,
        default="usd",
        help="Quote currency for CoinGecko (default: usd)",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc)
    ts_str = ts.strftime("%Y%m%d_%H%M%S")

    market_data = fetch_market_data(vs_currency=args.currency)
    if not market_data:
        raise SystemExit("No data returned from CoinGecko.")

    df = pd.DataFrame(market_data)
    df["fetched_at"] = ts.isoformat()
    df["vs_currency"] = args.currency

    # Append to a running CSV log
    csv_path = args.out_dir / "stablecoin_market.csv"
    write_header = not csv_path.exists()
    df.to_csv(csv_path, mode="a", header=write_header, index=False)

    # Write a per-run JSON snapshot for easy inspection
    json_path = args.out_dir / f"stablecoin_snapshot_{ts_str}.json"
    df.to_json(json_path, orient="records", indent=2)

    print(f"Saved {len(df)} records.")
    print(f"- CSV log: {csv_path}")
    print(f"- Snapshot: {json_path}")


if __name__ == "__main__":
    main()
