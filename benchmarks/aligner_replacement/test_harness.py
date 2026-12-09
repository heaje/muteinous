"""Fast contract tests for the local aligner replacement harness."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from evaluate import (
    Evaluator,
    _recognized_words_in_lexicon,
    backend_views,
    call_order_difference_summary,
    compare_repeat_rows,
    hallucination_control_audio,
    iou,
    main,
    metrics,
    normalize_word,
    ordinal_word_matches,
    parse_memory_report,
    percentile,
    privacy_check,
    run_real_audio,
    run_shared_concurrency,
    safe_aggregate,
    successful_audio_seconds,
    timing_difference_summary,
)
from synth_corpus import concatenate_truth

from muteinous.models.speech import WordTiming


class MetricsTests(unittest.TestCase):
    def test_ground_truth_failure_rows_preserve_word_pairing(self) -> None:
        class FakeAligner:
            max_clip_seconds = 10

            def __init__(self) -> None:
                self.calls = 0

            def align(
                self, samples: np.ndarray, words: tuple[str, ...], cancelled: object
            ):
                self.calls += 1
                if samples[0] == 1:
                    raise RuntimeError("expected fake failure")
                return (WordTiming(words[0], 0.1, 0.2),)

        aligner = FakeAligner()
        evaluator = Evaluator.__new__(Evaluator)
        evaluator.aligners = {"fake": aligner}
        with patch(
            "evaluate.load_wav",
            side_effect=[
                (np.array([1], dtype=np.float32), 1.0),
                (np.array([2], dtype=np.float32), 1.0),
            ],
        ):
            failed, _ = evaluator.clip(
                Path("ordinal-1.wav"),
                "speech",
                ("first", "second"),
                [{"text": "first"}, {"text": "second"}],
                1,
            )
            succeeded, _ = evaluator.clip(
                Path("ordinal-2.wav"),
                "speech",
                ("third",),
                [{"text": "third"}],
                1,
            )
        self.assertEqual(len(failed[0]["words"]), 2)
        self.assertEqual(
            failed[0]["words"][1],
            {
                "text": "second",
                "start": None,
                "end": None,
            },
        )
        self.assertEqual(succeeded[0]["words"][0]["text"], "third")
        self.assertEqual(succeeded[0]["words"][0]["start"], 0.1)

    def test_ground_truth_over_cap_rows_preserve_later_clip_pairing(self) -> None:
        class FakeAligner:
            max_clip_seconds = 0.5

            def align(
                self, samples: np.ndarray, words: tuple[str, ...], cancelled: object
            ):
                return (WordTiming(words[0], 0.1, 0.2),)

        evaluator = Evaluator.__new__(Evaluator)
        evaluator.aligners = {"fake": FakeAligner()}
        with patch(
            "evaluate.load_wav",
            side_effect=[
                (np.array([1], dtype=np.float32), 1.0),
                (np.array([2], dtype=np.float32), 0.25),
            ],
        ):
            over_cap, _ = evaluator.clip(
                Path("ordinal-1.wav"),
                "speech",
                ("first", "second"),
                [{"text": "first"}, {"text": "second"}],
                1,
            )
            following, _ = evaluator.clip(
                Path("ordinal-2.wav"),
                "speech",
                ("third",),
                [{"text": "third"}],
                1,
            )
        self.assertEqual(over_cap[0]["status"], "over_cap")
        self.assertEqual(len(over_cap[0]["words"]), 2)
        self.assertEqual(over_cap[0]["words"][1]["text"], "second")
        self.assertIsNone(over_cap[0]["words"][1]["start"])
        self.assertEqual(following[0]["words"][0]["text"], "third")
        self.assertEqual(following[0]["words"][0]["start"], 0.1)

    def test_parakeet_words_match_after_case_punctuation_normalization(self) -> None:
        self.assertEqual(normalize_word("HELLO, world!"), "helloworld")
        result = ordinal_word_matches(
            [
                {"text": "Hello,", "start": 0.0, "end": 0.2},
                {"text": "brave", "start": 0.2, "end": 0.4},
                {"text": "world!", "start": 0.4, "end": 0.7},
            ],
            ("hello", "world"),
        )
        self.assertEqual(result["matches"], [(0, 0), (2, 1)])
        self.assertEqual(result["deletions"], 1)
        self.assertEqual(result["word_accuracy"], 2 / 3)
        self.assertEqual(result["wer"], 1 / 3)

    def test_parakeet_edit_alignment_counts_substitution_insertion_deletion(
        self,
    ) -> None:
        substitution = ordinal_word_matches(
            [{"text": "one"}, {"text": "two"}], ("one", "too")
        )
        deletion = ordinal_word_matches(
            [{"text": "one"}, {"text": "two"}, {"text": "three"}],
            ("one", "three"),
        )
        insertion = ordinal_word_matches(
            [{"text": "one"}, {"text": "three"}], ("one", "two", "three")
        )
        self.assertEqual(substitution["substitutions"], 1)
        self.assertEqual(deletion["deletions"], 1)
        self.assertEqual(insertion["insertions"], 1)

    def test_memory_report_parser_validates_rss_metrics(self) -> None:
        parsed = parse_memory_report(
            '{"model_load_rss_delta_bytes": 10, '
            '"steady_state_rss_bytes": 20, "peak_rss_bytes": 30}'
        )
        self.assertEqual(parsed["peak_rss_bytes"], 30)
        with self.assertRaises(ValueError):
            parse_memory_report(
                '{"model_load_rss_delta_bytes": -1, '
                '"steady_state_rss_bytes": 20, "peak_rss_bytes": 30}'
            )

    def test_repeat_comparison_checks_word_timing_outputs(self) -> None:
        baseline = [
            {
                "backend": "mfa",
                "clip": "a.wav",
                "mode": "ground_truth",
                "seconds": 1.0,
                "words": [{"text": "one", "start": 0.1, "end": 0.2}],
            }
        ]
        repeated = [
            {
                **baseline[0],
                "seconds": 1.2,
                "words": [{"text": "one", "start": 0.1, "end": 0.2}],
            }
        ]
        result = compare_repeat_rows(baseline, repeated)["backends"][0]
        self.assertTrue(result["timings_identical"])
        self.assertAlmostEqual(result["wall_delta_percent"], 20.0)
        repeated[0]["words"] = [{"text": "one", "start": 0.11, "end": 0.2}]
        self.assertFalse(
            compare_repeat_rows(baseline, repeated)["backends"][0]["timings_identical"]
        )

    def test_hallucination_controls_are_seeded_and_duration_bounded(self) -> None:
        for kind in ("silence", "white_noise", "vocal_effort_noise"):
            first = hallucination_control_audio(kind, 2, 9)
            second = hallucination_control_audio(kind, 2, 9)
            self.assertEqual(first.shape, (32000,))
            np.testing.assert_array_equal(first, second)
            if kind == "silence":
                self.assertEqual(np.count_nonzero(first), 0)
            else:
                self.assertGreater(np.count_nonzero(first), 0)

    def test_timing_difference_summary_reports_ordinals_and_milliseconds(self) -> None:
        baseline = [[{"text": "private", "start": 0.1, "end": 0.4}]]
        candidate = [[{"text": "private", "start": 0.11, "end": 0.42}]]
        result = timing_difference_summary(baseline, candidate)
        self.assertFalse(result["identical"])
        self.assertEqual(result["differing_clip_ordinals"], [1])
        self.assertEqual(result["differing_clip_word_ordinals"], [[1, 1]])
        self.assertAlmostEqual(result["absolute_onset_difference"]["median_ms"], 10.0)
        self.assertAlmostEqual(result["absolute_end_difference"]["median_ms"], 20.0)
        self.assertNotIn("private", json.dumps(result))

    def test_call_order_summary_maps_clip_ordinals_to_call_positions(self) -> None:
        baseline = [
            [{"start": 0.0, "end": 0.2}],
            [{"start": 0.0, "end": 0.2}],
        ]
        candidate = [
            [{"start": 0.01, "end": 0.2}],
            [{"start": 0.0, "end": 0.2}],
        ]
        result = call_order_difference_summary(baseline, candidate, [2, 1])
        self.assertEqual(result["differing_clip_ordinals"], [1])
        self.assertEqual(result["differing_candidate_call_ordinals"], [2])

    def test_shared_comparison_is_not_identical_when_both_calls_raise(self) -> None:
        class FailingAligner:
            def align(
                self, samples: np.ndarray, words: tuple[str, ...], cancelled: object
            ):
                raise RuntimeError("expected fake failure")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "clip.wav").write_bytes(b"")
            (root / "truth.jsonl").write_text(
                json.dumps(
                    {
                        "clip_file": "clip.wav",
                        "words": [{"text": "one"}],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            output = root / "aggregate.json"
            evaluator = SimpleNamespace(aligners={"fake": FailingAligner()})
            with patch(
                "evaluate.load_wav",
                return_value=(np.array([0.0], dtype=np.float32), 1.0),
            ):
                report = run_shared_concurrency(evaluator, root, output, 2)
        self.assertFalse(report["backends"][0]["outputs_identical"])
        self.assertEqual(report["backends"][0]["sequential_error"], "RuntimeError")
        self.assertEqual(report["backends"][0]["concurrent_error"], "RuntimeError")

    def test_empty_real_audio_root_is_rejected_and_publication_marker_is_allowlisted(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "no WAV clips"):
                run_real_audio(
                    SimpleNamespace(),
                    Path(directory),
                    1,
                    1,
                    1,
                    Path(directory) / "raw.jsonl",
                    Path(directory) / "aggregate.json",
                )
        marker = "local-only; do not publish without maintainer approval"
        self.assertEqual(safe_aggregate({"publication": marker})["publication"], marker)

    def test_audio_time_denominators_exclude_failed_rows(self) -> None:
        rows = [
            {"status": "failed", "duration": 100.0, "measured_repeats": 2},
            {"status": "ok", "duration": 3.0, "measured_repeats": 2},
        ]
        self.assertEqual(successful_audio_seconds(rows), 3.0)
        self.assertEqual(
            successful_audio_seconds(rows, repeat_field="measured_repeats"), 6.0
        )

    def test_root_and_synthetic_modes_cannot_be_combined(self) -> None:
        arguments = [
            "evaluate.py",
            "--root",
            "real",
            "--synthetic",
            "synthetic",
            "--models-root",
            "models",
            "--mfa-dir",
            "mfa",
            "--nemo-dir",
            "nemo",
            "--raw",
            "raw.jsonl",
            "--aggregate-out",
            "aggregate.json",
        ]
        with patch("sys.argv", arguments):
            with self.assertRaises(SystemExit) as raised:
                main()
        self.assertEqual(raised.exception.code, 2)

    def test_sample_must_be_positive(self) -> None:
        arguments = [
            "evaluate.py",
            "--root",
            "real",
            "--models-root",
            "models",
            "--mfa-dir",
            "mfa",
            "--nemo-dir",
            "nemo",
            "--raw",
            "raw.jsonl",
            "--aggregate-out",
            "aggregate.json",
            "--sample",
            "0",
        ]
        with patch("sys.argv", arguments):
            with self.assertRaises(SystemExit) as raised:
                main()
        self.assertEqual(raised.exception.code, 2)

    def test_percentile_onset_error_and_iou(self) -> None:
        self.assertEqual(percentile([4, 1, 3, 2], 0.5), 2)
        result = metrics(
            [{"text": "one", "start": 1.0, "end": 2.0, "is_invented": False}],
            [{"text": "one", "start": 1.1, "end": 1.9}],
        )
        self.assertAlmostEqual(result["onset_error_seconds"]["median"], 0.1)
        self.assertAlmostEqual(result["signed_onset_bias_seconds"], 0.1)
        self.assertAlmostEqual(iou((1, 2), (1.1, 1.9)), 0.8)

    def test_empty_metric_inputs_and_no_timing(self) -> None:
        result = metrics([{"start": 0, "end": 1}], [{"start": None, "end": None}])
        self.assertEqual(result["coverage"], 0)
        self.assertIsNone(result["onset_error_seconds"]["median"])


class SyntheticTruthTests(unittest.TestCase):
    def test_word_boundaries_follow_concatenation(self) -> None:
        audio, words = concatenate_truth(
            [
                ("A", np.ones(10, dtype=np.float32), False),
                ("B", np.ones(20, dtype=np.float32), True),
            ],
            [5],
            3,
            7,
        )
        self.assertEqual(len(audio), 45)
        self.assertEqual(words[0]["start"], 3 / 16000)
        self.assertEqual(words[0]["end"], 13 / 16000)
        self.assertEqual(words[1]["start"], 18 / 16000)
        self.assertEqual(words[1]["end"], 38 / 16000)
        self.assertTrue(words[1]["is_invented"])


class PrivacyAndViewsTests(unittest.TestCase):
    def test_mfa_lexicon_classification_is_word_level(self) -> None:
        self.assertEqual(
            _recognized_words_in_lexicon(("Known,", "unknown"), {"known"}),
            [True, False],
        )

    def test_aggregate_is_allowlisted_and_paths_rejected(self) -> None:
        public = safe_aggregate(
            {
                "providers": ["CPUExecutionProvider"],
                "datasets": {"synthetic": {"clips": 2}},
                "raw_path": "private.wav",
            }
        )
        encoded = json.dumps(public)
        self.assertNotIn("private", encoded)
        self.assertTrue(privacy_check(encoded))
        self.assertFalse(privacy_check('{"path":"C:\\\\private\\\\clip.wav"}'))
        self.assertFalse(privacy_check('{"path":"/home/user/audio.wav"}'))

    def test_nemo_views_select_exactly_one_onnx(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            nemo, mfa = root / "nemo", root / "mfa"
            nemo.mkdir()
            mfa.mkdir()
            for name in ("model.onnx", "model.int8.onnx", "tokens.txt", "bpe.vocab"):
                (nemo / name).write_bytes(b"x")
            (mfa / "meta.json").write_text("{}", encoding="utf-8")
            views = backend_views(nemo, mfa)
            self.assertEqual(
                {p.name for p in views["nemo-fp32"].files},
                {"model.onnx", "tokens.txt", "bpe.vocab"},
            )
            self.assertEqual(
                {p.name for p in views["nemo-int8"].files},
                {"model.int8.onnx", "tokens.txt", "bpe.vocab"},
            )


if __name__ == "__main__":
    unittest.main()
