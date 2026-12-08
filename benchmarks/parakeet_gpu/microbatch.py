"""Single-threaded recognition queue for the local speech-job experiment."""

from __future__ import annotations

import queue
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any

import numpy as np

from muteinous.core.speech.stages import (
    AnalysisCancelled,
    Cancelled,
    ClipAnalysisError,
    Recognition,
    Samples,
)


@dataclass(slots=True)
class _Request:
    samples: Samples
    cancelled: Cancelled
    future: Future[Recognition]


_STOP = object()


class MicroBatchRecognizer:
    """Feed concurrent clip callers to one inference thread in bounded batches."""

    identity: dict[str, Any]
    max_clip_seconds = 120.0

    def __init__(
        self,
        model: Any,
        *,
        max_batch_size: int,
        max_wait_seconds: float = 0.005,
        ready_file: str | None = None,
        identity: dict[str, Any] | None = None,
        max_clip_seconds: float = 120.0,
    ) -> None:
        if max_batch_size < 1:
            raise ValueError("max_batch_size must be positive")
        if max_wait_seconds < 0:
            raise ValueError("max_wait_seconds must not be negative")
        self._model = model
        self._max_batch_size = max_batch_size
        self._max_wait_seconds = max_wait_seconds
        self._ready_file = ready_file
        self.max_clip_seconds = max_clip_seconds
        self._requests: queue.Queue[_Request | object] = queue.Queue()
        self._closing = False
        self._lock = threading.Lock()
        self._stats_lock = threading.Lock()
        self._batches = 0
        self._clips = 0
        self._max_observed_batch = 0
        self._thread_seconds = 0.0
        self._busy_seconds = 0.0
        self._thread = threading.Thread(
            target=self._run, name="parakeet-inference", daemon=False
        )
        self._thread.start()
        self.identity = (
            identity
            if identity is not None
            else {
                "engine": "onnx-asr-webgpu-microbatch-research",
                "max_batch_size": max_batch_size,
                "max_wait_seconds": max_wait_seconds,
            }
        )

    @property
    def stats(self) -> dict[str, float | int]:
        with self._stats_lock:
            idle_seconds = max(0.0, self._thread_seconds - self._busy_seconds)
            return {
                "batches": self._batches,
                "clips": self._clips,
                "max_observed_batch": self._max_observed_batch,
                "thread_seconds": self._thread_seconds,
                "busy_seconds": self._busy_seconds,
                "idle_seconds": idle_seconds,
                "busy_fraction": (
                    self._busy_seconds / self._thread_seconds
                    if self._thread_seconds
                    else 0.0
                ),
            }

    @property
    def thread_alive(self) -> bool:
        return self._thread.is_alive()

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        if cancelled():
            raise AnalysisCancelled("recognition cancelled")
        future: Future[Recognition] = Future()
        request = _Request(np.asarray(samples, dtype=np.float32), cancelled, future)
        with self._lock:
            if self._closing:
                raise ClipAnalysisError("recognition queue is closed")
            self._requests.put(request)
        result = future.result()
        if cancelled():
            raise AnalysisCancelled("recognition cancelled")
        return result

    def close(self) -> None:
        with self._lock:
            if not self._closing:
                self._closing = True
                self._requests.put(_STOP)
        self._thread.join()

    def _run(self) -> None:
        thread_started = time.perf_counter()
        while True:
            first = self._requests.get()
            if first is _STOP:
                with self._stats_lock:
                    self._thread_seconds = time.perf_counter() - thread_started
                return
            assert isinstance(first, _Request)
            batch = [first]
            deadline = time.monotonic() + self._max_wait_seconds
            while len(batch) < self._max_batch_size:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    request = self._requests.get(timeout=remaining)
                except queue.Empty:
                    break
                if request is _STOP:
                    with self._lock:
                        self._requests.put(_STOP)
                    break
                assert isinstance(request, _Request)
                batch.append(request)
            active = []
            for request in batch:
                if request.cancelled():
                    request.future.set_exception(
                        AnalysisCancelled("recognition cancelled")
                    )
                else:
                    active.append(request)
            if not active:
                continue
            inference_started = time.perf_counter()
            try:
                output = self._model.recognize(
                    [item.samples for item in active], sample_rate=16_000
                )
                if self._ready_file is not None:
                    with open(self._ready_file, "w", encoding="utf-8") as marker:
                        marker.write("inference")
                    self._ready_file = None
                transcripts = [output] if isinstance(output, str) else list(output)
                if len(transcripts) != len(active):
                    raise ValueError("recognition returned a mismatched batch")
                for request, transcript in zip(active, transcripts, strict=True):
                    text = str(transcript).strip()
                    request.future.set_result(Recognition(text, tuple(text.split())))
            except Exception:
                for request in active:
                    if not request.future.done():
                        request.future.set_exception(
                            ClipAnalysisError("Parakeet batch recognition failed")
                        )
            finally:
                inference_seconds = time.perf_counter() - inference_started
                with self._stats_lock:
                    self._batches += 1
                    self._clips += len(active)
                    self._max_observed_batch = max(
                        self._max_observed_batch, len(active)
                    )
                    self._busy_seconds += inference_seconds
