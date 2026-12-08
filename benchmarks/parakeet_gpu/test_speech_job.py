"""Failure cleanup contracts for the real-job harness wrapper."""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import speech_job
from microbatch import MicroBatchRecognizer


class SpeechJobCleanupTests(unittest.TestCase):
    def test_failure_before_speech_wait_stops_sampler_and_joins_queue(self) -> None:
        recognizer = MicroBatchRecognizer(
            object(), max_batch_size=1, max_wait_seconds=0
        )
        stop = threading.Event()
        sampler = threading.Thread(target=stop.wait, name="test-cpu-sampler")
        sampler.start()
        state = {
            "cpu_stop": stop,
            "cpu_sampler": sampler,
            "recognizer": recognizer,
            "selected_ids": (),
            "cpu_samples": [],
        }

        class Validation:
            __file__ = "validation_installation.py"

            @staticmethod
            def _arguments():
                return None

            @staticmethod
            def _run(_args):
                raise RuntimeError("failure during pipeline construction")

        with tempfile.TemporaryDirectory() as output:
            args = SimpleNamespace(
                out=Path(output),
                root=Path("unused"),
                models_root=Path("unused"),
                workers=1,
                aligner_threads=1,
            )
            with (
                patch.object(
                    speech_job, "_load_validation_script", return_value=Validation
                ),
                patch.object(speech_job, "_install_hooks", return_value=state),
                self.assertRaisesRegex(RuntimeError, "pipeline construction"),
            ):
                speech_job._run(args)

        self.assertFalse(sampler.is_alive())
        self.assertFalse(recognizer.thread_alive)


if __name__ == "__main__":
    unittest.main()
