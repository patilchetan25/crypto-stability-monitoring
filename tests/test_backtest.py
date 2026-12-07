"""
Quality gate: the scorer must flag real historical depegs promptly and stay
quiet in calm periods. Thresholds live in params.yaml (backtest_gate).
"""

import pytest

from src import settings
from src.risk.backtest import WINDOWS, run_all

GATE = settings.params()["backtest_gate"]
RESULTS = {r.name: r for r in run_all()}


def test_all_fixtures_present():
    assert set(RESULTS) == set(WINDOWS)


@pytest.mark.parametrize("name", [n for n, w in WINDOWS.items() if w[3] == "depeg"])
def test_depeg_detected_within_lag(name):
    r = RESULTS[name]
    assert r.onset is not None, "fixture should contain a >=1% depeg"
    assert r.lag_hours is not None and r.lag_hours <= GATE["max_detection_lag_hours"]


@pytest.mark.parametrize("name", [n for n, w in WINDOWS.items() if w[3] == "calm"])
def test_calm_window_has_few_false_alerts(name):
    assert RESULTS[name].high_rate <= GATE["max_false_alert_rate"]


@pytest.mark.parametrize("name", [n for n, w in WINDOWS.items() if w[3] == "stress"])
def test_stress_window_is_elevated(name):
    assert RESULTS[name].max_score >= settings.params()["levels"]["medium"]
