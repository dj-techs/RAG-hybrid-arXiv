"""Per-stage latency tracking. Threadsafe-ish, async-friendly (no shared state)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field


@dataclass
class StageTimer:
    """Records elapsed-time for named stages of a pipeline.

    Usage::

        timer = StageTimer()
        with timer.stage("retrieve"):
            ...
        with timer.stage("rerank"):
            ...
        timer.as_dict()  # {"retrieve": 80, "rerank": 220, "total_ms": 305}
    """

    stages: dict[str, float] = field(default_factory=dict)
    _start: float = field(default_factory=time.perf_counter)

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.stages[name] = round((time.perf_counter() - t0) * 1000, 2)

    def total_ms(self) -> float:
        return round((time.perf_counter() - self._start) * 1000, 2)

    def as_dict(self) -> dict[str, float]:
        return {**self.stages, "total_ms": self.total_ms()}
