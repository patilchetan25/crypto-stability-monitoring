"""
AI summary generator for stablecoin risk.

Uses OpenAI if OPENAI_API_KEY is set; otherwise (or on any error) falls back to
a deterministic summary built from the same inputs.
"""

from __future__ import annotations

import logging
import os

import pandas as pd

from src import settings

try:
    from openai import OpenAI
except Exception:  # pragma: no cover - allow environments without openai installed
    OpenAI = None  # type: ignore

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an institutional risk analyst. Summarize stablecoin risk concisely.
- Tone: factual, concise, no hype, no investment advice.
- Start with a one-line overall view, then one bullet per asset.
- Use only the provided inputs; use 'low', 'medium', 'high risk' consistent with them.
- If confidence is LOW, say which inputs are missing.
"""


def _lines(scores: pd.DataFrame) -> list[str]:
    out = []
    for r in scores.sort_values("score", ascending=False).to_dict("records"):
        symbol = settings.SYMBOLS.get(r.get("coin"), str(r.get("coin", "UNKNOWN")).upper())
        reasons = "; ".join(r.get("reasons") or []) or "no notable drivers"
        out.append(
            f"{symbol}: {r.get('level', 'UNKNOWN')} risk (score {r.get('score', 0):.0f}/100, "
            f"confidence {r.get('confidence', 'N/A')}) - {reasons}"
        )
    return out


def _deterministic_summary(scores: pd.DataFrame) -> str:
    lines = _lines(scores)
    worst = scores["level"].map({"LOW": 0, "MEDIUM": 1, "HIGH": 2}).max()
    overall = {
        0: "All tracked stablecoins look stable.",
        1: "Some stablecoins show elevated risk.",
        2: "At least one stablecoin is at high risk.",
    }.get(worst, "Risk status unavailable.")
    return overall + "\n" + "\n".join(f"- {line}" for line in lines)


def generate_summary(scores: pd.DataFrame) -> str:
    """Short institutional-style summary from the latest risk scores."""
    if scores is None or scores.empty:
        return "No risk data available."
    api_key = os.getenv("OPENAI_API_KEY")
    if OpenAI is None or not api_key:
        return _deterministic_summary(scores)
    try:
        resp = OpenAI(api_key=api_key).responses.create(
            model=settings.OPENAI_MODEL,
            input=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "Latest stablecoin risk assessments:\n" + "\n".join(_lines(scores))},
            ],
            max_output_tokens=250,
            temperature=0.2,
        )
        return resp.output_text
    except Exception as exc:
        logger.warning("LLM summary failed, using deterministic fallback: %s", exc)
        return _deterministic_summary(scores)


__all__ = ["generate_summary"]
