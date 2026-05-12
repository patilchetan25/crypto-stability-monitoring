"""
Compute rule-based risk scores from processed metrics.

Usage:
    python scripts/score_risk.py --input data/processed/metrics.parquet --output data/processed/risk_scores.parquet
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

# Ensure project root is importable when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.risk.scoring import apply_scores


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compute risk scores for stablecoins.")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/metrics.parquet"),
        help="Processed metrics parquet (default: data/processed/metrics.parquet)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/risk_scores.parquet"),
        help="Output parquet with risk scores (default: data/processed/risk_scores.parquet)",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()

    df = pd.read_parquet(args.input)
    out_df = apply_scores(df)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_parquet(args.output, index=False)
    print(f"Risk scores written to {args.output}")


if __name__ == "__main__":
    main()
