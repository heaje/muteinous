"""Contract tests for the standalone Parakeet GPU probe."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import probe
from probe import (
    CandidateParakeetRecognizer,
    _gpu_device,
    _measure,
    _parse_counter_output,
    _rx7900xt_evidence,
    _safe_error,
    _sample_gpu,
    _wer,
)


class ProbeTests(unittest.TestCase):
    def test_word_error_rate_is_case_and_punctuation_insensitive(self) -> None:
        self.assertEqual(_wer("A careful test!", "a careful test"), 0)
        self.assertEqual(_wer("one two three", "one four three"), 1 / 3)

    def test_runtime_module_paths_are_redacted_from_child_logs(self) -> None:
        separator = chr(92)
        runtime_path = separator.join(
            ("C:", "temporary", "site-packages", "onnxruntime", "capi", "runtime.py")
        )
        package_path = separator.join(
            ("C:", "temporary", "site-packages", "onnx_asr", "recognizer.py")
        )

        sanitized = _safe_error(
            f"{runtime_path}:742: warning\n{package_path}:81: warning"
        )

        self.assertNotIn("onnxruntime", sanitized)
        self.assertNotIn("onnx_asr", sanitized)
        self.assertIn("[runtime binary path redacted]", sanitized)
        self.assertIn("[module path redacted]", sanitized)

    def test_gpu_device_selects_amd_hardware_and_exposes_identity_fields(self) -> None:
        integrated = SimpleNamespace(
            ep_name="WebGpuExecutionProvider",
            device=SimpleNamespace(
                type="GPU",
                vendor="AMD",
                vendor_id=0x1002,
                device_id=0x164E,
                metadata={"Description": "AMD Radeon Graphics"},
            ),
        )
        amd = SimpleNamespace(
            ep_name="WebGpuExecutionProvider",
            device=SimpleNamespace(
                type="GPU",
                vendor="AMD",
                vendor_id=0x1002,
                device_id=0x744C,
                metadata={"Description": "Radeon RX 7900 XT"},
            ),
        )
        ort = SimpleNamespace(get_ep_devices=Mock(return_value=[integrated, amd]))
        webgpu = SimpleNamespace(
            get_ep_name=Mock(return_value="WebGpuExecutionProvider")
        )

        selected, metadata = _gpu_device(ort, webgpu)

        self.assertIs(selected, amd)
        self.assertEqual(metadata["vendor_id"], 0x1002)
        self.assertEqual(metadata["metadata"]["Description"], "Radeon RX 7900 XT")
        json.dumps(metadata)

    def test_gpu_device_refuses_to_infer_amd_from_vendor_name(self) -> None:
        nvidia = SimpleNamespace(
            ep_name="WebGpuExecutionProvider",
            device=SimpleNamespace(type="GPU", vendor="AMD", vendor_id=0x10DE),
        )
        ort = SimpleNamespace(get_ep_devices=Mock(return_value=[nvidia]))
        webgpu = SimpleNamespace(
            get_ep_name=Mock(return_value="WebGpuExecutionProvider")
        )

        with self.assertRaisesRegex(RuntimeError, "vendor 0x1002"):
            _gpu_device(ort, webgpu)

    def test_gpu_placement_requires_memory_and_engine_evidence_on_rx_luid(self) -> None:
        sample = {
            "available": True,
            "samples": [
                {
                    "Path": "GPU Process Memory(pid_1_luid_0x1_phys_0)\\Dedicated Usage",
                    "CookedValue": 2**30,
                },
                {
                    "Path": "GPU Engine(pid_1_luid_0x1_eng_0_engtype_Compute)\\Utilization Percentage",
                    "CookedValue": 15,
                },
            ],
        }

        self.assertTrue(_rx7900xt_evidence([sample])["verified"])
        sample["samples"][0]["CookedValue"] = 0
        sample["samples"][1]["CookedValue"] = 0
        self.assertFalse(_rx7900xt_evidence([sample])["verified"])

    def test_empty_or_invalid_gpu_counter_output_is_unavailable(self) -> None:
        self.assertIsNone(_parse_counter_output(""))
        self.assertIsNone(_parse_counter_output("not JSON"))
        self.assertEqual(_parse_counter_output('{"samples": []}'), {"samples": []})

    def test_counter_query_with_no_matching_process_samples_is_unavailable(
        self,
    ) -> None:
        result = SimpleNamespace(returncode=0, stdout="[]", stderr="")
        with (
            patch.object(probe, "os", SimpleNamespace(name="nt")),
            patch.object(probe.subprocess, "run", return_value=result),
        ):
            sample = _sample_gpu(1234)

        self.assertFalse(sample["available"])
        self.assertIsNone(sample.get("samples"))

    def test_measure_reports_duration_and_batched_transcript_differences(self) -> None:
        class FakeModel:
            def recognize(self, samples, sample_rate):
                if isinstance(samples, list):
                    return ["same", "same"][: len(samples)]
                return "same" if samples[0] == 0 else "other"

        clips = [
            {
                "id": "a",
                "samples": np.zeros(160, dtype=np.float32),
                "duration": 0.01,
                "reference": "same",
            },
            {
                "id": "b",
                "samples": np.ones(160, dtype=np.float32),
                "duration": 0.01,
                "reference": "other",
            },
        ]

        result = _measure(FakeModel(), CandidateParakeetRecognizer(FakeModel()), clips)[
            0
        ]

        self.assertEqual(result["mean_clip_seconds"], 0.01)
        self.assertEqual(len(result["batch_runs"]), 5)
        self.assertTrue(
            all(run["differing_transcript_count"] == 1 for run in result["batch_runs"])
        )
        self.assertEqual(result["batch_runs"][0]["per_clip"][1]["transcript"], "same")

    def test_candidate_recognizer_matches_production_recognition_shape(self) -> None:
        model = SimpleNamespace(recognize=Mock(return_value="  careful speech  "))
        recognizer = CandidateParakeetRecognizer(model)

        result = recognizer.recognize(np.zeros(160, dtype=np.float32), lambda: False)

        self.assertEqual(result.transcript, "careful speech")
        self.assertEqual(result.words, ("careful", "speech"))
        self.assertEqual(recognizer.max_clip_seconds, 120.0)

    def test_candidate_recognizer_honors_cancellation(self) -> None:
        from muteinous.core.speech.stages import AnalysisCancelled

        recognizer = CandidateParakeetRecognizer(SimpleNamespace(recognize=Mock()))

        with self.assertRaises(AnalysisCancelled):
            recognizer.recognize(np.zeros(160, dtype=np.float32), lambda: True)


if __name__ == "__main__":
    unittest.main()
