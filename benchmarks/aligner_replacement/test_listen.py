"""Pure-function tests for the local blind-listening tool."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import listen
import numpy as np

from muteinous.core.audio.pcm import PCMFormat


class ListeningFunctionsTests(unittest.TestCase):
    def test_sheet_reader_accepts_utf8_bom_and_semicolon_delimiters(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bom_sheet = root / "bom.csv"
            bom_sheet.write_text(
                "\ufeffitem,version label,rating\nitem-1,A,good\n",
                encoding="utf-8",
            )
            semicolon_sheet = root / "semicolon.csv"
            semicolon_sheet.write_text(
                "item;version label;rating\nitem-1;A;late\n",
                encoding="utf-8",
            )
            self.assertEqual(listen.read_sheet(bom_sheet)[0]["item"], "item-1")
            self.assertEqual(
                listen.read_sheet(semicolon_sheet)[0]["version label"], "A"
            )

    def test_sheet_reader_normalizes_rating_case_and_whitespace(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ratings.csv"
            path.write_text(
                "item,version label,rating\nitem-1,A,  GOOD  \n",
                encoding="utf-8",
            )
            self.assertEqual(listen.read_sheet(path)[0]["rating"], "good")

    def test_sheet_reader_names_missing_required_column(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.csv"
            path.write_text("item,rating\nitem-1,good\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "version label"):
                listen.read_sheet(path)

    def test_clip_selection_is_seeded_and_obeys_contract(self) -> None:
        rows = [
            {"id": index, "words": ("one", "two", "three"), "duration": 10.0}
            for index in range(12)
        ]
        rows.extend(
            (
                {"id": 12, "words": ("one",), "duration": 1.0},
                {"id": 13, "words": ("one", "two", "three"), "duration": 26.0},
            )
        )
        first = listen.select_clips(rows, 5, 17)
        second = listen.select_clips(rows, 5, 17)
        self.assertEqual([row["id"] for row in first], [row["id"] for row in second])
        self.assertEqual(len(first), 5)
        self.assertTrue(all(row["id"] < 12 for row in first))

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
        self.assertEqual(result[20], samples[20])
        self.assertGreater(result[24], 0)
        self.assertGreater(result[79], 0)

    def test_blind_labels_are_seeded_permutations_and_merge_equal_spans(self) -> None:
        spans = {
            "wav2vec2": (0.1, 0.3),
            "nemo_int8": (0.1005, 0.3005),
            "mfa": (0.2, 0.4),
        }
        versions, key = listen.blind_versions(spans, 5)
        self.assertEqual(set(versions), set("AB"))
        self.assertEqual(
            {backend for group in key.values() for backend in group}, set(spans)
        )
        merged = next(group for group in key.values() if len(group) == 2)
        self.assertEqual(set(merged), {"wav2vec2", "nemo_int8"})
        self.assertEqual(list(versions), list(listen.blind_versions(spans, 5)[0]))

    def test_summary_math_wilson_and_paired_ordering(self) -> None:
        key = {
            "A": ["wav2vec2"],
            "B": ["nemo_int8"],
            "C": ["mfa"],
            "_items": [
                {"item": "item-1", "labels": ["A", "B", "C"]},
                {"item": "item-2", "labels": ["A", "B"]},
            ],
        }
        sheet = [
            {"item": "item-1", "version label": "A", "rating": "good"},
            {"item": "item-1", "version label": "B", "rating": "early"},
            {"item": "item-1", "version label": "C", "rating": "missed"},
            {"item": "item-2", "version label": "A", "rating": "good"},
            {"item": "item-2", "version label": "B", "rating": "good"},
        ]
        result = listen.summarize_rows(sheet, key)
        baseline = result["backends"]["wav2vec2"]
        self.assertEqual(baseline["items_rated"], 2)
        self.assertEqual(baseline["ratings"]["good"], 2)
        self.assertEqual(baseline["good_rate"], 1.0)
        self.assertEqual(baseline["good_rate_wilson_95"], listen.wilson(2, 2))
        self.assertAlmostEqual(baseline["good_rate_wilson_95"][0], 0.3424, places=4)
        self.assertEqual(baseline["percentages"]["good"], 100.0)
        comparison = result["paired_comparisons"]["wav2vec2_vs_nemo_int8"]
        self.assertEqual(comparison["wav2vec2_better"], 1)
        self.assertEqual(comparison["ties"], 1)
        self.assertEqual(result["rows_rated"], 5)
        self.assertEqual(result["total_rows"], 5)
        self.assertFalse(result["partial"])
        encoded = json.dumps(result)
        self.assertTrue(listen.privacy_check(encoded))
        self.assertNotIn("item-1", encoded)

    def test_summary_skips_blank_ratings_and_allows_missing_rows(self) -> None:
        key = {
            "A": ["wav2vec2"],
            "B": ["nemo_int8"],
            "_items": [{"item": "item-1", "labels": ["A", "B"]}],
        }
        result = listen.summarize_rows(
            [
                {"item": "item-1", "version label": "A", "rating": "good"},
                {"item": "item-1", "version label": "B", "rating": ""},
            ],
            key,
        )
        self.assertEqual(result["rows_rated"], 1)
        self.assertEqual(result["total_rows"], 2)
        self.assertTrue(result["partial"])
        self.assertEqual(
            result["paired_comparisons"]["wav2vec2_vs_nemo_int8"]["items_compared"],
            0,
        )

    def test_summary_rejects_unknown_ratings_duplicate_and_unknown_rows(self) -> None:
        key = {
            "A": ["wav2vec2"],
            "_items": [{"item": "item-1", "labels": ["A"]}],
        }
        with self.assertRaisesRegex(ValueError, "Unknown rating"):
            listen.summarize_rows(
                [{"item": "item-1", "version label": "A", "rating": "excellent"}], key
            )
        with self.assertRaisesRegex(ValueError, "Duplicate sheet row"):
            listen.summarize_rows(
                [
                    {"item": "item-1", "version label": "A", "rating": "good"},
                    {"item": "item-1", "version label": "A", "rating": ""},
                ],
                key,
            )
        with self.assertRaisesRegex(ValueError, "Unknown sheet row"):
            listen.summarize_rows(
                [{"item": "other", "version label": "A", "rating": "good"}], key
            )

    def test_summary_zero_ratings_are_partial(self) -> None:
        result = listen.summarize_rows(
            [{"item": "item-1", "version label": "A", "rating": ""}],
            {"A": ["wav2vec2"], "_items": [{"item": "item-1", "labels": ["A"]}]},
        )
        self.assertEqual(result["rows_rated"], 0)
        self.assertTrue(result["partial"])

    def test_prepare_refuses_output_inside_repository(self) -> None:
        args = SimpleNamespace(
            root=Path(tempfile.gettempdir()),
            out=Path(listen.__file__).resolve().parents[1],
        )
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            listen.prepare(args)


if __name__ == "__main__":
    unittest.main()
