import json
import tempfile
import unittest
from pathlib import Path

from publish import round_published
from publish_cold import (
    identity_counts,
    probe_summary,
    run_row,
    validate_run_validity,
    validate_warm_full_candidate,
)


class ColdPublisherTests(unittest.TestCase):
    def test_publisher_rounds_probe_rates_and_cold_warm_ratio(self):
        result = round_published(
            {
                "first_mb_per_second": 870.1706,
                "second_mb_per_second": 1140.7747,
                "cold_to_warm_wall_ratio": 0.984978,
                "wall_seconds": 1.23456,
            }
        )
        self.assertEqual(result["first_mb_per_second"], 870.2)
        self.assertEqual(result["second_mb_per_second"], 1140.8)
        self.assertEqual(result["cold_to_warm_wall_ratio"], 0.985)
        self.assertEqual(result["wall_seconds"], 1.235)

    def test_publish_checks_expected_cold_validity_by_input_label(self):
        valid = {
            "cache_state_label": "cold",
            "purge_after_scan": True,
            "purge_evidence": {"success": True},
            "selected_audio_bytes": 1024**3,
            "standby_cache_bytes_at_start": 1024**3,
        }
        superseded = {**valid, "purge_after_scan": False}
        validate_run_validity(valid, True)
        validate_run_validity(superseded, False)
        with self.assertRaises(ValueError):
            validate_run_validity(valid, False)
        with self.assertRaises(ValueError):
            validate_run_validity(superseded, True)

    def test_warm_full_candidate_indices_are_checked(self):
        record = {
            "config": {
                "mode": "shared",
                "workers": 12,
                "intra_threads": 4,
                "prepare": "candidate",
            },
            "clip_count": 14380,
            "wall_seconds": 623.352,
        }
        aggregate = {"clip_count": 14380, "wall_seconds": 623.352}
        validate_warm_full_candidate(record, aggregate)
        validate_warm_full_candidate({**record, "wall_seconds": 623.3517}, aggregate)
        with self.assertRaises(ValueError):
            validate_warm_full_candidate(
                {**record, "config": {**record["config"], "workers": 8}},
                aggregate,
            )
        with self.assertRaises(ValueError):
            validate_warm_full_candidate(record, {**aggregate, "wall_seconds": 1})

    def test_run_row_reuses_sweep_validity_and_streamed_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            clip = {
                "index": 0,
                "assessment_kind": "speech-recognized",
                "detail": None,
                "bounded_output": None,
                "words": [{"text": "example", "start": 0.0, "end": 0.5}],
            }
            (root / "cold.clips.jsonl").write_text(
                json.dumps(clip) + "\n", encoding="utf-8"
            )
            (root / "warm.clips.jsonl").write_text(
                json.dumps(clip) + "\n", encoding="utf-8"
            )
            run = {
                "config_id": "config",
                "config": {
                    "mode": "sequential",
                    "workers": 1,
                    "intra_threads": 4,
                    "prepare": "production",
                },
                "clip_count": 1,
                "audio_seconds": 0.5,
                "wall_seconds": 1.0,
                "rtf": 2.0,
                "peak_working_set_bytes": 1024**3,
                "standby_cache_bytes_at_start": 1024**2,
                "selected_audio_bytes": 2 * 1024**3,
                "cache_state_label": "cold",
                "purge_after_scan": True,
                "purge_evidence": {
                    "before_standby_cache_bytes": 3 * 1024**3,
                    "after_standby_cache_bytes": 1024**2,
                    "success": True,
                },
                "machine_cpu_utilisation": 0.5,
                "process_cpu_utilisation": 12.0,
                "stage_busy_seconds": {
                    "read_verify": 0.1,
                    "prepare": 0.2,
                    "recognize": 0.3,
                    "align": 0.3,
                    "other": 0.1,
                },
                "run_digest": "a" * 64,
                "clips_file": "cold.clips.jsonl",
            }
            warm = {
                "config_id": "config",
                "run_digest": "a" * 64,
                "clips_file": "warm.clips.jsonl",
            }
            result = run_row(
                run,
                root / "runs.jsonl",
                "test-cold",
                warm,
                root / "warm-runs.jsonl",
                2.0,
            )

            self.assertTrue(result["cold_window_valid"])
            self.assertEqual(result["purge_evidence"]["success"], True)
            self.assertEqual(
                result["identity_vs_warm_reference"]["clip_count_compared"], 1
            )
            self.assertEqual(
                result["identity_vs_warm_reference"]["byte_identical_timing_count"], 1
            )
            self.assertEqual(result["stage_busy_seconds"]["read_verify"], 0.1)
            self.assertEqual(result["cold_to_warm_wall_ratio"], 0.5)
            superseded = {
                **run,
                "cache_state_label": "cold",
                "clips_file": "cold.clips.jsonl",
            }
            superseded.pop("purge_after_scan")
            superseded.pop("purge_evidence")
            invalid = run_row(
                superseded,
                root / "runs.jsonl",
                "superseded",
                warm,
                root / "warm-runs.jsonl",
                2.0,
            )
            self.assertFalse(invalid["cold_window_valid"])
            self.assertEqual(
                invalid["cold_window_note"],
                "audio re-warmed by the pre-window scan",
            )

    def test_identity_counts_report_actual_mismatches(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            a = root / "a.jsonl"
            b = root / "b.jsonl"
            first = {
                "index": 0,
                "assessment_kind": "speech-recognized",
                "detail": None,
                "bounded_output": None,
                "words": [],
            }
            second = {**first, "words": [{"text": "different", "start": 0, "end": 1}]}
            a.write_text(json.dumps(first) + "\n", encoding="utf-8")
            b.write_text(json.dumps(second) + "\n", encoding="utf-8")
            actual = identity_counts(
                {"clips_file": str(a), "run_digest": "same"},
                {"clips_file": str(b), "run_digest": "same"},
            )
            self.assertEqual(actual["clip_count_compared"], 1)
            self.assertEqual(actual["identical_assessment_count"], 1)
            self.assertEqual(actual["identical_words_count"], 0)
            self.assertEqual(actual["byte_identical_timing_count"], 0)

    def test_probe_summary_reads_utf16_and_retains_only_aggregates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            probe = {
                "files": 100,
                "bytes": 300,
                "first_mb_per_second": 800.0,
                "second_mb_per_second": 1000.0,
                "first_to_second_seconds_ratio": 1.25,
                "clips_file": "must not be retained",
            }
            purge = {
                "before_standby_cache_bytes": 3 * 1024**3,
                "after_standby_cache_bytes": 1024**2,
                "success": True,
            }
            for name in ("probe1", "probe2"):
                (root / name).write_text(json.dumps(probe), encoding="utf-16")
            for name in ("purge1", "purge2"):
                (root / name).write_text(json.dumps(purge), encoding="utf-16")
            result = probe_summary(
                (root / "probe1", root / "probe2"),
                (root / "purge1", root / "purge2"),
            )
            self.assertEqual(result["probes"][0]["files"], 100)
            self.assertEqual(result["purges"][0]["after_standby_cache_gib"], 1 / 1024)
            self.assertNotIn("clips_file", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
