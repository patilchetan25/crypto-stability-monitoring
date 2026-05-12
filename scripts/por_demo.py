"""
Proof-of-reserves demo:
- Generate simulated reserve records
- Build a Merkle tree
- Produce a proof for one leaf and verify it

Usage:
    python scripts/por_demo.py --count 5 --output data/processed/por_demo.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

# Ensure project root is importable when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.por.merkle import (
    verify_proof,
    hash_leaf,
)
from src.por.framework import (
    build_snapshot,
    detect_reserve_anomalies,
    read_history,
    write_snapshot,
)
from src.por.reserves_simulator import generate_sample_reserves, to_dicts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a proof-of-reserves demo with simulated data.")
    parser.add_argument("--count", type=int, default=5, help="Number of simulated reserve records.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/por_demo.json"),
        help="Where to write demo outputs.",
    )
    parser.add_argument(
        "--prove-index",
        type=int,
        default=0,
        help="Index of leaf to generate proof for (0-based).",
    )
    parser.add_argument(
        "--liabilities",
        type=float,
        default=520_000_000,
        help="Simulated total liabilities for coverage ratio.",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()

    records = to_dicts(generate_sample_reserves(args.count))
    history = read_history(args.output)
    previous_roots = [s.get("root") for s in history if s.get("root")]
    snapshot = build_snapshot(
        records=records,
        prove_index=args.prove_index,
        total_liabilities=args.liabilities,
        previous_roots=previous_roots,
    )
    history.append(snapshot)
    anomalies = detect_reserve_anomalies(history)
    snapshot["anomalies"] = anomalies

    # confirm proof still verifies over validated records
    proof_idx = int(snapshot["proof_for_index"])
    leaf = hash_leaf(snapshot["records"][proof_idx])
    snapshot["verified"] = verify_proof(leaf, snapshot["proof"], bytes.fromhex(snapshot["root"]))

    write_snapshot(args.output, snapshot, history)

    print(f"Snapshot ID: {snapshot['snapshot_id']}")
    print(f"Merkle root: {snapshot['root']}")
    print(f"Coverage ratio: {snapshot['coverage_ratio']:.4f} ({snapshot['coverage_status']})")
    print(f"Validation errors: {len(snapshot['validation_errors'])}")
    print(f"Anomalies: {len(snapshot.get('anomalies', []))}")
    print(f"Proof for record index {proof_idx} verified: {snapshot['verified']}")
    print(f"Output written to {args.output}")


if __name__ == "__main__":
    main()
