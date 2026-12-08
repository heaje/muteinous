"""Focused contracts for the research recognizer's bounded worker queue."""

from __future__ import annotations

import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from microbatch import MicroBatchRecognizer

from muteinous.core.speech.stages import ClipAnalysisError


class QueueTests(unittest.TestCase):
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
