"""Single-threaded recognition queue for the local speech-job experiment."""

from __future__ import annotations

import math
import queue
import threading
import time
from collections import deque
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
        length_bucket_samples: int | None = None,
        length_bucket_boundaries_samples: tuple[int, ...] | None = None,
        batch_max_padded_seconds: float | None = None,
        ready_file: str | None = None,
        identity: dict[str, Any] | None = None,
        max_clip_seconds: float = 120.0,
    ) -> None:
        if max_batch_size < 1:
            raise ValueError("max_batch_size must be positive")
        if max_wait_seconds < 0:
            raise ValueError("max_wait_seconds must not be negative")
        if batch_max_padded_seconds is not None and (
            not math.isfinite(batch_max_padded_seconds) or batch_max_padded_seconds <= 0
        ):
            raise ValueError("batch_max_padded_seconds must be positive and finite")
        if length_bucket_samples is not None and length_bucket_samples < 1:
            raise ValueError("length_bucket_samples must be positive")
        if (
            length_bucket_samples is not None
            and length_bucket_boundaries_samples is not None
        ):
            raise ValueError("configure only one bucket strategy")
        if length_bucket_boundaries_samples == ():
            raise ValueError("bucket boundaries must not be empty")
        if length_bucket_boundaries_samples is not None and (
            any(value < 1 for value in length_bucket_boundaries_samples)
            or tuple(sorted(set(length_bucket_boundaries_samples)))
            != length_bucket_boundaries_samples
        ):
            raise ValueError("bucket boundaries must be positive and increasing")
        self._model = model
        self._max_batch_size = max_batch_size
        self._max_wait_seconds = max_wait_seconds
        self._length_bucket_samples = length_bucket_samples
        self._length_bucket_boundaries_samples = length_bucket_boundaries_samples
        self._batch_max_padded_samples = (
            None
            if batch_max_padded_seconds is None
            else batch_max_padded_seconds * 16_000
        )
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
        if identity is None:
            self.identity = {
                "engine": "onnx-asr-webgpu-microbatch-research",
                "max_batch_size": max_batch_size,
                "max_wait_seconds": max_wait_seconds,
            }
            if batch_max_padded_seconds is not None:
                self.identity["batch_max_padded_seconds"] = batch_max_padded_seconds
        else:
            self.identity = identity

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
        deferred: deque[_Request] = deque()
        while True:
            if deferred:
                first = deferred.popleft()
            else:
                first = self._requests.get()
                if first is _STOP:
                    with self._stats_lock:
                        self._thread_seconds = time.perf_counter() - thread_started
                    return
                assert isinstance(first, _Request)
            batch = [first]
            deadline = time.monotonic() + self._max_wait_seconds
            deferred_count = len(deferred)
            for _ in range(deferred_count):
                request = deferred.popleft()
                if (
                    len(batch) < self._max_batch_size
                    and self._same_bucket(request.samples, first.samples)
                    and self._within_padded_seconds(batch, request)
                ):
                    batch.append(request)
                else:
                    deferred.append(request)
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
                if self._same_bucket(
                    request.samples, first.samples
                ) and self._within_padded_seconds(batch, request):
                    batch.append(request)
                else:
                    deferred.append(request)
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

    def _bucket(self, samples: Samples) -> int:
        sample_count = len(samples)
        if self._length_bucket_samples is not None:
            return (
                (sample_count + self._length_bucket_samples - 1)
                // self._length_bucket_samples
                * self._length_bucket_samples
            )
        assert self._length_bucket_boundaries_samples is not None
        for boundary in self._length_bucket_boundaries_samples:
            if sample_count <= boundary:
                return boundary
        overflow_step = 30 * 16_000
        last_boundary = self._length_bucket_boundaries_samples[-1]
        return (
            last_boundary
            + ((sample_count - last_boundary + overflow_step - 1) // overflow_step)
            * overflow_step
        )

    def _same_bucket(self, left: Samples, right: Samples) -> bool:
        buckets_disabled = (
            self._length_bucket_samples is None
            and self._length_bucket_boundaries_samples is None
        )
        return buckets_disabled or self._bucket(left) == self._bucket(right)

    def _within_padded_seconds(self, batch: list[_Request], request: _Request) -> bool:
        if self._batch_max_padded_samples is None:
            return True
        padded_samples = (
            self._bucket(request.samples)
            if self._length_bucket_samples is not None
            or self._length_bucket_boundaries_samples is not None
            else max(len(item.samples) for item in (*batch, request))
        )
        return (len(batch) + 1) * padded_samples <= self._batch_max_padded_samples
