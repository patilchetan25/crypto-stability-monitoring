import pandas as pd

from src.ai_agent.generator import generate_summary


def test_ai_summary_fallback_without_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    df = pd.DataFrame(
        {
            "id": ["usdt"],
            "risk_score": ["low"],
            "risk_reasons": ["within normal ranges"],
            "fetched_at": ["2024-01-01T00:00:00Z"],
        }
    )
    summary = generate_summary(df)
    assert "USDT" in summary
    assert "LOW" in summary
