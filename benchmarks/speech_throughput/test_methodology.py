from __future__ import annotations

import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import aggregate
import numpy as np
from aggregate import (
    compare,
    compare_streams,
    no_identifiers,
)
from batching import _timings_differ
from check_privacy import files_to_check
from common import (
    WorkItem,
    bounded_utilisation,
    cpu_time_delta,
    memory_projection,
    run_digest,
    sampled,
)
from publish import round_published
from resample_candidate import phase_table_resample
from sweep import PRESETS, aborted_record, load_configs, select_preparation

from muteinous.core.audio.resample import _resample


class MethodologyTests(unittest.TestCase):
    def test_published_measurements_are_rounded_by_unit(self) -> None:
        value = {
            "wall_seconds": 1.23456,
            "speedup_vs_baseline": 1.23456,
            "rtf": 0.123456,
            "throughput_audio_seconds_per_second": 12.3456,
            "machine_cpu_utilisation": 0.87654,
            "peak_working_set_gib": 1.236,
            "seconds_per_audio_second": 0.123456,
            "per_second_cost_seconds": {"prepare": 0.123456},
            "count": 3,
            "digest": "1234567890abcdef",
        }
        self.assertEqual(
            round_published(value),
            {
                "wall_seconds": 1.235,
                "speedup_vs_baseline": 1.235,
                "rtf": 0.1235,
                "throughput_audio_seconds_per_second": 12.35,
                "machine_cpu_utilisation": 0.877,
                "peak_working_set_gib": 1.24,
                "seconds_per_audio_second": 0.12346,
                "per_second_cost_seconds": {"prepare": 0.12346},
                "count": 3,
                "digest": "1234567890abcdef",
            },
        )

    def test_privacy_checker_skips_bytecode_and_cache_directories(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "__pycache__"
            cache.mkdir()
            (cache / "module.py").write_bytes(b"ignored")
            (root / "module.pyc").write_bytes(b"ignored")
            included = root / "module.py"
            included.write_bytes(b"checked")
            self.assertEqual(files_to_check(root), [included])

    def test_sampling_is_seeded_and_scan_ordered(self) -> None:
        items = [
            WorkItem(i, str(i), str(i), "fp", "wav", {"rate": 1, "frames": 1}, str(i))
            for i in range(20)
        ]
        first = sampled(items, 7, 42)
        self.assertEqual(first, sampled(items, 7, 42))
        self.assertEqual(
            [item.index for item in first], sorted(item.index for item in first)
        )

    def test_digest_ignores_completion_order_and_tracks_timing(self) -> None:
        one = {
            "index": 0,
            "assessment_kind": "speech-recognized",
            "detail": None,
            "bounded_output": False,
            "transcript": "hi",
            "words": [{"text": "hi", "start": 0.1, "end": 0.2}],
        }
        two = dict(one, index=1)
        self.assertEqual(run_digest([one, two]), run_digest([two, one]))
        changed = dict(two, words=[{"text": "hi", "start": 0.11, "end": 0.2}])
        self.assertNotEqual(run_digest([one, two]), run_digest([one, changed]))
        self.assertEqual(
            run_digest([one]),
            run_digest([dict(one, prepare="candidate")]),
        )

    def test_memory_projection_refuses_over_limit(self) -> None:
        self.assertEqual(memory_projection(2, 7), 6.2)
        with self.assertRaises(ValueError):
            memory_projection(8, 20)

    def test_shared_memory_projection_uses_one_pipeline(self) -> None:
        self.assertAlmostEqual(
            memory_projection(10, 8, mode="shared", intra_threads=4), 7.6
        )
        self.assertAlmostEqual(
            memory_projection(12, 9, mode="shared", intra_threads=4), 8.4
        )
        self.assertEqual(memory_projection(10, 30, mode="threads"), 27.0)
        self.assertEqual(memory_projection(10, 30, mode="processes"), 27.0)

    def test_shared_wide_preset_and_prepare_selection(self) -> None:
        rows = PRESETS["shared-wide"]
        self.assertEqual(
            {(row["workers"], row["intra_threads"]) for row in rows},
            {
                (workers, threads)
                for workers in (8, 10, 12, 16, 24)
                for threads in (1, 2, 3, 4)
                if workers * threads <= 64
            },
        )
        self.assertTrue(all(row["mode"] == "shared" for row in rows))
        selected = select_preparation(rows, "candidate")
        self.assertTrue(all(row["prepare"] == "candidate" for row in selected))
        self.assertTrue(
            all(
                row["prepare"] == "production"
                for row in select_preparation(rows, "production")
            )
        )
        self.assertTrue(
            all(
                row["prepare"] == "candidate"
                for row in select_preparation(
                    PRESETS["candidate-threads-sweep"], "production"
                )
            )
        )

    def test_aborted_record_contract(self) -> None:
        record = aborted_record("abc", {"mode": "threads"}, "timeout", "deadline")
        self.assertEqual(record["status"], "timeout")
        self.assertTrue(record["aborted"])
        self.assertEqual(record["partial"], {"clip_count": 0, "completed_clips": 0})
        self.assertEqual(record["errors"], ["deadline"])
        with self.assertRaises(ValueError):
            aborted_record("abc", {}, "completed", "")

    def test_configuration_accepts_inline_and_file_json(self) -> None:
        config = {"mode": "threads", "workers": 2, "intra_threads": 2}
        inline = '{"mode":"threads","workers":2,"intra_threads":2}'
        self.assertEqual(load_configs(inline, None), [config])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            self.assertEqual(load_configs(str(path), None), [config])

    def test_configuration_requires_a_json_object(self) -> None:
        with self.assertRaises(ValueError):
            load_configs("[]", None)

    def test_alignment_batching_ignores_floating_point_roundoff(self) -> None:
        baseline = [(0.1, 0.2), (None, None)]
        roundoff = [(0.100000000000001, 0.2), (None, None)]
        changed = [(0.1001, 0.2), (None, None)]
        self.assertFalse(_timings_differ(roundoff, baseline))
        self.assertTrue(_timings_differ(changed, baseline))

    def test_window_cpu_delta_excludes_pre_window_work(self) -> None:
        self.assertEqual(cpu_time_delta((100.0, 40.0), (102.5, 41.0)), 3.5)

    def test_worker_utilisation_is_bounded_by_one(self) -> None:
        self.assertEqual(bounded_utilisation(12.0, 10.0), 1.0)
        self.assertEqual(bounded_utilisation(5.0, 10.0), 0.5)
        self.assertIsNone(bounded_utilisation(5.0, 0.0))

    def test_phase_candidate_preserves_resampler_formula_within_float32_rounding(
        self,
    ) -> None:
        samples = [0.05 * (index % 9 - 4) for index in range(1600)]
        expected = _resample(np.asarray(samples), 48000)
        actual = phase_table_resample(np.asarray(samples), 48000)
        self.assertEqual(actual.dtype, expected.dtype)
        self.assertEqual(actual.shape, expected.shape)
        self.assertLessEqual(float(abs(expected - actual).max(initial=0)), 1e-6)

    def test_public_aggregate_identifier_screen(self) -> None:
        self.assertTrue(no_identifiers('{"wall_seconds":1}', None))
        windows_path = "C:" + chr(92) + "private"
        self.assertFalse(no_identifiers(json.dumps({"path": windows_path}), None))

    def test_candidate_presets_define_prepare_axis(self) -> None:
        from sweep import PRESETS

        self.assertEqual(
            {row["intra_threads"] for row in PRESETS["candidate-threads-sweep"]},
            {1, 2, 4, 8},
        )
        rows = PRESETS["candidate-concurrency-sweep"]
        self.assertTrue(all(row["prepare"] == "candidate" for row in rows))
        self.assertTrue(
            all(row["workers"] * row["intra_threads"] <= 32 for row in rows)
        )
        self.assertEqual({row["mode"] for row in rows}, {"processes", "shared"})

    def test_streamed_comparison_joins_completion_order_rows(self) -> None:
        rows = [
            {
                "index": index,
                "assessment_kind": "speech-recognized",
                "detail": None,
                "bounded_output": False,
                "words": [{"text": str(index), "start": 0.1, "end": 0.2}],
            }
            for index in range(2)
        ]
        with tempfile.TemporaryDirectory() as directory:
            baseline = Path(directory) / "baseline.jsonl"
            other = Path(directory) / "other.jsonl"
            baseline.write_text(
                "\n".join(json.dumps(row) for row in rows), encoding="utf-8"
            )
            other.write_text(
                "\n".join(json.dumps(row) for row in reversed(rows)),
                encoding="utf-8",
            )
            result = compare_streams(baseline, other, "same", "same")
        self.assertEqual(result["clip_count_compared"], 2)
        self.assertEqual(result["identical_words_count"], 2)
        self.assertTrue(result["digest_equal"])

    def test_compare_reads_indexed_streamed_run_records(self) -> None:
        clip = {
            "index": 0,
            "assessment_kind": "recognized",
            "detail": None,
            "bounded_output": False,
            "words": [{"text": "x", "start": 0.1, "end": 0.2}],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            left_clips, right_clips = root / "a.jsonl", root / "b.jsonl"
            left_clips.write_text(json.dumps(clip) + "\n", encoding="utf-8")
            right_clips.write_text(json.dumps(clip) + "\n", encoding="utf-8")
            runs = root / "runs.jsonl"
            runs.write_text(
                "\n".join(
                    json.dumps({"clips_file": str(path), "run_digest": "same"})
                    for path in (left_clips, right_clips)
                ),
                encoding="utf-8",
            )
            output = StringIO()
            with (
                patch(
                    "sys.argv",
                    [
                        "aggregate.py",
                        "compare",
                        "--baseline",
                        str(runs),
                        "--baseline-index",
                        "0",
                        "--other",
                        str(runs),
                        "--other-index",
                        "1",
                    ],
                ),
                redirect_stdout(output),
            ):
                aggregate.main()
            result = json.loads(output.getvalue())
        self.assertEqual(result["clip_count_compared"], 1)
        self.assertEqual(result["identical_assessment_count"], 1)
        self.assertEqual(result["identical_words_count"], 1)
        self.assertEqual(result["byte_identical_timing_count"], 1)

    def test_committed_harness_text_is_privacy_scrubbed(self) -> None:
        root = Path(__file__).parent
        windows_user = "C:" + chr(92) + "Users"
        app_data = "App" + "Data"
        drive_path = re.compile(r"(?i)\b[A-Z]:[\\/]")
        for path in root.rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.suffix.lower() not in {".py", ".md", ".json", ".txt"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn(windows_user, text, str(path))
            self.assertNotIn(app_data, text, str(path))
            self.assertIsNone(drive_path.search(text), str(path))

    def test_comparison_distinguishes_word_and_timing_identity(self) -> None:
        base_clip = {
            "index": 0,
            "assessment_kind": "speech-recognized",
            "detail": None,
            "bounded_output": False,
            "words": [{"text": "word", "start": 0.1, "end": 0.2}],
        }
        changed = dict(base_clip, words=[{"text": "word", "start": 0.12, "end": 0.2}])
        result = compare(
            {"clips": [base_clip], "run_digest": "a"},
            {"clips": [changed], "run_digest": "b"},
        )
        self.assertEqual(result["identical_assessment_count"], 1)
        self.assertEqual(result["identical_words_count"], 1)
        self.assertEqual(result["byte_identical_timing_count"], 0)
        self.assertAlmostEqual(result["max_timing_difference_seconds"], 0.02)
        self.assertFalse(result["digest_equal"])


if __name__ == "__main__":
    unittest.main()
