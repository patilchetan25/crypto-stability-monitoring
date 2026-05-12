"""
Lightweight background collector loop.
"""

from __future__ import annotations

import threading
import time
from typing import Optional

from src import config
from src.data_fetcher import fetch_live_prices
from src.metrics import compute_metrics
from src.risk_engine import score_dataframe
from src.storage import insert_snapshot


class Collector(threading.Thread):
    def __init__(self, interval: int = config.REFRESH_INTERVAL_SEC):
        super().__init__(daemon=True)
        self.interval = interval
        self._stop = threading.Event()

    def run(self):
        while not self._stop.is_set():
            try:
                rows = fetch_live_prices()
                if rows:
                    # Insert raw rows first
                    insert_snapshot(rows)
                # sleep then next iteration
            except Exception:
                # swallow to keep loop alive
                pass
            finally:
                self._stop.wait(self.interval)

    def stop(self):
        self._stop.set()


_collector: Optional[Collector] = None


def start_collector_once() -> Collector:
    global _collector
    if _collector and _collector.is_alive():
        return _collector
    _collector = Collector()
    _collector.start()
    return _collector
