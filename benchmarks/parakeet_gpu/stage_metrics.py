"""Low-overhead aggregate timing counters for throughput experiments."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from collections.abc import Callable
from typing import Any


class StageMetrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seconds: dict[str, float] = defaultdict(float)
        self._calls: dict[str, int] = defaultdict(int)

    def measure(
        self,
        stage: str,
        operation: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        started = time.perf_counter()
        try:
            return operation(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - started
            with self._lock:
                self._seconds[stage] += elapsed
                self._calls[stage] += 1

    def record(self, stage: str, seconds: float) -> None:
        with self._lock:
            self._seconds[stage] += seconds
            self._calls[stage] += 1

    @property
    def summary(self) -> dict[str, dict[str, float | int]]:
        with self._lock:
            return {
                name: {"seconds": seconds, "calls": self._calls[name]}
                for name, seconds in sorted(self._seconds.items())
            }


class TimedSession:
    """Record ONNX session execution time without changing session options."""

    def __init__(self, session: Any, metrics: StageMetrics, stage: str) -> None:
        self._session = session
        self._metrics = metrics
        self._stage = stage

    def run(self, *args: Any, **kwargs: Any) -> Any:
        return self._metrics.measure(self._stage, self._session.run, *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)


def instrument_model(model: Any, metrics: StageMetrics) -> None:
    """Time feature extraction and encoder/decoder ONNX calls separately."""
    asr = model.asr
    preprocessor = asr._preprocessor

    def timed_preprocessor(*args: Any, **kwargs: Any) -> Any:
        return metrics.measure("feature_preprocessing", preprocessor, *args, **kwargs)

    asr._preprocessor = timed_preprocessor
    asr._encoder = TimedSession(asr._encoder, metrics, "encoder")
    asr._decoder_joint = TimedSession(asr._decoder_joint, metrics, "decoder")
