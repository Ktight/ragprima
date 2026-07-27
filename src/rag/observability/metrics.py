"""指标采集 (M7.2, 轻量内存实现)。

采集: 召回数/重排耗时/置信度分布/端到端延迟/缓存命中率。
生产可替换为 Micrometer/Prometheus (阶段三)。
"""

from __future__ import annotations

import threading
from collections import defaultdict, deque


class MetricsRegistry:
    def __init__(self, max_observations: int = 10_000):
        self._lock = threading.Lock()
        self._counters: dict[str, int] = defaultdict(int)
        self._observations: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=max_observations)
        )
        self._observation_totals: dict[str, int] = defaultdict(int)

    def incr(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._counters[name] += value

    def observe(self, name: str, value: float) -> None:
        with self._lock:
            self._observations[name].append(value)
            self._observation_totals[name] += 1

    def snapshot(self) -> dict:
        with self._lock:
            summary: dict = {"counters": dict(self._counters), "observations": {}}
            for name, values in self._observations.items():
                if not values:
                    continue
                s = sorted(values)
                summary["observations"][name] = {
                    "count": len(s),
                    "total_count": self._observation_totals[name],
                    "avg": sum(s) / len(s),
                    "min": s[0],
                    "max": s[-1],
                    "p95": s[min(len(s) - 1, int(len(s) * 0.95))],
                }
            hit = self._counters.get("cache.hit", 0)
            miss = self._counters.get("cache.miss", 0)
            if hit + miss > 0:
                summary["cache_hit_rate"] = hit / (hit + miss)
            return summary

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._observations.clear()
            self._observation_totals.clear()


METRICS = MetricsRegistry()
