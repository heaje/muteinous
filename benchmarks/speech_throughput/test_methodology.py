from __future__ import annotations

import json
import re
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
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
from cold_cache import (
    enable_profile_privilege,
    purge_lists,
    purge_succeeded,
)
from cold_cache import probe as cold_probe
from common import (
    WorkItem,
    analyze_occurrence,
    analyze_prepared_occurrence,
    bounded_utilisation,
    cpu_time_delta,
    memory_projection,
    run_digest,
    sampled,
)
from prepare_scaling import _total_cpu_seconds
from publish import (
    markdown_table,
    reference_verification_markdown,
    reference_verification_rows,
    repeat_summary,
    round_published,
    sweep_row,
    sweep_set,
)
from resample_candidate import (
    _downstream,
    phase_table_resample,
    prepare_baseline,
    prepare_candidate,
)
from resample_diagnosis import (
    diagnose,
    distance_errors,
    is_power_of_two,
    noise_comparison,
)
from sweep import (
    PRESETS,
    _clip_output_path,
    aborted_record,
    load_configs,
    select_preparation,
)

from muteinous.core.audio.resample import _resample
from muteinous.core.speech.analysis import (
    analyze_clip,
)
from muteinous.core.speech.stages import ClipAnalysisError, Recognition
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import WordTiming


class MethodologyTests(unittest.TestCase):
    def test_cold_cache_privilege_failure_is_clear(self) -> None:
        class FakeAdvapi:
            def OpenProcessToken(self, *_args: object) -> bool:
                return False

        class FakeKernel:
            def GetCurrentProcess(self) -> int:
                return 1

        with (
            patch("cold_cache.ctypes.get_last_error", return_value=6, create=True),
            self.assertRaisesRegex(RuntimeError, "OpenProcessToken failed"),
        ):
            enable_profile_privilege(FakeAdvapi(), FakeKernel())

    def test_cold_cache_purge_commands_are_flush_then_purge(self) -> None:
        commands: list[int] = []

        class FakeNtdll:
            def NtSetSystemInformation(
                self, _kind: int, pointer: object, _size: int
            ) -> int:
                commands.append(pointer._obj.value)
                return 0

        purge_lists(FakeNtdll())
        self.assertEqual(commands, [3, 4])

    def test_cold_cache_purge_success_threshold(self) -> None:
        gib = 1024**3
        self.assertTrue(purge_succeeded(4 * gib, 0.4 * gib))
        self.assertFalse(purge_succeeded(4 * gib, 0.5 * gib))
        self.assertFalse(purge_succeeded(8 * gib, 0.9 * gib))

    def test_sweep_publication_includes_cache_evidence_and_label(self) -> None:
        row = {
            "config": {"mode": "sequential", "workers": 1, "intra_threads": 1},
            "wall_seconds": 1.0,
            "standby_cache_bytes_at_start": 1.2345 * 1024**3,
            "cache_state_label": "cold",
        }
        published = sweep_row(row, None)
        self.assertEqual(round_published(published)["standby_cache_gib_at_start"], 1.23)
        self.assertEqual(published["cache_state_label"], "cold")
        old_row = sweep_row({"config": {}}, None)
        self.assertIsNone(old_row["standby_cache_gib_at_start"])
        self.assertIsNone(old_row["cache_state_label"])

    def test_cold_cache_probe_aggregates_without_paths(self) -> None:
        import wave

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for index in range(3):
                path = root / f"sample-{index}.wav"
                with wave.open(str(path), "wb") as stream:
                    stream.setnchannels(1)
                    stream.setsampwidth(2)
                    stream.setframerate(16000)
                    stream.writeframes(bytes(3200))
            result = cold_probe(root, 2, 17)
        encoded = json.dumps(result)
        self.assertEqual(result["files"], 2)
        self.assertEqual(result["bytes"], 6488)
        self.assertNotRegex(encoded, r"[A-Za-z]:[\\/]|[\\/]")
        self.assertGreaterEqual(result["first_seconds"], 0)
        self.assertGreaterEqual(result["second_seconds"], 0)

    def test_resample_power_two_position_predicate(self) -> None:
        self.assertTrue(is_power_of_two(1))
        self.assertTrue(is_power_of_two(16))
        self.assertFalse(is_power_of_two(0))
        self.assertFalse(is_power_of_two(160))
        self.assertEqual(distance_errors(48000)["production_max_abs_error_vs_exact"], 0)

    def test_resample_diagnosis_smoke(self) -> None:
        result = diagnose((48000,), (0.01,))
        self.assertEqual(result["hybrid_bit_identical_cases"], 1)
        self.assertEqual(result["hybrid_case_count"], 1)
        comparison = noise_comparison(44100, 25.0)
        self.assertGreater(comparison["fraction_samples_differ_float32"], 0)
        self.assertGreater(comparison["max_abs_difference_float32"], 0)

    def test_process_pool_cpu_uses_parent_plus_worker_reports_once(self) -> None:
        reports = [
            SimpleNamespace(before=(2.0, 1.0), after=(2.5, 1.0)),
            SimpleNamespace(before=(3.0, 1.0), after=(3.5, 1.0)),
            SimpleNamespace(before=(4.0, 1.0), after=(4.5, 1.0)),
        ]
        worker_deltas = [
            cpu_time_delta(report.before, report.after) for report in reports
        ]
        total = _total_cpu_seconds("processes", 0.25, worker_deltas)
        self.assertEqual(total, 1.75)

    def test_harness_analysis_section_matches_production_for_controlled_cases(
        self,
    ) -> None:
        class Gate:
            def __init__(self, result: bool) -> None:
                self.result = result
                self.calls = 0

            def has_speech(self, samples: np.ndarray) -> bool:
                self.calls += 1
                return self.result

        class Recognizer:
            max_clip_seconds = 10.0

            def __init__(self, result: Recognition | Exception) -> None:
                self.result = result
                self.calls = 0

            def recognize(self, samples: np.ndarray, cancelled: object) -> Recognition:
                self.calls += 1
                if isinstance(self.result, Exception):
                    raise self.result
                return self.result

        class Aligner:
            max_clip_seconds = 10.0

            def __init__(self, result: tuple[WordTiming, ...] | Exception) -> None:
                self.result = result
                self.calls = 0

            def align(
                self, samples: np.ndarray, words: tuple[str, ...], cancelled: object
            ) -> tuple[WordTiming, ...]:
                self.calls += 1
                if isinstance(self.result, Exception):
                    raise self.result
                return self.result

        word = WordTiming("hello", 0.1, 0.2)
        cases = (
            (
                "silent",
                np.zeros(160, dtype=np.float32),
                1.0,
                True,
                Recognition("", ()),
                (),
            ),
            (
                "gate-skipped",
                np.ones(160, dtype=np.float32),
                1.0,
                False,
                Recognition("", ()),
                (),
            ),
            (
                "over-limit",
                np.ones(160, dtype=np.float32),
                1801.0,
                True,
                Recognition("", ()),
                (),
            ),
            (
                "no-words",
                np.ones(160, dtype=np.float32),
                1.0,
                True,
                Recognition("", ()),
                (),
            ),
            (
                "transcript-without-words",
                np.ones(160, dtype=np.float32),
                1.0,
                True,
                Recognition("orphan", ()),
                (),
            ),
            (
                "aligner-failure",
                np.ones(160, dtype=np.float32),
                1.0,
                True,
                Recognition("hello", ("hello",)),
                ClipAnalysisError("align failed"),
            ),
            (
                "aligner-different",
                np.ones(160, dtype=np.float32),
                1.0,
                True,
                Recognition("hello", ("hello",)),
                (WordTiming("other", 0.1, 0.2),),
            ),
            (
                "success",
                np.ones(160, dtype=np.float32),
                1.0,
                True,
                Recognition("hello", ("hello",)),
                (word,),
            ),
        )
        item = WorkItem(
            0, "segment", "asset", "fingerprint", "wav", {"rate": 16, "frames": 16}, ""
        )
        for name, samples, duration, gate_result, recognition, alignment in cases:
            with self.subTest(case=name):
                case_item = WorkItem(
                    item.index,
                    item.segment_id,
                    item.asset_id,
                    item.fingerprint,
                    item.format_id,
                    {"rate": 1, "frames": int(duration)},
                    item.path,
                )
                gate = Gate(gate_result)
                recognizer = Recognizer(recognition)
                aligner = Aligner(alignment)
                pipeline = SimpleNamespace(
                    gate=gate,
                    recognizer=recognizer,
                    aligner=aligner,
                    max_clip_seconds=10.0,
                )
                actual_assessment, actual_result, _ = analyze_prepared_occurrence(
                    case_item, pipeline, samples
                )
                expected_assessment, expected_result = analyze_clip(
                    SegmentKey("local-corpus", case_item.segment_id),
                    samples,
                    duration,
                    pipeline,
                    lambda: False,
                )
                self.assertEqual(
                    (
                        actual_assessment.kind,
                        actual_assessment.detail,
                        actual_assessment.bounded_output,
                    ),
                    (
                        expected_assessment.kind,
                        expected_assessment.detail,
                        expected_assessment.bounded_output,
                    ),
                )
                self.assertEqual(actual_result, expected_result)
                self.assertEqual(
                    None
                    if actual_result is None
                    else [
                        (part.text, part.start, part.end)
                        for part in actual_result.words
                    ],
                    None
                    if expected_result is None
                    else [
                        (part.text, part.start, part.end)
                        for part in expected_result.words
                    ],
                )

    def test_over_limit_occurrence_does_not_open_source(self) -> None:
        item = WorkItem(
            0,
            "segment",
            "asset",
            "fingerprint",
            "wav",
            {"rate": 1, "frames": 1801},
            "",
        )
        pipeline = SimpleNamespace(max_clip_seconds=10.0)
        with patch("common.open_stable_source") as open_source:
            record = analyze_occurrence(item, pipeline, verify_reference=True)
        open_source.assert_not_called()
        self.assertEqual(record["assessment_kind"], "not-assessed")
        self.assertEqual(record["reference_checked"], 1)
        self.assertEqual(record["reference_mismatches"], 0)

    def test_multi_piece_prepared_analysis_matches_production_and_accumulates_stage_times(
        self,
    ) -> None:
        class Gate:
            def has_speech(self, samples: np.ndarray) -> bool:
                return True

        class Recognizer:
            max_clip_seconds = 1.0

            def __init__(self) -> None:
                self.calls = 0

            def recognize(self, samples: np.ndarray, cancelled: object) -> Recognition:
                self.calls += 1
                time.sleep(0.001)
                return Recognition("hello", ("hello",))

        class Aligner:
            max_clip_seconds = 1.0

            def __init__(self) -> None:
                self.calls = 0

            def align(
                self, samples: np.ndarray, words: tuple[str, ...], cancelled: object
            ) -> tuple[WordTiming, ...]:
                self.calls += 1
                time.sleep(0.001)
                return tuple(WordTiming(word, 0.1, 0.2) for word in words)

        samples = np.ones(32000, dtype=np.float32)
        item = WorkItem(
            0,
            "segment",
            "asset",
            "fingerprint",
            "wav",
            {"rate": 16000, "frames": len(samples)},
            "",
        )
        recognizer = Recognizer()
        aligner = Aligner()
        pipeline = SimpleNamespace(
            gate=Gate(),
            recognizer=recognizer,
            aligner=aligner,
            max_clip_seconds=1.0,
        )

        actual_assessment, actual_result, times = analyze_prepared_occurrence(
            item, pipeline, samples
        )
        actual_calls = recognizer.calls
        actual_align_calls = aligner.calls
        expected_assessment, expected_result = analyze_clip(
            SegmentKey("local-corpus", item.segment_id),
            samples,
            item.duration,
            pipeline,
            lambda: False,
        )

        self.assertGreater(actual_calls, 1)
        self.assertEqual(actual_calls, actual_align_calls)
        self.assertEqual(
            (actual_assessment, actual_result),
            (expected_assessment, expected_result),
        )
        self.assertGreater(times["recognize"], 0)
        self.assertGreater(times["align"], 0)

    def test_repeated_sweep_configurations_are_labeled_and_summarized(self) -> None:
        config = {
            "prepare": "candidate",
            "mode": "shared",
            "workers": 8,
            "intra_threads": 2,
        }
        rows_by_path = {
            Path("first"): [
                {
                    "config_id": "same",
                    "config": config,
                    "wall_seconds": 4.0,
                    "run_digest": "a",
                }
            ],
            Path("second"): [
                {
                    "config_id": "same",
                    "config": config,
                    "wall_seconds": 5.0,
                    "run_digest": "b",
                }
            ],
        }
        with patch("publish.read_jsonl", side_effect=lambda path: rows_by_path[path]):
            rows = sweep_set(list(rows_by_path))
        self.assertEqual(
            [(row["repeat_index"], row["repeat_count"]) for row in rows],
            [(1, 2), (2, 2)],
        )
        summary = repeat_summary(rows)
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]["config_id"], "same")
        self.assertEqual(summary[0]["wall_seconds"], [4.0, 5.0])
        self.assertAlmostEqual(
            summary[0]["relative_spread_percent"], 22.222222, places=5
        )

    def test_sweep_set_drops_only_shared_memory_refusals_superseded_elsewhere(
        self,
    ) -> None:
        superseded_config = {
            "prepare": "candidate",
            "mode": "shared",
            "workers": 8,
            "intra_threads": 2,
        }
        unsuperseded_config = {
            "prepare": "candidate",
            "mode": "shared",
            "workers": 10,
            "intra_threads": 1,
        }
        superseded = aborted_record(
            "superseded", superseded_config, "aborted-memory", "projection refused"
        )
        unsuperseded = aborted_record(
            "unsuperseded",
            unsuperseded_config,
            "aborted-memory",
            "projection refused",
        )
        completed = {
            "config_id": "superseded",
            "config": superseded_config,
            "status": "completed",
            "aborted": False,
            "wall_seconds": 2.0,
            "run_digest": "digest",
        }
        rows_by_path = {
            Path("refusals"): [superseded, unsuperseded],
            Path("completed"): [completed],
        }
        with patch("publish.read_jsonl", side_effect=lambda path: rows_by_path[path]):
            rows = sweep_set(list(rows_by_path))
        self.assertEqual(
            [(row["config_id"], row["status"]) for row in rows],
            [("unsuperseded", "aborted-memory"), ("superseded", "completed")],
        )
        refusal = rows[0]
        self.assertEqual(refusal["cause"], "projection refused")
        self.assertTrue(refusal["failures"])
        self.assertIn(
            "True (cause: projection refused)",
            markdown_table("Synthetic sweeps", [refusal]),
        )
        self.assertEqual(superseded["cause"], "projection refused")
        self.assertEqual(unsuperseded["cause"], "projection refused")
        process_refusal = aborted_record(
            "process",
            {**unsuperseded_config, "mode": "processes"},
            "aborted-memory",
            "private diagnostic",
        )
        self.assertIn("cause", process_refusal)
        self.assertNotIn("cause", sweep_row(process_refusal, None))

    def test_sweep_set_retains_superseded_non_shared_memory_refusal(self) -> None:
        config = {
            "prepare": "candidate",
            "mode": "processes",
            "workers": 10,
            "intra_threads": 2,
        }
        refusal = aborted_record("same-config", config, "aborted-memory", "refused")
        completed = {
            "config_id": "same-config",
            "config": config,
            "status": "completed",
            "aborted": False,
            "wall_seconds": 2.0,
            "run_digest": "digest",
        }
        rows_by_path = {
            Path("refusal"): [refusal],
            Path("completed"): [completed],
        }
        with patch("publish.read_jsonl", side_effect=lambda path: rows_by_path[path]):
            rows = sweep_set(list(rows_by_path))
        self.assertEqual(
            [(row["status"], row["mode"]) for row in rows],
            [("aborted-memory", "processes"), ("completed", "processes")],
        )

    def test_sweep_set_requires_completed_superseding_run_in_another_input(
        self,
    ) -> None:
        config = {
            "prepare": "candidate",
            "mode": "shared",
            "workers": 8,
            "intra_threads": 2,
        }
        refusal = aborted_record("same-config", config, "aborted-memory", "refused")
        completed = {
            "config_id": "same-config",
            "config": config,
            "status": "completed",
            "aborted": False,
            "wall_seconds": 2.0,
            "run_digest": "digest",
        }
        input_path = Path("same-input")
        with patch("publish.read_jsonl", return_value=[refusal, completed]):
            rows = sweep_set([input_path])
        self.assertEqual(
            [row["status"] for row in rows],
            ["aborted-memory", "completed"],
        )

    def test_repeated_sweep_runs_use_distinct_clip_output_paths(self) -> None:
        raw = Path("runs.jsonl")
        clips = Path("run.clips.jsonl")
        self.assertEqual(_clip_output_path(raw, clips, "abc", 1, 1, False), clips)
        self.assertEqual(
            _clip_output_path(raw, clips, "abc", 2, 1, False),
            Path("run.clips.repeat-2.jsonl"),
        )
        self.assertEqual(
            _clip_output_path(raw, Path("run.clips.repeat-2.jsonl"), "abc", 2, 1, True),
            Path("run.clips.repeat-2.jsonl"),
        )

    def test_reference_verification_publication_is_allowlisted_and_separate(
        self,
    ) -> None:
        record = {
            "config": {
                "mode": "shared",
                "workers": 12,
                "intra_threads": 4,
                "prepare": "candidate",
            },
            "clip_count": 320,
            "reference_checked": 320,
            "reference_mismatches": 0,
            "run_digest": "0123456789abcdef",
            "status": "completed",
            "wall_seconds": 99.0,
            "clips_file": "private/path",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "verification.jsonl"
            path.write_text(
                "".join(json.dumps(record) + "\n" for _ in range(3)),
                encoding="utf-8",
            )
            rows = reference_verification_rows(((path, "synthetic", 320),))
        self.assertEqual(len(rows), 3)
        self.assertEqual(
            rows[0],
            {
                "dataset": "synthetic",
                "mode": "shared",
                "workers": 12,
                "intra_threads": 4,
                "prepare": "candidate",
                "clip_count": 320,
                "reference_checked": 320,
                "reference_mismatches": 0,
                "run_digest": "0123456789ab",
                "status": "completed",
            },
        )
        markdown = reference_verification_markdown(rows)
        self.assertIn("reference_mismatches", markdown)
        self.assertNotIn("wall_seconds", markdown)
        self.assertNotIn("private/path", markdown)

    def test_aggregate_speedups_use_production_sequential_t4_for_all_rows(
        self,
    ) -> None:
        rows = aggregate.aggregate(
            [
                {
                    "config_id": "candidate",
                    "config": {
                        "prepare": "candidate",
                        "mode": "sequential",
                        "workers": 1,
                        "intra_threads": 4,
                    },
                    "wall_seconds": 5.0,
                    "clips": [],
                },
                {
                    "config_id": "production",
                    "config": {
                        "prepare": "production",
                        "mode": "sequential",
                        "workers": 1,
                        "intra_threads": 4,
                    },
                    "wall_seconds": 10.0,
                    "clips": [],
                },
            ]
        )
        self.assertEqual(rows[0]["speedup_vs_sequential_t4"], 2.0)
        self.assertEqual(rows[1]["speedup_vs_sequential_t4"], 1.0)
        self.assertEqual(
            aggregate.SPEEDUP_BASELINE_HEADER,
            "# Speedup baseline: production sequential, T=4",
        )

    def test_identity_differences_survive_publish_rounding(self) -> None:
        self.assertEqual(
            round_published({"max_timing_difference_seconds": 1e-9})[
                "max_timing_difference_seconds"
            ],
            1e-9,
        )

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

    def test_resample_downstream_uses_per_output_baseline(self) -> None:
        record = {
            "index": 0,
            "assessment_kind": "silent",
            "detail": None,
            "bounded_output": False,
            "transcript": None,
            "words": [],
        }
        with (
            patch(
                "resample_candidate.analyze_occurrence", return_value=record
            ) as analyze,
            patch(
                "resample_candidate.compare",
                return_value={"digest_equal": True},
            ) as compare,
        ):
            result = _downstream([object()], object())

        self.assertIs(
            analyze.call_args_list[0].kwargs["prepare_audio"], prepare_baseline
        )
        self.assertIs(
            analyze.call_args_list[1].kwargs["prepare_audio"], prepare_candidate
        )
        compare.assert_called_once()
        self.assertEqual(result, {"digest_equal": True})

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
