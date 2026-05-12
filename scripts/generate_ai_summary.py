"""
Generate an AI-backed summary from the latest risk scores.

Usage:
    python3 scripts/generate_ai_summary.py --input data/processed/risk_scores.parquet --output data/processed/ai_summary.txt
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

from src.ai_agent.generator import generate_summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate AI risk summary from scored data.")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/risk_scores.parquet"),
        help="Parquet file with risk scores.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/ai_summary.txt"),
        help="Where to write the summary text.",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()
    df = pd.read_parquet(args.input)
    summary = generate_summary(df)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(summary)
    print("AI summary:")
    print(summary)
    print(f"\nSaved to {args.output}")


if __name__ == "__main__":
    main()
