"""
Background collector for continuous PoR snapshot ingestion.
"""

from __future__ import annotations

import threading
from typing import Optional

from src import config
from src.por.por_engine import run_por_cycle


class PorCollector(threading.Thread):
    def __init__(self, interval: int = 20):
        super().__init__(daemon=True)
        self.interval = interval
        self._stop_evt = threading.Event()

    def run(self):
        while not self._stop_evt.is_set():
            try:
                run_por_cycle()
            except Exception:
                pass
            self._stop_evt.wait(self.interval)

    def stop(self):
        self._stop_evt.set()


_collector: Optional[PorCollector] = None


def start_por_collector_once() -> PorCollector:
    global _collector
    if _collector and _collector.is_alive():
        return _collector
    interval = max(10, int(getattr(config, "REFRESH_INTERVAL_SEC", 10)))
    _collector = PorCollector(interval=interval)
    _collector.start()
    return _collector

