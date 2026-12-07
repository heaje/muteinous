"""Pure-function tests for the local blind-listening tool."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import listen
import numpy as np

from muteinous.core.audio.pcm import PCMFormat


class ListeningFunctionsTests(unittest.TestCase):
    def test_sheet_reader_accepts_bom_semicolons_and_casefolds(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bom_sheet = root / "bom.csv"
            bom_sheet.write_text(
                "\ufeffitem;target_word;context_words;version label;leftover;damage;note\n"
                "item-1;damn;[TARGET] now;A; NONE ;Before;note\n",
                encoding="utf-8",
            )
            row = listen.read_sheet(bom_sheet)[0]
            self.assertEqual(row["item"], "item-1")
            self.assertEqual(row["leftover"], "none")
            self.assertEqual(row["damage"], "before")

    def test_sheet_reader_names_missing_required_column(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.csv"
            path.write_text(
                "item,target_word,context_words,version label,leftover,note\n"
                "item-1,word,[TARGET],A,none,\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "damage"):
                listen.read_sheet(path)

    def test_target_eligibility_stopwords_length_and_profane_preference(self) -> None:
        words = ["the", "I", "over", "damn", "ass", "cat", "wonderful"]
        timed = [{"start": 0.1, "end": 0.4} for _ in words]
        timed[4] = {"start": 0.1, "end": 0.24}
        timed[6] = {"start": 0.1, "end": 0.3}
        outputs = {"wav2vec2": timed, "nemo_int8": timed}
        ordinary, profanity = listen.eligible_targets(words, outputs)
        self.assertEqual(ordinary, [2])
        self.assertEqual(profanity, [3])
        self.assertEqual(listen.choose_target(words, outputs, 3), 3)

    def test_target_requires_timing_and_backend_specific_minimum_duration(self) -> None:
        words = ["beautiful", "shit", "damned"]
        outputs = {
            "wav2vec2": [
                {"start": 0.0, "end": 0.249},
                {"start": 0.0, "end": 0.149},
                {"start": 0.0, "end": 0.15},
            ],
            "nemo_int8": [
                {"start": 0.0, "end": 0.4},
                {"start": 0.0, "end": 0.4},
                {"start": 0.0, "end": 0.4},
            ],
        }
        ordinary, profanity = listen.eligible_targets(words, outputs)
        self.assertEqual(ordinary, [])
        self.assertEqual(profanity, [2])
        outputs["nemo_int8"][2] = {"start": None, "end": None}
        self.assertEqual(listen.eligible_targets(words, outputs), ([], []))

    def test_muting_fades_keep_length_and_outside_is_bit_identical(self) -> None:
        info = PCMFormat(rate=1000, channels=1, representation="s16", frames=100)
        samples = np.arange(100, dtype="<i2") + 100
        pcm = samples.tobytes()
        muted = listen.mute_pcm(info, pcm, [(0.02, 0.08)], fade_seconds=0.005)
        result = np.frombuffer(muted, dtype="<i2")
        self.assertEqual(result.size, samples.size)
        np.testing.assert_array_equal(result[:20], samples[:20])
        np.testing.assert_array_equal(result[80:], samples[80:])
        self.assertEqual(result[25:75].tolist(), [0] * 50)
        self.assertGreater(result[24], 0)
        self.assertGreater(result[79], 0)

    def test_beep_preserves_outside_audio_and_has_tone_with_fades(self) -> None:
        info = PCMFormat(rate=16000, channels=1, representation="s16", frames=16000)
        samples = np.sin(2 * np.pi * 220 * np.arange(16000) / 16000) * 5000
        pcm = samples.astype("<i2").tobytes()
        span = (0.5, 0.8)
        beep = listen.beep_pcm(info, pcm, span)
        self.assertEqual(len(beep), len(pcm))
        first, last = 8000, 12800
        self.assertEqual(beep[: first * 2], pcm[: first * 2])
        self.assertEqual(beep[last * 2 :], pcm[last * 2 :])
        tone = np.frombuffer(beep[first * 2 : last * 2], dtype="<i2")
        self.assertGreater(np.sqrt(np.mean(tone[1000:-1000].astype(float) ** 2)), 1000)
        self.assertLess(abs(int(tone[0])), abs(int(tone[4])))

    def test_24_bit_mute_and_beep_preserve_samples_outside_span(self) -> None:
        info = PCMFormat(rate=8000, channels=1, representation="s24", frames=800)
        samples = (np.arange(800, dtype=np.int32) * 1000 - 400_000).astype(np.int32)
        encoded = samples & 0xFFFFFF
        pcm = (
            np.column_stack(
                (
                    encoded & 0xFF,
                    (encoded >> 8) & 0xFF,
                    (encoded >> 16) & 0xFF,
                )
            )
            .astype(np.uint8)
            .tobytes()
        )
        span = (0.02, 0.07)
        first, last = 160, 560

        for edited in (
            listen.mute_pcm(info, pcm, [span]),
            listen.beep_pcm(info, pcm, span),
        ):
            self.assertEqual(edited[: first * 3], pcm[: first * 3])
            self.assertEqual(edited[last * 3 :], pcm[last * 3 :])

    def test_endfix_caps_at_next_timed_word_and_never_shortens_raw_end(self) -> None:
        rows = [
            {"start": 0.1, "end": 0.5},
            {"start": 0.45, "end": 0.6},
            {"start": None, "end": None},
            {"start": 0.7, "end": 0.75},
        ]
        fixed = listen.corrected_nemo_rows(rows, 0.8)
        self.assertEqual(fixed[0]["end"], 0.5)
        self.assertGreaterEqual(fixed[1]["end"], rows[1]["end"])
        self.assertLessEqual(fixed[1]["end"], rows[3]["start"])
        self.assertEqual(fixed[3]["end"], 0.8)
        extended = listen.corrected_nemo_rows(
            [{"start": 0.1, "end": 0.2}, {"start": None, "end": None}], 1.0
        )
        self.assertAlmostEqual(extended[0]["end"], 0.304)

    def test_blind_labels_merge_identical_spans(self) -> None:
        spans = {
            "wav2vec2": (0.1, 0.3),
            "nemo_int8": (0.1005, 0.3005),
            "nemo_int8_endfix": (0.1, 0.5),
        }
        versions, key = listen.blind_versions(spans, 5)
        self.assertEqual(set(versions), set("AB"))
        self.assertEqual(
            {backend for group in key.values() for backend in group}, set(spans)
        )
        merged = next(group for group in key.values() if len(group) == 2)
        self.assertEqual(set(merged), {"wav2vec2", "nemo_int8"})

    def test_new_summary_counts_clean_removal_and_comparison_order(self) -> None:
        key = {
            "A": ["wav2vec2"],
            "B": ["nemo_int8"],
            "C": ["nemo_int8_endfix"],
            "_items": [
                {"item": "item-1", "labels": ["A", "B", "C"]},
                {"item": "item-2", "labels": ["A", "B"]},
            ],
        }
        sheet = [
            {
                "item": "item-1",
                "version label": "A",
                "leftover": "none",
                "damage": "before",
            },
            {
                "item": "item-1",
                "version label": "B",
                "leftover": "start",
                "damage": "none",
            },
            {
                "item": "item-1",
                "version label": "C",
                "leftover": "none",
                "damage": "both",
            },
            {
                "item": "item-2",
                "version label": "A",
                "leftover": "none",
                "damage": "none",
            },
            {
                "item": "item-2",
                "version label": "B",
                "leftover": "none",
                "damage": "none",
            },
        ]
        result = listen.summarize_rows(sheet, key)
        base = result["backends"]["wav2vec2"]
        self.assertEqual(base["rows_rated"], 2)
        self.assertEqual(base["clean_count"], 1)
        self.assertEqual(base["clean_rate"], 0.5)
        self.assertEqual(base["word_fully_removed_rate"], 1.0)
        self.assertEqual(base["clean_rate_wilson_95"], listen.wilson(1, 2))
        paired = result["paired_comparisons"]["wav2vec2_vs_nemo_int8"]
        self.assertEqual(paired["items_compared"], 2)
        self.assertEqual(paired["wav2vec2_better"], 1)
        self.assertEqual(paired["ties"], 1)
        self.assertEqual(result["rows_rated"], 5)
        self.assertFalse(result["partial"])
        self.assertTrue(listen.privacy_check(json.dumps(result)))

    def test_summary_resolves_permuted_labels_per_item(self) -> None:
        key = {
            "_items": [
                {
                    "item": "item-1",
                    "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
                },
                {
                    "item": "item-2",
                    "labels": {"A": ["nemo_int8"], "B": ["wav2vec2"]},
                },
            ]
        }
        sheet = [
            {
                "item": item,
                "version label": label,
                "leftover": leftover,
                "damage": "none",
            }
            for item, label, leftover in (
                ("item-1", "A", "none"),
                ("item-1", "B", "start"),
                ("item-2", "A", "none"),
                ("item-2", "B", "start"),
            )
        ]

        summary = listen.summarize_rows(sheet, key)

        for backend in ("wav2vec2", "nemo_int8"):
            self.assertEqual(summary["backends"][backend]["rows_rated"], 2)
            self.assertEqual(summary["backends"][backend]["leftover_counts"]["none"], 1)
            self.assertEqual(
                summary["backends"][backend]["leftover_counts"]["start"], 1
            )
        pair = summary["paired_comparisons"]["wav2vec2_vs_nemo_int8"]
        self.assertEqual(pair["items_compared"], 2)
        self.assertEqual(pair["wav2vec2_better"], 1)
        self.assertEqual(pair["nemo_int8_better"], 1)
        self.assertEqual(pair["ties"], 0)

    def test_both_leftover_counts_and_comparison_severity(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key = {
                "schema": 2,
                "items": [
                    {
                        "item": "item-1",
                        "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
                        "label_names": ["A", "B"],
                    },
                    {
                        "item": "item-2",
                        "labels": {"A": ["nemo_int8"], "B": ["wav2vec2"]},
                        "label_names": ["A", "B"],
                    },
                ],
            }
            (root / "key.json").write_text(json.dumps(key), encoding="utf-8")
            with (root / "sheet.csv").open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(
                    stream,
                    fieldnames=(
                        "item",
                        "target_word",
                        "context_words",
                        "version label",
                        "leftover",
                        "damage",
                        "note",
                    ),
                )
                writer.writeheader()
                writer.writerows(
                    [
                        {
                            "item": "item-1",
                            "target_word": "target",
                            "context_words": "[TARGET]",
                            "version label": "A",
                            "leftover": "start",
                            "damage": "none",
                            "note": "",
                        },
                        {
                            "item": "item-1",
                            "target_word": "target",
                            "context_words": "[TARGET]",
                            "version label": "B",
                            "leftover": "end",
                            "damage": "none",
                            "note": "",
                        },
                        {
                            "item": "item-2",
                            "target_word": "target",
                            "context_words": "[TARGET]",
                            "version label": "A",
                            "leftover": "both",
                            "damage": "none",
                            "note": "",
                        },
                        {
                            "item": "item-2",
                            "target_word": "target",
                            "context_words": "[TARGET]",
                            "version label": "B",
                            "leftover": "most",
                            "damage": "none",
                            "note": "",
                        },
                    ]
                )
            with contextlib.redirect_stdout(io.StringIO()):
                listen.summarize(root)
            summary = json.loads((root / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(
                summary["backends"]["wav2vec2"]["leftover_counts"]["both"], 0
            )
            self.assertEqual(
                summary["backends"]["nemo_int8"]["leftover_counts"]["both"], 1
            )
            self.assertEqual(summary["backends"]["wav2vec2"]["rows_rated"], 2)
            self.assertEqual(summary["backends"]["nemo_int8"]["rows_rated"], 2)
            paired = summary["paired_comparisons"]["wav2vec2_vs_nemo_int8"]
            self.assertEqual(paired["ties"], 1)
            self.assertEqual(paired["wav2vec2_better"], 0)
            self.assertEqual(paired["nemo_int8_better"], 1)
            markdown = (root / "summary.md").read_text(encoding="utf-8")
            self.assertIn("Leftover none/start/end/both/most", markdown)
            self.assertIn("| 0/1/0/0/1 |", markdown)

    def test_human_mark_summary_metrics_grid_and_clip_bounds(self) -> None:
        key = {
            "items": [
                {
                    "item": "item-1",
                    "spans": {
                        "wav2vec2": [0.15, 0.25],
                        "nemo_int8": [0.05, 0.35],
                        "nemo_int8_endfix": [0.12, 0.29],
                    },
                },
                {
                    "item": "item-2",
                    "spans": {
                        "wav2vec2": [0.0, 0.15],
                        "nemo_int8": [0.0, 0.2],
                        "nemo_int8_endfix": [0.0, 0.15],
                    },
                },
                {
                    "item": "item-3",
                    "spans": {
                        "wav2vec2": [0.0, 0.1],
                        "nemo_int8": [0.0, 0.1],
                        "nemo_int8_endfix": [0.0, 0.1],
                    },
                },
            ]
        }
        marks = {
            "item-1": {"start": 0.1, "end": 0.3},
            "item-2": {"start": 0.0, "end": 0.2},
            "item-3": {"skip": True},
        }
        result = listen.summarize_mark_data(
            key,
            marks,
            {"item-1": 0.4, "item-2": 0.2, "item-3": 0.3},
        )
        self.assertEqual(result["marked_lines"], 2)
        self.assertEqual(result["skipped_lines"], 1)
        self.assertFalse(result["partial"])
        wav = result["backends"]["wav2vec2"]
        self.assertEqual(
            wav["needed_before_ms"], {"median": 25.0, "p90": 50.0, "max": 50.0}
        )
        self.assertEqual(
            wav["needed_after_ms"], {"median": 50.0, "p90": 50.0, "max": 50.0}
        )
        self.assertEqual(wav["signed_start_difference_ms_median"], 25.0)
        self.assertEqual(wav["signed_end_difference_ms_median"], -50.0)
        pair = next(
            point
            for point in wav["coverage_grid"]
            if point["before_ms"] == 50 and point["after_ms"] == 50
        )
        self.assertEqual(pair["fully_covered_count"], 2)
        self.assertEqual(pair["share"], 1.0)
        recommended = wav["minimum_margin_pairs"]["90_percent"]
        self.assertEqual((recommended["before_ms"], recommended["after_ms"]), (50, 50))
        self.assertEqual(
            recommended["median_extra_audio_removed_outside_human_span_ms"], 0
        )

    def test_human_mark_summary_zero_and_no_sufficient_grid_pair(self) -> None:
        key = {
            "items": [
                {
                    "item": "far",
                    "spans": {backend: [0.5, 0.6] for backend in listen.BACKENDS},
                }
            ]
        }
        empty = listen.summarize_mark_data(key, {}, {"far": 1.0})
        self.assertEqual(empty["marked_lines"], 0)
        self.assertIsNone(empty["backends"]["wav2vec2"]["needed_before_ms"]["median"])
        marked = listen.summarize_mark_data(
            key, {"far": {"start": 0.0, "end": 0.1}}, {"far": 1.0}
        )
        self.assertEqual(
            marked["backends"]["wav2vec2"]["minimum_margin_pairs"]["90_percent"],
            "none in grid",
        )

    def test_human_mark_summary_rejects_invalid_and_unknown_marks(self) -> None:
        key = {"items": [{"item": "item-1", "spans": {}}]}
        with self.assertRaisesRegex(ValueError, "unknown item"):
            listen.summarize_mark_data(key, {"other": {"skip": True}}, {"item-1": 1.0})
        with self.assertRaisesRegex(ValueError, "clip bounds"):
            listen.summarize_mark_data(
                key, {"item-1": {"start": 0.2, "end": 1.1}}, {"item-1": 1.0}
            )

    def test_half_rated_rows_are_unrated_and_missing_rows_are_allowed(self) -> None:
        key = {
            "A": ["wav2vec2"],
            "B": ["nemo_int8"],
            "_items": [{"item": "item-1", "labels": ["A", "B"]}],
        }
        result = listen.summarize_rows(
            [
                {
                    "item": "item-1",
                    "version label": "A",
                    "leftover": "none",
                    "damage": "",
                },
            ],
            key,
        )
        self.assertEqual(result["rows_rated"], 0)
        self.assertEqual(result["half_rated_rows"], 1)
        self.assertTrue(result["partial"])

    def test_skip_requires_all_item_versions_and_is_counted(self) -> None:
        key = {
            "A": ["wav2vec2"],
            "B": ["nemo_int8"],
            "_items": [{"item": "item-1", "labels": ["A", "B"]}],
        }
        rows = [
            {"item": "item-1", "version label": label, "leftover": "skip", "damage": ""}
            for label in ("A", "B")
        ]
        result = listen.summarize_rows(rows, key)
        self.assertEqual(result["skipped_items"], 1)
        self.assertEqual(result["rows_rated"], 0)
        with self.assertRaisesRegex(ValueError, "every version"):
            listen.summarize_rows(rows[:1], key)

    def test_summary_rejects_unknown_values_and_duplicate_rows(self) -> None:
        key = {"A": ["wav2vec2"], "_items": [{"item": "item-1", "labels": ["A"]}]}
        with self.assertRaisesRegex(ValueError, "Unknown leftover"):
            listen.summarize_rows(
                [
                    {
                        "item": "item-1",
                        "version label": "A",
                        "leftover": "maybe",
                        "damage": "none",
                    }
                ],
                key,
            )
        good = {
            "item": "item-1",
            "version label": "A",
            "leftover": "none",
            "damage": "none",
        }
        with self.assertRaisesRegex(ValueError, "Duplicate sheet row"):
            listen.summarize_rows([good, good], key)
        with self.assertRaisesRegex(ValueError, "Unknown sheet row"):
            listen.summarize_rows(
                [
                    {
                        "item": "other",
                        "version label": "A",
                        "leftover": "none",
                        "damage": "none",
                    }
                ],
                key,
            )

    def test_prepare_refuses_output_inside_repository(self) -> None:
        args = SimpleNamespace(
            root=Path(tempfile.gettempdir()),
            out=Path(listen.__file__).resolve().parents[1],
        )
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            listen.prepare(args)


if __name__ == "__main__":
    unittest.main()
