"""Process-local counters for /metrics (not Prometheus scrapable labels)."""

from __future__ import annotations

import threading
from collections import defaultdict

_lock = threading.Lock()
_counters: dict[str, int] = defaultdict(int)


def incr(name: str, amount: int = 1) -> None:
    if not name or len(name) > 64:
        return
    with _lock:
        _counters[name] += amount


def snapshot() -> dict[str, int]:
    with _lock:
        return dict(_counters)


def reset() -> None:
    with _lock:
        _counters.clear()
