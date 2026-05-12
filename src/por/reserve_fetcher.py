"""
Reserve fetcher abstraction.

Real issuer APIs are not standardized/public for full reserve books,
so this module returns None and the engine falls back to simulation.
"""

from __future__ import annotations

from typing import Dict, Optional


def fetch_live_reserve_snapshot(coin: str) -> Optional[Dict]:
    # Placeholder for future direct attestations/API integrations.
    # Return None to use simulator.
    return None

