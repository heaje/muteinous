"""Focused contracts for the research recognizer's bounded worker queue."""

from __future__ import annotations

import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from microbatch import MicroBatchRecognizer

from muteinous.core.speech.stages import ClipAnalysisError


class QueueTests(unittest.TestCase):
    @staticmethod
    def _wait_for_queue_size(recognizer, expected):
        deadline = time.monotonic() + 2
        while recognizer._requests.qsize() < expected:
            if time.monotonic() >= deadline:
                raise AssertionError("recognition request was not queued")
            threading.Event().wait(0.001)

    def _start_deferred_requests(self, *, batch_max_padded_seconds=None):
        class Model:
            def __init__(self):
                self.started = threading.Event()
                self.release = threading.Event()
                self.batches = []

            def recognize(self, samples, sample_rate):
                self.batches.append(tuple(map(len, samples)))
                if len(self.batches) == 1:
                    self.started.set()
                    if not self.release.wait(timeout=2):
                        raise AssertionError("test did not release blocked inference")
                return [str(len(item)) for item in samples]

        model = Model()
        recognizer = MicroBatchRecognizer(
            model,
            max_batch_size=2,
            max_wait_seconds=0.05,
            length_bucket_samples=100,
            batch_max_padded_seconds=batch_max_padded_seconds,
        )
        workers = ThreadPoolExecutor(max_workers=5)
        first = workers.submit(
            recognizer.recognize, np.ones(210, dtype=np.float32), lambda: False
        )
        self.assertTrue(model.started.wait(timeout=2))
        requests = []
        for queued_count, length in enumerate((210, 80, 90, 250), start=1):
            requests.append(
                workers.submit(
                    recognizer.recognize,
                    np.ones(length, dtype=np.float32),
                    lambda: False,
                )
            )
            self._wait_for_queue_size(recognizer, queued_count)
        return model, recognizer, workers, first, requests

    def test_deferred_same_bucket_requests_batch_fifo_without_starvation(self) -> None:
        model, recognizer, workers, first, requests = self._start_deferred_requests()
        try:
            model.release.set()
            self.assertEqual(first.result(timeout=2).transcript, "210")
            self.assertEqual(
                [request.result(timeout=2).transcript for request in requests],
                ["210", "80", "90", "250"],
            )
        finally:
            recognizer.close()
            workers.shutdown()

        self.assertEqual(model.batches, [(210,), (210, 250), (80, 90)])

    def test_close_resolves_requests_already_deferred(self) -> None:
        model, recognizer, workers, first, requests = self._start_deferred_requests(
            batch_max_padded_seconds=0.02
        )
        close_thread = threading.Thread(target=recognizer.close)
        try:
            close_thread.start()
            deadline = time.monotonic() + 2
            while not recognizer._closing:
                if time.monotonic() >= deadline:
                    self.fail("close did not mark the queue as closing")
                threading.Event().wait(0.001)
            model.release.set()
            self.assertEqual(first.result(timeout=2).transcript, "210")
            self.assertEqual(
                [request.result(timeout=2).transcript for request in requests],
                ["210", "80", "90", "250"],
            )
            close_thread.join(timeout=2)
            self.assertFalse(close_thread.is_alive())
        finally:
            model.release.set()
            recognizer.close()
            workers.shutdown()

        self.assertEqual(model.batches, [(210,), (210,), (80, 90), (250,)])

    def test_padded_seconds_cap_limits_total_padded_audio(self) -> None:
        class Model:
            def __init__(self):
                self.batches = []

            def recognize(self, samples, sample_rate):
                self.batches.append(tuple(map(len, samples)))
                return [str(len(item)) for item in samples]

        model = Model()
        recognizer = MicroBatchRecognizer(
            model,
            max_batch_size=4,
            max_wait_seconds=0.05,
            length_bucket_samples=100,
            batch_max_padded_seconds=0.0125,
        )
        barrier = threading.Barrier(5)

        def recognize(length):
            barrier.wait()
            return recognizer.recognize(
                np.ones(length, dtype=np.float32), lambda: False
            ).transcript

        try:
            with ThreadPoolExecutor(max_workers=4) as workers:
                calls = [
                    workers.submit(recognize, length) for length in (80, 90, 99, 100)
                ]
                barrier.wait()
                self.assertEqual(
                    [call.result(timeout=2) for call in calls],
                    ["80", "90", "99", "100"],
                )
        finally:
            recognizer.close()

        self.assertEqual(sum(map(len, model.batches)), 4)
        self.assertTrue(all(len(batch) <= 2 for batch in model.batches))
        self.assertGreater(max(map(len, model.batches)), 1)

    def test_oversize_clip_runs_alone_when_it_exceeds_padded_seconds_cap(self) -> None:
        class Model:
            def __init__(self):
                self.batches = []

            def recognize(self, samples, sample_rate):
                self.batches.append(tuple(map(len, samples)))
                return [str(len(item)) for item in samples]

        model = Model()
        recognizer = MicroBatchRecognizer(
            model,
            max_batch_size=3,
            max_wait_seconds=0.05,
            length_bucket_samples=100,
            batch_max_padded_seconds=0.005,
        )
        barrier = threading.Barrier(3)

        def recognize():
            barrier.wait()
            return recognizer.recognize(
                np.ones(250, dtype=np.float32), lambda: False
            ).transcript

        try:
            with ThreadPoolExecutor(max_workers=2) as workers:
                calls = [workers.submit(recognize) for _ in range(2)]
                barrier.wait()
                self.assertEqual(
                    [call.result(timeout=2) for call in calls], ["250"] * 2
                )
        finally:
            recognizer.close()

        self.assertEqual(model.batches, [(250,), (250,)])

    def test_padded_seconds_cap_does_not_starve_deferred_buckets(self) -> None:
        model, recognizer, workers, first, requests = self._start_deferred_requests(
            batch_max_padded_seconds=0.02
        )
        try:
            model.release.set()
            self.assertEqual(first.result(timeout=2).transcript, "210")
            self.assertEqual(
                [request.result(timeout=2).transcript for request in requests],
                ["210", "80", "90", "250"],
            )
        finally:
            recognizer.close()
            workers.shutdown()

        self.assertEqual(model.batches, [(210,), (210,), (80, 90), (250,)])

    def test_length_buckets_only_combine_requests_with_the_same_bucket(self) -> None:
        class Model:
            def __init__(self):
                self.batches = []

            def recognize(self, samples, sample_rate):
                self.batches.append(tuple(map(len, samples)))
                return [str(len(item)) for item in samples]

        model = Model()
        recognizer = MicroBatchRecognizer(
            model,
            max_batch_size=3,
            max_wait_seconds=0.05,
            length_bucket_samples=100,
        )
        barrier = threading.Barrier(4)

        def recognize(length):
            barrier.wait()
            return recognizer.recognize(
                np.ones(length, dtype=np.float32), lambda: False
            ).transcript

        try:
            with ThreadPoolExecutor(max_workers=3) as workers:
                calls = [workers.submit(recognize, length) for length in (80, 99, 101)]
                barrier.wait()
                self.assertEqual(
                    [call.result(timeout=2) for call in calls], ["80", "99", "101"]
                )
        finally:
            recognizer.close()

        self.assertCountEqual(
            [tuple(sorted(batch)) for batch in model.batches], [(80, 99), (101,)]
        )

    def test_explicit_length_boundaries_do_not_mix_requests(self) -> None:
        class Model:
            def __init__(self):
                self.batches = []

            def recognize(self, samples, sample_rate):
                self.batches.append(tuple(map(len, samples)))
                return [str(len(item)) for item in samples]

        model = Model()
        recognizer = MicroBatchRecognizer(
            model,
            max_batch_size=3,
            max_wait_seconds=0.05,
            length_bucket_boundaries_samples=(100, 200),
        )
        barrier = threading.Barrier(4)

        def recognize(length):
            barrier.wait()
            return recognizer.recognize(
                np.ones(length, dtype=np.float32), lambda: False
            ).transcript

        try:
            with ThreadPoolExecutor(max_workers=3) as workers:
                calls = [workers.submit(recognize, length) for length in (80, 99, 101)]
                barrier.wait()
                self.assertEqual(
                    [call.result(timeout=2) for call in calls], ["80", "99", "101"]
                )
        finally:
            recognizer.close()

        self.assertCountEqual(
            [tuple(sorted(batch)) for batch in model.batches], [(80, 99), (101,)]
        )

    def test_batched_results_return_to_their_callers(self) -> None:
        class Model:
            def recognize(self, samples, sample_rate):
                self.batch = len(samples)
                return [str(int(row[0])) for row in samples]

        model = Model()
        recognizer = MicroBatchRecognizer(
            model, max_batch_size=4, max_wait_seconds=0.05
        )
        barrier = threading.Barrier(5)

        def recognize(index):
            barrier.wait()
            return recognizer.recognize(
                np.full(8, index, dtype=np.float32), lambda: False
            ).transcript

        try:
            with ThreadPoolExecutor(max_workers=4) as workers:
                calls = [workers.submit(recognize, index) for index in range(4)]
                barrier.wait()
                results = [call.result(timeout=2) for call in calls]
            self.assertEqual(results, ["0", "1", "2", "3"])
            self.assertEqual(model.batch, 4)
        finally:
            recognizer.close()

    def test_batch_failure_is_reported_to_each_clip_caller(self) -> None:
        class Model:
            def recognize(self, samples, sample_rate):
                raise RuntimeError("provider failure")

        recognizer = MicroBatchRecognizer(Model(), max_batch_size=2, max_wait_seconds=0)
        try:
            with self.assertRaises(ClipAnalysisError):
                recognizer.recognize(np.ones(8, dtype=np.float32), lambda: False)
        finally:
            recognizer.close()

    def test_shutdown_joins_the_inference_thread(self) -> None:
        recognizer = MicroBatchRecognizer(
            object(), max_batch_size=1, max_wait_seconds=0
        )
        self.assertTrue(recognizer.thread_alive)

        recognizer.close()

        self.assertFalse(recognizer.thread_alive)

    def test_uses_the_pinned_identity_and_clip_limit(self) -> None:
        identity = {"engine": "pinned", "batch_size": 2}
        recognizer = MicroBatchRecognizer(
            object(),
            max_batch_size=2,
            identity=identity,
            max_clip_seconds=42.0,
        )
        try:
            self.assertIs(recognizer.identity, identity)
            self.assertEqual(recognizer.max_clip_seconds, 42.0)
        finally:
            recognizer.close()

    def test_reports_inference_thread_busy_and_idle_time(self) -> None:
        class Model:
            def recognize(self, samples, sample_rate):
                return ["recognized"] * len(samples)

        recognizer = MicroBatchRecognizer(Model(), max_batch_size=1, max_wait_seconds=0)
        try:
            recognizer.recognize(np.ones(8, dtype=np.float32), lambda: False)
        finally:
            recognizer.close()

        stats = recognizer.stats
        self.assertEqual(stats["clips"], 1)
        self.assertEqual(stats["batches"], 1)
        self.assertGreaterEqual(stats["busy_seconds"], 0)
        self.assertGreaterEqual(stats["idle_seconds"], 0)
        self.assertGreaterEqual(stats["thread_seconds"], stats["busy_seconds"])
        self.assertGreaterEqual(stats["busy_fraction"], 0)
        self.assertLessEqual(stats["busy_fraction"], 1)


if __name__ == "__main__":
    unittest.main()
