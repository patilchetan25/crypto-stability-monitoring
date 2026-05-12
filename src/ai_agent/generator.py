"""
AI summary generator for stablecoin risk.

Uses OpenAI API if OPENAI_API_KEY is set; otherwise falls back to a deterministic summary.
"""

from __future__ import annotations

import os
from typing import List

import pandas as pd

try:
    from openai import OpenAI
except Exception:  # pragma: no cover - allow environments without openai installed
    OpenAI = None  # type: ignore


SYSTEM_PROMPT = """You are an institutional risk analyst. Summarize stablecoin risk concisely.
- Tone: factual, concise, no hype, no investment advice.
- Include a one-line overall view, then per-asset bullets (if multiple).
- Use terms like 'low', 'medium', 'high risk' consistent with inputs.
"""


def _safe_text(value, default: str, upper: bool = False) -> str:
    if value is None or pd.isna(value):
        text = default
    else:
        text = str(value).strip()
        if not text:
            text = default
    return text.upper() if upper else text


def _get_coin_value(row: pd.Series):
    # Support current schema (`coin`) and legacy schema (`id`).
    return row.get("coin") if row.get("coin") is not None else row.get("id")


def _deterministic_summary(df: pd.DataFrame) -> str:
    if df.empty:
        return "No risk data available."
    print("Available columns:", list(df.columns))
    parts = []
    for _, row in df.iterrows():
        coin = _safe_text(_get_coin_value(row), "UNKNOWN", upper=True)
        risk_score = _safe_text(row.get("risk_score"), "UNKNOWN", upper=True)
        risk_reason = _safe_text(row.get("risk_reasons"), "No reason provided", upper=False)
        reserve_status = _safe_text(row.get("reserve_status"), "N/A", upper=True)
        vol_status = _safe_text(row.get("volatility_status"), "N/A", upper=True)
        peg_status = _safe_text(row.get("peg_status"), "N/A", upper=True)
        parts.append(
            f"{coin}: {risk_score}\n"
            f"Reason:\n"
            f"- {risk_reason}\n"
            f"- Reserve status: {reserve_status}\n"
            f"- Volatility status: {vol_status}\n"
            f"- Peg status: {peg_status}"
        )
    return "\n".join(parts)


def generate_summary(df: pd.DataFrame) -> str:
    """
    Generate a short institutional-style summary from risk scores.
    Falls back to deterministic text if OpenAI is unavailable or errors occur.
    """
    if df.empty:
        return "No risk data available."

    # Fallback if OpenAI client not available or no API key
    api_key = os.getenv("OPENAI_API_KEY")
    if OpenAI is None or not api_key:
        return _deterministic_summary(df)

    client = OpenAI(api_key=api_key)
    print("Available columns:", list(df.columns))
    content_lines: List[str] = []
    for _, row in df.iterrows():
        coin = _safe_text(_get_coin_value(row), "UNKNOWN", upper=True)
        risk_score = _safe_text(row.get("risk_score"), "UNKNOWN", upper=False)
        risk_reason = _safe_text(row.get("risk_reasons"), "No reason provided", upper=False)
        reserve_status = _safe_text(row.get("reserve_status"), "N/A", upper=False)
        vol_status = _safe_text(row.get("volatility_status"), "N/A", upper=False)
        peg_status = _safe_text(row.get("peg_status"), "N/A", upper=False)
        content_lines.append(
            f"- {coin} | risk: {risk_score} | reason: {risk_reason} | reserve_status: {reserve_status} | "
            f"volatility_status: {vol_status} | peg_status: {peg_status}"
        )
    user_prompt = "Summarize the following stablecoin risk assessments:\n" + "\n".join(content_lines)

    try:
        resp = client.responses.create(
            model="gpt-4.1-mini",
            input=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            max_output_tokens=180,
            temperature=0.2,
        )
        return resp.output[0].content[0].text  # type: ignore
    except Exception:
        return _deterministic_summary(df)


__all__ = ["generate_summary"]
