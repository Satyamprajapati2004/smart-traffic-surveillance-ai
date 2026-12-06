"""FPS, latency and process-resource measurement."""
from __future__ import annotations

import time
from collections import deque
from typing import Any, Dict


class FpsMeter:
    def __init__(self, window: int = 30):
        self.stamps: deque = deque(maxlen=window)

    def tick(self) -> None:
        self.stamps.append(time.perf_counter())

    @property
    def fps(self) -> float:
        if len(self.stamps) < 2:
            return 0.0
        span = self.stamps[-1] - self.stamps[0]
        return (len(self.stamps) - 1) / span if span > 0 else 0.0


class LatencyStats:
    def __init__(self, window: int = 300):
        self.values: deque = deque(maxlen=window)

    def add(self, ms: float) -> None:
        self.values.append(ms)

    def summary(self) -> Dict[str, float]:
        if not self.values:
            return {"mean_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
        v = sorted(self.values)
        return {"mean_ms": sum(v) / len(v), "p95_ms": v[min(len(v) - 1, int(len(v) * 0.95))], "max_ms": v[-1]}


class ResourceSampler:
    """Process CPU % and RSS memory via psutil (returns None values if psutil is unavailable)."""

    def __init__(self):
        try:
            import psutil
            self.p = psutil.Process()
            self.p.cpu_percent(None)
        except Exception:
            self.p = None

    def sample(self) -> Dict[str, Any]:
        if not self.p:
            return {"cpu_percent": None, "rss_mb": None}
        try:
            return {"cpu_percent": self.p.cpu_percent(None), "rss_mb": self.p.memory_info().rss / 1_048_576}
        except Exception:
            return {"cpu_percent": None, "rss_mb": None}
