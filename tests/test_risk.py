import pandas as pd

from src.risk.scoring import apply_scores, score_row


def test_score_row_thresholds():
    row = pd.Series(
        {
            "peg_deviation_pct": 0.6,
            "rolling_vol": 0.011,
            "volume_to_mc": 0.001,
        }
    )
    scored = score_row(row)
    assert scored["risk_score"] == "high"
    assert "peg deviation" in scored["risk_reasons"]
    assert "volatility" in scored["risk_reasons"]
    assert "liquidity ratio" in scored["risk_reasons"]


def test_apply_scores_low_medium_mix():
    df = pd.DataFrame(
        {
            "id": ["dai", "dai"],
            "peg_deviation_pct": [0.05, 0.25],  # second triggers medium peg deviation
            "rolling_vol": [0.001, 0.001],
            "volume_to_mc": [0.01, 0.01],
            "fetched_at": pd.date_range("2024-01-01", periods=2, freq="h"),
        }
    )
    out = apply_scores(df)
    assert out.loc[0, "risk_score"] == "low"
    assert out.loc[1, "risk_score"] == "medium"
