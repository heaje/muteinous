from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import publish
import sweep


class ColdSweepTests(unittest.TestCase):
    def test_purge_failure_aborts_after_scan_and_records_aggregate_evidence(
        self,
    ) -> None:
        item = SimpleNamespace(path="clip.wav", index=0)
        args = SimpleNamespace(
            root=Path("unused"),
            sample=1,
            seed=1,
            purge_after_scan=True,
            clips_out=Path("clips.jsonl"),
        )
        evidence = {
            "before_standby_cache_bytes": 100,
            "after_standby_cache_bytes": None,
            "success": False,
            "error": "privilege not held (run elevated)",
        }
        with (
            patch("sweep.scan_root", return_value=([item], 1)),
            patch("sweep.sampled", side_effect=lambda items, *_: items),
            patch("sweep.os.stat", return_value=SimpleNamespace(st_size=1234)),
            patch("sweep.purge_evidence", return_value=evidence),
            patch("sweep.preparation_function") as prepare,
        ):
            row = sweep.run_configuration(args, {"mode": "sequential", "workers": 1})
        self.assertEqual(row["status"], "error")
        self.assertTrue(row["aborted"])
        self.assertIn("privilege not held", row["errors"][0])
        self.assertEqual(row["purge_evidence"], evidence)
        self.assertEqual(row["selected_audio_bytes"], 1234)
        prepare.assert_not_called()

    def test_flag_is_propagated_to_child_command(self) -> None:
        captured: list[str] = []

        class FakeProcess:
            returncode = 0
            pid = 1

            def __init__(self, command: list[str]) -> None:
                captured.extend(command)

            def poll(self) -> int:
                return 0

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = root / "runs.jsonl"
            config = root / "config.json"
            config.write_text(
                json.dumps({"mode": "sequential", "workers": 1, "intra_threads": 2}),
                encoding="utf-8",
            )
            with (
                patch(
                    "sys.argv",
                    [
                        "sweep.py",
                        "--root",
                        str(root),
                        "--models-root",
                        str(root),
                        "--raw",
                        str(raw),
                        "--out",
                        str(root / "children"),
                        "--config",
                        str(config),
                        "--purge-after-scan",
                    ],
                ),
                patch("sweep.subprocess.Popen", side_effect=FakeProcess),
            ):
                sweep.main()
        self.assertIn("--purge-after-scan", captured)

    def test_publisher_cold_validity_and_legacy_note(self) -> None:
        gib = 1024**3
        row = {
            "cache_state_label": "cold",
            "purge_after_scan": True,
            "purge_evidence": {
                "before_standby_cache_bytes": 4 * gib,
                "after_standby_cache_bytes": gib,
                "success": True,
            },
            "selected_audio_bytes": 4 * gib,
            "standby_cache_bytes_at_start": 3 * gib,
        }
        result = publish.sweep_row(row, 0)
        self.assertTrue(result["cold_window_valid"])
        self.assertEqual(result["purge_evidence"]["before_standby_cache_gib"], 4)
        self.assertEqual(result["selected_audio_gib"], 4)
        legacy = publish.sweep_row(
            {"cache_state_label": "cold", "standby_cache_bytes_at_start": 1}, 0
        )
        self.assertFalse(legacy["cold_window_valid"])
        self.assertEqual(
            legacy["cold_window_note"], "audio re-warmed by the pre-window scan"
        )
        self.assertIsNone(legacy["purge_after_scan"])
        self.assertIsNone(legacy["purge_evidence"])

    def test_cold_plausibility_bound_requires_successful_post_scan_purge(self) -> None:
        row = {
            "cache_state_label": "cold",
            "purge_after_scan": True,
            "purge_evidence": {"success": True},
            "selected_audio_bytes": 1024**3,
            "standby_cache_bytes_at_start": 1024**3,
        }
        self.assertTrue(publish.sweep_row(row, 0)["cold_window_valid"])
        for success in (False, None):
            with self.subTest(success=success):
                invalid = {
                    **row,
                    "purge_evidence": {"success": success},
                }
                result = publish.sweep_row(invalid, 0)
                self.assertFalse(result["cold_window_valid"])
                self.assertEqual(
                    result["cold_window_note"],
                    "post-scan purge was not recorded as successful",
                )

    def test_flag_off_does_not_purge(self) -> None:
        args = argparse.Namespace(
            root=Path("unused"),
            models_root=Path("models"),
            out=Path("out"),
            sample=0,
            seed=1,
            purge_after_scan=False,
            clips_out=Path("clips.jsonl"),
            verify_reference_all=False,
            cache_state_label=None,
        )
        item = SimpleNamespace(path="clip.wav", index=0)
        with (
            patch("sweep.scan_root", return_value=([item], 1)),
            patch("sweep.sampled", return_value=[]),
            patch("sweep.os.stat") as stat,
            patch("sweep.purge_evidence") as purge,
        ):
            # An empty selection reaches downstream setup only with valid config;
            # use the failure-free setup path via a mocked pipeline stack.
            with (
                patch("sweep.preparation_function", return_value=lambda *_: None),
                patch("sweep.ClipSink") as sink_type,
                patch("sweep.ResourceSampler") as sampler_type,
            ):
                sink = sink_type.return_value
                sink.finish.return_value = ("digest", {}, {})
                sink.count = 0
                sink.reference_checked = 0
                sink.reference_mismatches = 0
                sampler_type.return_value.finish.return_value = {
                    "machine_cpu_seconds": 0,
                    "machine_cpu_utilisation": None,
                    "peak_working_set_bytes": 0,
                }
                with (
                    patch("sweep.current_process_cpu_times", return_value=(0, 0)),
                    patch(
                        "sweep.build_pipeline",
                        return_value=(
                            object(),
                            SimpleNamespace(signature=SimpleNamespace(sha256="sig")),
                        ),
                    ),
                    patch("sweep.environment", return_value={}),
                    patch("sweep.standby_cache_bytes", return_value=0),
                    patch("sweep.psutil.cpu_count", return_value=1),
                    patch(
                        "sweep.process_metrics",
                        return_value={"peak_working_set_bytes": 0},
                    ),
                ):
                    row = sweep.run_configuration(
                        args,
                        {"mode": "sequential", "workers": 1, "intra_threads": 1},
                    )
        purge.assert_not_called()
        stat.assert_not_called()
        self.assertFalse(row["purge_after_scan"])
        self.assertIsNone(row["purge_evidence"]["success"])


if __name__ == "__main__":
    unittest.main()
