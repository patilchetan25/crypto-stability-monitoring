import pandas as pd
import pytest

from src.risk.features import ScoreInputs, divergence_pct, latest_volatility
from src.risk.scorer import WeightedScorer
from tests.conftest import NOW


@pytest.fixture
def scorer():
    return WeightedScorer()


def _inputs(**kw):
    base = dict(coin="usd-coin", at=NOW, peg_pct=0.01, volatility=0.0002, liquidity=0.05, coverage=1.05, divergence_pct=0.02)
    base.update(kw)
    return ScoreInputs(**base)


def test_calm_market_is_low_with_high_confidence(scorer):
    s = scorer.score(_inputs())
    assert s.level == "LOW"
    assert s.confidence == "HIGH"
    assert s.score < 10
    assert s.scorer_version == "v1"


def test_contributions_sum_to_score_without_override(scorer):
    s = scorer.score(_inputs(peg_pct=0.4, volatility=0.004))
    assert sum(s.factors.values()) == pytest.approx(s.score, abs=0.2)


def test_major_depeg_is_high(scorer):
    s = scorer.score(_inputs(peg_pct=-3.0))
    assert s.level == "HIGH"
    assert s.score >= 75
    assert "critical threshold crossed" in s.reasons


def test_real_coverage_below_one_is_critical(scorer):
    s = scorer.score(_inputs(coverage=0.98))
    assert s.level == "HIGH"
    assert any("coverage" in r for r in s.reasons)


def test_missing_coverage_lowers_confidence_and_rescales(scorer):
    s = scorer.score(_inputs(coverage=None, peg_pct=0.5))
    assert s.confidence == "LOW"
    assert "coverage" not in s.factors
    assert any("missing inputs: coverage" in r for r in s.reasons)
    # peg weight 40 of remaining 75 -> half-saturated peg contributes ~26.7
    assert s.factors["peg"] == pytest.approx(100 * 40 * 0.5 / 75, abs=0.1)


def test_medium_band(scorer):
    s = scorer.score(_inputs(peg_pct=0.6, volatility=0.006, divergence_pct=0.3))
    assert s.level == "MEDIUM"


def test_divergence_and_volatility_helpers():
    assert divergence_pct([1.0]) is None
    assert divergence_pct([0.999, 1.001]) == pytest.approx(0.2)
    assert latest_volatility(pd.Series([1.0, 1.0]), 20, 5) is None
    assert latest_volatility(pd.Series([1.0, 1.001, 0.999, 1.0, 1.002, 0.998, 1.0]), 20, 5) > 0
