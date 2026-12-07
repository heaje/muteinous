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
                        "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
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
                summary["backends"]["wav2vec2"]["leftover_counts"]["both"], 1
            )
            self.assertEqual(
                summary["backends"]["nemo_int8"]["leftover_counts"]["both"], 0
            )
            paired = summary["paired_comparisons"]["wav2vec2_vs_nemo_int8"]
            self.assertEqual(paired["ties"], 1)
            self.assertEqual(paired["wav2vec2_better"], 1)
            markdown = (root / "summary.md").read_text(encoding="utf-8")
            self.assertIn("Leftover none/start/end/both/most", markdown)
            self.assertIn("| 0/1/0/1/0 |", markdown)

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
