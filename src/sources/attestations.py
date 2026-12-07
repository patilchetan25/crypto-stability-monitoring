"""
Issuer reserve attestations, maintained by hand in data/reference/attestations.csv.

Issuers publish reserves as monthly/quarterly PDF reports, not APIs, so figures
are transcribed into the CSV with a link to the source report. Columns:

    coin,attested_at,total_reserves,total_liabilities,composition_json,source_url

Coins without a row fall back to the simulator (clearly flagged as mock data).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from src import settings


@dataclass(frozen=True)
class Attestation:
    coin: str
    attested_at: datetime
    total_reserves: float
    total_liabilities: float
    composition: dict[str, float]
    source_url: str


def latest_attestations(path: Path | None = None) -> dict[str, Attestation]:
    path = path or settings.ATTESTATIONS_PATH
    if not path.exists():
        return {}
    df = pd.read_csv(path)
    if df.empty:
        return {}
    df["attested_at"] = pd.to_datetime(df["attested_at"], utc=True)
    latest = df.sort_values("attested_at").groupby("coin").tail(1)
    out = {}
    for row in latest.itertuples(index=False):
        composition = json.loads(row.composition_json) if isinstance(row.composition_json, str) else {}
        out[row.coin] = Attestation(
            coin=row.coin,
            attested_at=row.attested_at.to_pydatetime(),
            total_reserves=float(row.total_reserves),
            total_liabilities=float(row.total_liabilities),
            composition={k: float(v) for k, v in composition.items()},
            source_url=str(row.source_url),
        )
    return out
