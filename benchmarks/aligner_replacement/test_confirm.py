"""Tests for the confirmation listening contract."""

from __future__ import annotations

import hashlib
import json
import random
import tempfile
import unittest
from pathlib import Path

import confirm
import listen
import numpy as np

from muteinous.core.audio.pcm import PCMFormat


class ConfirmationTests(unittest.TestCase):
    def test_cut_span_uses_margin_next_word_and_target_end(self) -> None:
        rows = [
            {"start": 0.2, "end": 0.6},
            {"start": 0.8, "end": 1.1},
            {"start": None, "end": None},
            {"start": 1.4, "end": 1.7},
        ]
        first = confirm.cut_span(rows, 0, 2.0)
        self.assertAlmostEqual(first[0], 0.05)
        self.assertEqual(first[1], 0.8)
        self.assertEqual(confirm.cut_span(rows, 1, 2.0), (0.65, 1.4))
        self.assertEqual(
            confirm.cut_span([{"start": 0.1, "end": 0.5}], 0, 0.6),
            (0.0, 0.6),
        )

    def test_midline_eligibility_requires_both_backend_times(self) -> None:
        words = ["first", "target", "last"]
        timings = [
            {"start": 0.1, "end": 0.2},
            {"start": 0.3, "end": 0.6},
            {"start": 0.6, "end": 0.8},
        ]
        outputs = {"wav2vec2": timings, "nemo_int8": timings}
        self.assertEqual(confirm.eligible_midline(words, outputs, 1.0), [1])
        outputs["nemo_int8"] = timings[:1]
        self.assertEqual(confirm.eligible_midline(words, outputs, 1.0), [])

    def test_eligibility_rejects_stopwords_short_words_short_spans_and_edges(
        self,
    ) -> None:
        words = ["excellent", "the", "cat", "longword", "validword", "damn", "final"]
        timings = [
            {"start": index * 0.5, "end": index * 0.5 + length}
            for index, length in enumerate([0.4, 0.4, 0.4, 0.2, 0.3, 0.14, 0.4])
        ]
        outputs = {"wav2vec2": timings, "nemo_int8": timings}
        self.assertEqual(
            confirm.eligible_midline(words, outputs, 10.0),
            [4],
        )

    def test_target_choice_is_seeded_and_not_always_first_eligible(self) -> None:
        words = ["first", "targetword", "secondword", "thirdword", "last"]
        eligible = [1, 2, 3]
        targets = {
            confirm.choose_eligible_target(words, eligible, random.Random(seed))
            for seed in range(20)
        }
        self.assertGreater(len(targets), 1)
        words[2] = "damn"
        self.assertEqual(
            confirm.choose_eligible_target(words, eligible, random.Random(11)),
            2,
        )

    def test_contractions_are_stopword_excluded(self) -> None:
        words = ["before", "doesn't", "after"]
        timings = [{"start": 0.1, "end": 0.5}] * 3
        self.assertEqual(
            confirm.eligible_midline(
                words, {"wav2vec2": timings, "nemo_int8": timings}, 1.0
            ),
            [],
        )

    def test_prior_original_hashes_are_used_for_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "items" / "item-0001" / "original.wav"
            original.parent.mkdir(parents=True)
            original.write_bytes(b"prior-original-content")
            hashes = confirm.excluded_hashes([root])
            self.assertIn(
                hashlib.sha256(b"prior-original-content").digest(),
                hashes,
            )

    def test_dataset_verifier_checks_span_and_preserved_pcm(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            item_dir = root / "items" / "item-0004"
            item_dir.mkdir(parents=True)
            info = PCMFormat(rate=1000, channels=1, representation="s16", frames=500)
            pcm = (np.arange(500, dtype="<i2") + 100).tobytes()
            listen._write_pcm(item_dir / "original.wav", pcm, info)
            span = (0.05, 0.5)
            listen._write_pcm(
                item_dir / "A.wav", listen.beep_pcm(info, pcm, span), info
            )
            listen._write_pcm(
                item_dir / "A-silent.wav", listen.mute_pcm(info, pcm, [span]), info
            )
            (root / "key.json").write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "item": "item-0004",
                                "spans": {
                                    "wav2vec2": list(span),
                                    "nemo_int8": list(span),
                                },
                                "raw_spans": {
                                    "wav2vec2": [0.2, 0.5],
                                    "nemo_int8": [0.2, 0.5],
                                },
                                "raw_timings": {
                                    "wav2vec2": [
                                        {"start": 0.0, "end": 0.1},
                                        {"start": 0.2, "end": 0.5},
                                        {"start": 0.6, "end": 0.7},
                                    ],
                                    "nemo_int8": [
                                        {"start": 0.0, "end": 0.1},
                                        {"start": 0.2, "end": 0.5},
                                        {"start": 0.6, "end": 0.7},
                                    ],
                                },
                                "target_index": 1,
                                "target_word": "target",
                                "word_count": 3,
                                "labels": {"A": ["wav2vec2", "nemo_int8"]},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            confirm.verify_dataset(root, require_complete=False)

    def test_dataset_verifier_does_not_recheck_retained_selection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            item_dir = root / "items" / "item-0001"
            item_dir.mkdir(parents=True)
            info = PCMFormat(rate=1000, channels=1, representation="s16", frames=500)
            pcm = (np.arange(500, dtype="<i2") + 100).tobytes()
            listen._write_pcm(item_dir / "original.wav", pcm, info)
            span = (0.05, 0.5)
            listen._write_pcm(
                item_dir / "A.wav", listen.beep_pcm(info, pcm, span), info
            )
            listen._write_pcm(
                item_dir / "A-silent.wav", listen.mute_pcm(info, pcm, [span]), info
            )
            (root / "key.json").write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "item": "item-0001",
                                "target_index": 6,
                                "spans": {
                                    "wav2vec2": list(span),
                                    "nemo_int8": list(span),
                                },
                                "labels": {"A": ["wav2vec2", "nemo_int8"]},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            timings = [
                {"start": 0.0, "end": 0.01},
                {"start": 0.02, "end": 0.03},
                {"start": 0.04, "end": 0.05},
                {"start": 0.06, "end": 0.07},
                {"start": 0.08, "end": 0.09},
                {"start": 0.1, "end": 0.11},
                {"start": 0.2, "end": 0.3},
            ]
            (root / "retained-raw-timings.json").write_text(
                json.dumps(
                    {
                        "item-0001": {
                            "wav2vec2": timings,
                            "nemo_int8": timings,
                        }
                    }
                ),
                encoding="utf-8",
            )
            confirm.verify_dataset(root, require_complete=False)

    def test_sheet_reader_handles_bom_semicolon_case_and_partial_data(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sheet = root / "partial.csv"
            sheet.write_text(
                "\ufeffitem;target_word;context_words;version label;leftover;damage\n"
                "item-0001;hidden;[TARGET];A; YES ;No\n"
                "item-0001;hidden;[TARGET];B;;\n",
                encoding="utf-8",
            )
            rows = confirm.read_confirm_sheet(sheet)
            self.assertEqual(rows[0]["leftover"], "yes")
            key = {
                "items": [
                    {
                        "item": "item-0001",
                        "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
                        "groups": ["all", "midline", "ordinary"],
                    }
                ]
            }
            summary = confirm.summarize_confirmation(rows, key)
            self.assertTrue(summary["partial"])
            self.assertEqual(summary["backends"]["wav2vec2"]["rated"], 1)
            self.assertEqual(summary["subgroups"]["midline"]["wav2vec2"]["clean"], 0)
            self.assertEqual(
                summary["subgroups"]["midline"]["wav2vec2"]["any_leftover"], 1
            )
            self.assertEqual(
                summary["paired_comparisons"]["wav2vec2_vs_nemo_int8"][
                    "items_compared"
                ],
                0,
            )
            self.assertTrue(confirm.privacy_check(json.dumps(summary)))

    def test_paired_ratings_and_all_version_skip(self) -> None:
        key = {
            "items": [
                {
                    "item": "item-0001",
                    "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
                    "groups": ["all", "midline", "profanity"],
                },
                {
                    "item": "item-0002",
                    "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
                    "groups": ["all", "midline", "ordinary"],
                },
            ]
        }
        ratings = [
            {
                "item": "item-0001",
                "version label": "A",
                "leftover": "no",
                "damage": "no",
            },
            {
                "item": "item-0001",
                "version label": "B",
                "leftover": "yes",
                "damage": "yes",
            },
            {
                "item": "item-0002",
                "version label": "A",
                "leftover": "skip",
                "damage": "",
            },
            {
                "item": "item-0002",
                "version label": "B",
                "leftover": "skip",
                "damage": "",
            },
        ]
        summary = confirm.summarize_confirmation(ratings, key)
        self.assertEqual(summary["skipped_items"], 1)
        self.assertEqual(summary["backends"]["nemo_int8"]["any_leftover"], 1)
        self.assertEqual(summary["backends"]["nemo_int8"]["any_damage"], 1)
        self.assertEqual(
            summary["backends"]["nemo_int8"]["damage_counts"]["unspecified"], 1
        )
        self.assertEqual(
            summary["paired_comparisons"]["wav2vec2_vs_nemo_int8"][
                "only_wav2vec2_clean"
            ],
            1,
        )
        ratings.pop()
        with self.assertRaisesRegex(ValueError, "every version"):
            confirm.summarize_confirmation(ratings, key)

    def test_side_damage_aggregation_timing_and_confidence(self) -> None:
        key = {
            "items": [
                {
                    "item": "item-0001",
                    "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
                    "spans": {
                        "wav2vec2": [0.0, 0.4],
                        "nemo_int8": [0.0, 0.5],
                    },
                    "raw_spans": {
                        "wav2vec2": [0.1, 0.3],
                        "nemo_int8": [0.1, 0.35],
                    },
                    "groups": ["all"],
                },
                {
                    "item": "item-0002",
                    "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
                    "spans": {
                        "wav2vec2": [0.0, 0.4],
                        "nemo_int8": [0.0, 0.5],
                    },
                    "groups": ["all"],
                },
            ]
        }
        ratings = [
            {
                "item": "item-0001",
                "version label": "A",
                "leftover": "no",
                "damage": "before",
            },
            {
                "item": "item-0001",
                "version label": "B",
                "leftover": "no",
                "damage": "after",
            },
            {
                "item": "item-0002",
                "version label": "A",
                "leftover": "no",
                "damage": "both",
            },
            {
                "item": "item-0002",
                "version label": "B",
                "leftover": "no",
                "damage": "yes",
            },
        ]
        summary = confirm.summarize_confirmation(ratings, key)
        wave = summary["backends"]["wav2vec2"]
        nemo = summary["backends"]["nemo_int8"]
        self.assertEqual(wave["damage_counts"]["before"], 1)
        self.assertEqual(wave["damage_counts"]["both"], 1)
        self.assertEqual(nemo["damage_counts"]["after"], 1)
        self.assertEqual(nemo["damage_counts"]["unspecified"], 1)
        self.assertEqual(wave["clean_wilson_95"], confirm.wilson_interval(0, 2))
        self.assertEqual(wave["median_muted_ms"], 400)
        self.assertAlmostEqual(wave["median_muted_beyond_word_ms"], 200)
        self.assertEqual(
            summary["paired_comparisons"]["wav2vec2_vs_nemo_int8"]["neither"], 2
        )

    def test_summary_uses_retained_alignment_metrics_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key = {
                "items": [
                    {
                        "item": "item-0001",
                        "labels": {"A": ["wav2vec2"], "B": ["nemo_int8"]},
                        "label_names": ["A", "B"],
                        "spans": {
                            "wav2vec2": [0.0, 0.4],
                            "nemo_int8": [0.0, 0.5],
                        },
                        "groups": ["all"],
                    }
                ]
            }
            (root / "key.json").write_text(json.dumps(key), encoding="utf-8")
            (root / "retained-raw-spans.json").write_text(
                json.dumps(
                    {
                        "item-0001": {
                            "wav2vec2": [0.1, 0.3],
                            "nemo_int8": [0.1, 0.35],
                        }
                    }
                ),
                encoding="utf-8",
            )
            (root / "sheet.csv").write_text(
                "item,target_word,context_words,version label,leftover,damage\n"
                "item-0001,hidden,[TARGET],A,no,no\n"
                "item-0001,hidden,[TARGET],B,no,no\n",
                encoding="utf-8",
            )
            summary = confirm.summarize_confirm(root)
            self.assertEqual(summary["backends"]["wav2vec2"]["median_muted_ms"], 400)
            self.assertEqual(
                json.loads((root / "key.json").read_text(encoding="utf-8"))["items"][
                    0
                ].keys(),
                {
                    "item",
                    "labels",
                    "label_names",
                    "spans",
                    "groups",
                },
            )

    def test_page_template_has_requested_questions_help_and_controls(self) -> None:
        page = confirm._page()
        self.assertIn(
            "The beep may run on until the next word starts - that is expected. "
            "Judge only: is any of the word left, and is another word damaged?",
            page,
        )
        self.assertIn("Can you still hear any of the word?", page)
        self.assertIn("Is another word damaged or missing?", page)
        self.assertIn("['no','No'],['yes','Yes']", page)
        self.assertIn("['before','The word before']", page)
        self.assertIn("side not recorded - click to add", page)
        self.assertIn("['original','A','B']", page)
        self.assertIn("event.key===' '", page)
        self.assertIn("preservesPitch=true", page)
        self.assertNotIn("its start", page)


if __name__ == "__main__":
    unittest.main()
