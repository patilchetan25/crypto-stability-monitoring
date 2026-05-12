import pandas as pd

from src.analytics.processing import add_features


def test_add_features_basic():
    df = pd.DataFrame(
        {
            "id": ["usdc", "usdc", "usdc"],
            "current_price": [1.00, 1.01, 0.99],
            "total_volume": [1000, 1100, 900],
            "market_cap": [100000, 100000, 100000],
            "fetched_at": pd.date_range("2024-01-01", periods=3, freq="h"),
        }
    )

    out = add_features(df, rolling_window=2, min_periods=1)

    # peg deviation should be price - 1
    assert out["peg_deviation"].iloc[0] == 0
    assert round(out["peg_deviation"].iloc[1], 2) == 0.01
    assert round(out["peg_deviation_pct"].iloc[2], 2) == -1.0

    # volume to market cap
    assert out["volume_to_mc"].iloc[0] == 0.01

    # rolling volatility over window 2 (with min_periods=1)
    # first value std of [1.00] = 0, second std of [1.00,1.01] ≈ 0.00707, third of [1.01,0.99] ≈ 0.01414
    assert pd.isna(out["rolling_vol"].iloc[0])
    assert round(out["rolling_vol"].iloc[1], 4) == 0.0071
    assert round(out["rolling_vol"].iloc[2], 4) == 0.0141
