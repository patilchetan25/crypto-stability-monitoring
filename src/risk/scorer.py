"""
Weighted composite risk scorer (v1 baseline).

score = sum(weight_i * factor_i) over available factors, each factor in [0, 1],
with weights rescaled when a factor is missing. Crossing a critical threshold
(peg or real coverage) floors the score at critical.score.
"""

from __future__ import annotations

from src import settings
from src.domain.models import RiskScore
from src.risk.features import ScoreInputs


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


class WeightedScorer:
    def __init__(self, params: dict | None = None):
        self.p = params or settings.params()
        self.version = str(self.p["scorer_version"])

    def factors(self, x: ScoreInputs) -> dict[str, float | None]:
        n = self.p["normalization"]
        coverage = None
        if x.coverage is not None:
            span = n["coverage_healthy"] - n["coverage_floor"]
            coverage = _clip01((n["coverage_healthy"] - x.coverage) / span)
        return {
            "peg": _clip01(abs(x.peg_pct) / n["peg_pct"]),
            "coverage": coverage,
            "volatility": None if x.volatility is None else _clip01(x.volatility / n["volatility"]),
            "liquidity": None if x.liquidity is None else _clip01((n["liquidity_healthy"] - x.liquidity) / n["liquidity_healthy"]),
            "anomaly": None if x.divergence_pct is None else _clip01(x.divergence_pct / n["divergence_pct"]),
        }

    def level(self, score: float) -> str:
        lv = self.p["levels"]
        if score >= lv["high"]:
            return "HIGH"
        if score >= lv["medium"]:
            return "MEDIUM"
        return "LOW"

    def score(self, x: ScoreInputs) -> RiskScore:
        weights = self.p["weights"]
        raw = self.factors(x)
        available = {k: v for k, v in raw.items() if v is not None}
        total_w = sum(weights[k] for k in available)
        contributions = {k: round(100 * weights[k] * v / total_w, 2) for k, v in available.items()}
        score = sum(contributions.values())

        reasons = self._reasons(x, raw)
        crit = self.p["critical"]
        if abs(x.peg_pct) >= crit["peg_pct"] or (x.coverage is not None and x.coverage < crit["coverage"]):
            if score < crit["score"]:
                reasons.insert(0, "critical threshold crossed")
            score = max(score, float(crit["score"]))

        missing = sorted(k for k, v in raw.items() if v is None)
        if missing:
            reasons.append(f"missing inputs: {', '.join(missing)}")
        return RiskScore(
            coin=x.coin,
            score=round(min(score, 100.0), 1),
            level=self.level(score),
            confidence="LOW" if ("coverage" in missing or len(missing) >= 2) else "HIGH",
            factors=contributions,
            reasons=reasons or ["peg stable, volatility contained"],
            scorer_version=self.version,
            computed_at=x.at,
        )

    def _reasons(self, x: ScoreInputs, f: dict[str, float | None]) -> list[str]:
        out = []
        if f["peg"] >= 0.2:
            out.append(f"peg deviation {x.peg_pct:+.2f}%")
        if f["coverage"] is not None and f["coverage"] > 0:
            out.append(f"reserve coverage {x.coverage:.3f}x")
        if f["volatility"] is not None and f["volatility"] >= 0.3:
            out.append(f"volatility {x.volatility:.4f}")
        if f["liquidity"] is not None and f["liquidity"] > 0:
            out.append(f"thin liquidity ({x.liquidity:.2%} volume/mcap)")
        if f["anomaly"] is not None and f["anomaly"] >= 0.4:
            out.append(f"price sources diverge by {x.divergence_pct:.2f}%")
        return out
