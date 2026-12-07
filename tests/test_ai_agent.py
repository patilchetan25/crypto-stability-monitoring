import pandas as pd

from src.ai_agent.generator import generate_summary


def test_ai_summary_fallback_without_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    df = pd.DataFrame(
        {
            "coin": ["tether", "dai"],
            "score": [8.0, 42.0],
            "level": ["LOW", "MEDIUM"],
            "confidence": ["HIGH", "LOW"],
            "reasons": [[], ["peg deviation +0.45%"]],
        }
    )
    summary = generate_summary(df)
    assert summary.startswith("Some stablecoins show elevated risk.")
    assert "USDT: LOW risk" in summary
    assert "DAI: MEDIUM risk" in summary and "peg deviation" in summary


def test_ai_summary_empty():
    assert generate_summary(pd.DataFrame()) == "No risk data available."
