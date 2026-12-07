"""
Alert delivery to Discord and/or Telegram webhooks. Delivery failures are
logged, never raised, so alerting can't break a collection cycle.
"""

from __future__ import annotations

import logging

import requests

from src import settings
from src.domain.models import Alert

logger = logging.getLogger(__name__)
ICONS = {"info": "ℹ️", "warning": "⚠️", "critical": "🚨"}


def format_alert(a: Alert) -> str:
    symbol = settings.SYMBOLS.get(a.coin, a.coin.upper())
    return f"{ICONS.get(a.severity, '')} [{symbol}] {a.message} ({a.created_at:%Y-%m-%d %H:%M} UTC)"


def notify(alerts: list[Alert]) -> None:
    for a in alerts:
        text = format_alert(a)
        logger.warning("ALERT %s", text)
        try:
            if settings.DISCORD_WEBHOOK_URL:
                requests.post(settings.DISCORD_WEBHOOK_URL, json={"content": text}, timeout=10).raise_for_status()
            if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID:
                requests.post(
                    f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
                    json={"chat_id": settings.TELEGRAM_CHAT_ID, "text": text},
                    timeout=10,
                ).raise_for_status()
        except requests.RequestException as exc:
            logger.error("alert delivery failed: %s", exc)
