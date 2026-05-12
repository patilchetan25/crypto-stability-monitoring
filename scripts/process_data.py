"""
Process raw stablecoin market data into cleaned metrics with derived indicators.

Usage:
    python scripts/process_data.py --input data/raw/stablecoin_market.csv --output data/processed/metrics.parquet
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

# Ensure project root is importable when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analytics.processing import process


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Process raw stablecoin data into derived metrics.")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/raw/stablecoin_market.csv"),
        help="Path to raw CSV file (default: data/raw/stablecoin_market.csv)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/metrics.parquet"),
        help="Path to save processed parquet file (default: data/processed/metrics.parquet)",
    )
    parser.add_argument(
        "--rolling-window",
        type=int,
        default=24,
        help="Rolling window (in samples) for volatility (default: 24)",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()
    process(args.input, args.output, rolling_window=args.rolling_window)
    print(f"Processed data written to {args.output}")


if __name__ == "__main__":
    main()
