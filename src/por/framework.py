"""
Proof-of-Reserves validation and analysis framework.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Tuple
from uuid import uuid4

from src.por.merkle import build_merkle_tree, generate_proof, hash_leaf, merkle_root, verify_proof

logger = logging.getLogger(__name__)

SUPPORTED_ASSETS = {"USD", "USDT", "USDC", "DAI"}


def _parse_ts(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def validate_records(records: List[dict]) -> Tuple[List[dict], List[str]]:
    """
    Validate reserve records and return (validated_records, errors).
    """
    errors: List[str] = []
    seen_accounts = set()
    valid: List[dict] = []
    required = ["account", "asset", "balance", "timestamp"]

    for idx, rec in enumerate(records):
        prefix = f"record[{idx}]"
        missing = [k for k in required if k not in rec]
        if missing:
            msg = f"{prefix}: missing required fields: {missing}"
            errors.append(msg)
            logger.warning(msg)
            continue

        account = str(rec.get("account", "")).strip()
        asset = str(rec.get("asset", "")).strip().upper()
        ts = _parse_ts(str(rec.get("timestamp")))

        if not account:
            msg = f"{prefix}: account is empty"
            errors.append(msg)
            logger.warning(msg)
            continue
        if account in seen_accounts:
            msg = f"{prefix}: duplicate account '{account}'"
            errors.append(msg)
            logger.warning(msg)
            continue
        seen_accounts.add(account)

        if asset not in SUPPORTED_ASSETS:
            msg = f"{prefix}: unsupported asset '{asset}'"
            errors.append(msg)
            logger.warning(msg)
            continue

        try:
            balance = float(rec.get("balance", 0))
        except Exception:
            msg = f"{prefix}: invalid balance value '{rec.get('balance')}'"
            errors.append(msg)
            logger.warning(msg)
            continue
        if balance < 0:
            msg = f"{prefix}: negative balance '{balance}'"
            errors.append(msg)
            logger.warning(msg)
            continue

        if ts is None:
            msg = f"{prefix}: invalid timestamp '{rec.get('timestamp')}'"
            errors.append(msg)
            logger.warning(msg)
            continue

        clean = {
            "account": account,
            "asset": asset,
            "balance": balance,
            "timestamp": ts.isoformat(),
        }
        valid.append(clean)

    return valid, errors


def coverage_status(coverage_ratio: float) -> str:
    if coverage_ratio >= 1.0:
        return "SAFE"
    if coverage_ratio >= 0.98:
        return "WARNING"
    return "CRITICAL"


def build_snapshot(
    records: List[dict],
    prove_index: int,
    total_liabilities: float,
    previous_roots: List[str] | None = None,
) -> dict:
    validated_records, validation_errors = validate_records(records)
    if not validated_records:
        raise ValueError("No validated records available to build PoR snapshot.")

    leaves = [hash_leaf(r) for r in validated_records]
    tree = build_merkle_tree(leaves)
    root = merkle_root(tree).hex()

    prove_index = max(0, min(prove_index, len(validated_records) - 1))
    proof = generate_proof(prove_index, tree)
    verified = verify_proof(leaves[prove_index], proof, bytes.fromhex(root))

    total_reserves = float(sum(r["balance"] for r in validated_records))
    liabilities = max(float(total_liabilities), 1e-9)
    coverage_ratio = total_reserves / liabilities
    c_status = coverage_status(coverage_ratio)

    created_at = datetime.now(timezone.utc)
    stale_cutoff = created_at - timedelta(hours=24)
    stale_records = [
        r for r in validated_records
        if (_parse_ts(r["timestamp"]) is None or _parse_ts(r["timestamp"]) < stale_cutoff)
    ]

    root_changed = None
    if previous_roots:
        root_changed = previous_roots[-1] != root

    return {
        "snapshot_id": str(uuid4()),
        "timestamp": created_at.isoformat(),
        "root": root,
        "records": validated_records,
        "proof_for_index": prove_index,
        "proof": proof,
        "verified": bool(verified),
        "validation_errors": validation_errors,
        "stale_snapshot": bool(stale_records),
        "stale_record_count": len(stale_records),
        "total_reserves": total_reserves,
        "total_liabilities": liabilities,
        "coverage_ratio": coverage_ratio,
        "coverage_status": c_status,
        "root_changed_vs_previous": root_changed,
    }


def detect_reserve_anomalies(history: List[dict]) -> List[str]:
    alerts: List[str] = []
    if len(history) < 2:
        return alerts

    ratios = [float(s.get("coverage_ratio", 0)) for s in history]
    reserves = [float(s.get("total_reserves", 0)) for s in history]

    if len(reserves) >= 2:
        prev, cur = reserves[-2], reserves[-1]
        if prev > 0:
            delta = (cur - prev) / prev
            if delta > 0.2:
                alerts.append("Sudden reserve balance spike detected (>20%).")
            if delta < -0.1:
                alerts.append("Abnormal reserve drop detected (<-10%).")

    if len(reserves) >= 3 and reserves[-1] == reserves[-2] == reserves[-3]:
        alerts.append("Repeated reserve totals across snapshots.")

    if len(ratios) >= 2 and abs(ratios[-1] - ratios[-2]) > 0.05:
        alerts.append("Inconsistent reserve coverage ratio jump (>0.05).")

    return alerts


def build_coin_risk_assessments(latest_market: List[dict], coverage_ratio: float, anomalies: List[str]) -> List[dict]:
    assessments: List[dict] = []
    reserve_status = coverage_status(coverage_ratio)

    for row in latest_market:
        coin = str(row.get("coin", "UNKNOWN")).upper()
        peg = abs(float(row.get("peg_deviation_pct", 0) or 0))
        vol = float(row.get("rolling_vol", 0) or 0)

        if peg > 2:
            risk = "HIGH RISK"
            reason = "Peg deviation exceeded 2%."
            peg_status = "UNSTABLE"
        elif coverage_ratio < 1.0:
            risk = "HIGH RISK"
            reason = "Reserve coverage ratio below 1.0."
            peg_status = "STABLE"
        elif vol > 0.01:
            risk = "MEDIUM RISK"
            reason = "High rolling volatility detected."
            peg_status = "STABLE"
        else:
            risk = "LOW RISK"
            reason = "Stable peg and sufficient reserves."
            peg_status = "STABLE"

        vol_status = "HIGH" if vol > 0.01 else "NORMAL"
        if anomalies:
            reason = f"{reason} Anomalies: {'; '.join(anomalies[:2])}"
            if risk == "LOW RISK":
                risk = "MEDIUM RISK"

        assessments.append(
            {
                "coin": coin,
                "risk_score": risk,
                "risk_reasons": reason,
                "reserve_status": reserve_status,
                "volatility_status": vol_status,
                "peg_status": peg_status,
            }
        )
    return assessments


def read_history(path: Path) -> List[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
        return data.get("history", [])
    except Exception:
        return []


def write_snapshot(path: Path, snapshot: dict, history: List[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "latest": snapshot,
        "history": history,
        "proof_history": [
            {
                "snapshot_id": s.get("snapshot_id"),
                "timestamp": s.get("timestamp"),
                "root": s.get("root"),
                "proof_for_index": s.get("proof_for_index"),
                "verified": s.get("verified"),
            }
            for s in history
        ],
    }
    path.write_text(json.dumps(payload, indent=2))
