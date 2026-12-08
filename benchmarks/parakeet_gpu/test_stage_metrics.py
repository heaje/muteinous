"""Tests for benchmark timing instrumentation."""

from __future__ import annotations

import unittest

from stage_metrics import StageMetrics, TimedSession, instrument_model


class StageMetricsTests(unittest.TestCase):
    def test_records_call_count_and_nonnegative_elapsed_time(self) -> None:
        metrics = StageMetrics()

        self.assertEqual(metrics.measure("work", lambda value: value + 1, 2), 3)

        self.assertEqual(metrics.summary["work"]["calls"], 1)
        self.assertGreaterEqual(metrics.summary["work"]["seconds"], 0)

    def test_session_proxy_preserves_other_session_methods(self) -> None:
        class Session:
            def run(self, output_names, inputs):
                return output_names, inputs

            def get_providers(self):
                return ["CPUExecutionProvider"]

        metrics = StageMetrics()
        session = TimedSession(Session(), metrics, "encoder")

        self.assertEqual(session.run(["out"], {"in": 1}), (["out"], {"in": 1}))
        self.assertEqual(session.get_providers(), ["CPUExecutionProvider"])
        self.assertEqual(metrics.summary["encoder"]["calls"], 1)

    def test_instrumentation_wraps_preprocessing_and_sessions(self) -> None:
        class Session:
            def run(self, outputs, inputs):
                return outputs

        class Asr:
            _preprocessor = staticmethod(lambda audio, lengths: (audio, lengths))
            _encoder = Session()
            _decoder_joint = Session()

        class Model:
            asr = Asr()

        model = Model()
        metrics = StageMetrics()
        instrument_model(model, metrics)

        self.assertEqual(model.asr._preprocessor([1], [1]), ([1], [1]))
        model.asr._encoder.run(["out"], {})
        model.asr._decoder_joint.run(["out"], {})

        self.assertEqual(
            {name: value["calls"] for name, value in metrics.summary.items()},
            {"decoder": 1, "encoder": 1, "feature_preprocessing": 1},
        )


if __name__ == "__main__":
    unittest.main()
