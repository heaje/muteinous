"""Session-option contract for the local CPU decoder experiment."""

from __future__ import annotations

import unittest

import numpy as np
from candidate_runtime import FixedBucketModel, _session_options


class SessionOptionTests(unittest.TestCase):
    def test_fixed_bucket_padding_preserves_true_waveform_lengths(self) -> None:
        class Model:
            def resampler(self, waveforms, lengths, sample_rate):
                self.sample_rate = sample_rate
                self.waveforms = waveforms
                self.lengths = lengths
                return waveforms, lengths

            def _recognize_batch(self, waveforms, lengths):
                return [str(length) for length in lengths]

        model = Model()
        wrapper = FixedBucketModel(model, bucket_samples=100)

        results = wrapper.recognize(
            [np.ones(65, dtype=np.float32), np.ones(88, dtype=np.float32)],
            sample_rate=16_000,
        )

        self.assertEqual(results, ["65", "88"])
        self.assertEqual(model.sample_rate, 16_000)
        self.assertEqual(model.waveforms.shape, (2, 100))
        self.assertEqual(model.lengths.tolist(), [65, 88])

    def test_explicit_buckets_pad_to_the_configured_boundary(self) -> None:
        model = FixedBucketModel(
            object(),
            bucket_boundaries_samples=(32_000, 64_000, 128_000, 256_000, 480_000),
        )

        self.assertEqual(model.padded_width(31_999), 32_000)
        self.assertEqual(model.padded_width(32_001), 64_000)
        self.assertEqual(model.padded_width(500_000), 960_000)

    def test_cpu_session_thread_limit_and_no_spinning_are_configured(self) -> None:
        class Options:
            def __init__(self):
                self.entries = {}

            def add_session_config_entry(self, key, value):
                self.entries[key] = value

        class Runtime:
            SessionOptions = Options

        for threads in (1, 2):
            options = _session_options(Runtime, threads)

            self.assertEqual(options.intra_op_num_threads, threads)
            self.assertEqual(options.inter_op_num_threads, 1)
            self.assertEqual(options.entries["session.intra_op.allow_spinning"], "0")


if __name__ == "__main__":
    unittest.main()
