"""
Risk scoring for PoR reserve coverage.
"""

from __future__ import annotations


def coverage_status(ratio: float) -> str:
    if ratio < 1.0:
        return "HIGH RISK"
    if ratio <= 1.02:
        return "MODERATE"
    return "HEALTHY"


def risk_reason(ratio: float, anomaly_count: int) -> str:
    if ratio < 1.0:
        base = "Coverage ratio below 1.0 (reserves below liabilities)."
    elif ratio <= 1.02:
        base = "Coverage ratio near 1.0-1.02; monitor reserve buffer."
    else:
        base = "Coverage ratio above 1.02 with healthy reserve buffer."
    if anomaly_count > 0:
        base += f" {anomaly_count} anomaly flags detected."
    return base

