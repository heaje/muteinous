"""Synthetic tests for the offline word-boundary refinement rules."""

from __future__ import annotations

import unittest

import numpy as np
import refine


class RefinementRuleTests(unittest.TestCase):
    def test_score_rows_margin_grid_cheapest_pair_and_word_split(self) -> None:
        rows = [
            {
                "rules": {"wav2vec2": {rule: (0.2, 0.3) for rule in refine.RULES}},
                "human": (0.1, 0.4),
                "duration": 1.0,
                "last_word_target": True,
            },
            {
                "rules": {"wav2vec2": {rule: (0.2, 0.3) for rule in refine.RULES}},
                "human": (0.1, 0.4),
                "duration": 1.0,
                "last_word_target": False,
            },
        ]

        result = refine.score_rows(rows)
        scored = result["rules"]["wav2vec2"]["R0"]

        self.assertEqual(
            len(scored["margin_grid"]),
            len(refine.BEFORE_GRID_MS) * len(refine.AFTER_GRID_MS),
        )
        pair = scored["cheapest_coverage_pairs"]["90"]
        self.assertEqual((pair["before_ms"], pair["after_ms"]), (100, 100))
        self.assertEqual(pair["covered_count"], 2)
        split = result["last_word_split"]["wav2vec2"]["R0"]["0/0"]
        self.assertEqual(split["last_word"]["n"], 1)
        self.assertEqual(split["mid_line"]["n"], 1)
        self.assertEqual(split["last_word"]["covered_count"], 0)
        self.assertEqual(split["mid_line"]["covered_count"], 0)

    def test_render_markdown_handles_empty_coverage(self) -> None:
        summary = {
            "target_occurrences_found": 0,
            "items": 0,
            "target_occurrences_unmatched": 0,
            "target_occurrences_untimed": 0,
            "key_span_reproduction": {
                aligner: {"mismatched_target_spans_over_1ms": 0}
                for aligner in refine.ALIGNERS
            },
            "human_word_length_ms": {
                "median": None,
                "p90": None,
                "min": None,
                "max": None,
                "bins": {},
            },
            "last_word_targets": 0,
            "scoring": refine.score_rows([]),
        }

        markdown = refine.render_markdown(summary)

        self.assertIn("(—%)", markdown)

    def test_r0_r1_and_r2_use_raw_timed_neighbours(self) -> None:
        spans = [(0.0, 0.10), (0.12, 0.20), None, (0.24, 0.32)]
        rms = np.zeros(78)
        centers = (np.arange(len(rms)) * 80 + 80) / 16000

        result = refine.refinement_rules(spans, 1, 0.4, rms, centers)

        self.assertEqual(result["R0"], (0.12, 0.20))
        self.assertEqual(result["R1"], (0.12, 0.24))
        self.assertEqual(result["R2"], (0.10, 0.24))

    def test_quiet_point_extends_and_neighbour_quiet_rule_trims(self) -> None:
        samples = np.zeros(12800, dtype=np.float32)
        samples[3200:6400] = 0.5
        rms, centers = refine.rms_frames(samples)
        spans = [(0.08, 0.10), (0.25, 0.35), (0.50, 0.52)]

        result = refine.refinement_rules(spans, 1, 0.8, rms, centers)

        self.assertLess(result["R3"][0], 0.22)
        self.assertGreater(result["R3"][1], 0.38)
        self.assertGreater(result["R4"][0], result["R2"][0])
        self.assertLess(result["R4"][0], spans[1][0])
        self.assertLess(result["R4"][1], result["R2"][1])
        self.assertGreater(result["R4"][1], spans[1][1])

    def test_r3_uses_limits_when_no_quiet_frame_or_scan_frames_remain(self) -> None:
        spans = [(0.10, 0.25), (0.30, 0.40), (0.45, 0.60)]
        centers = np.arange(0.305, 0.396, 0.005)
        rms = np.ones(len(centers))

        result = refine.refinement_rules(spans, 1, 0.8, rms, centers)

        self.assertAlmostEqual(result["R3"][0], 0.15)
        self.assertAlmostEqual(result["R3"][1], 0.55)

    def test_r3_stops_at_quiet_frames_in_both_directions(self) -> None:
        spans = [(0.10, 0.25), (0.30, 0.40), (0.45, 0.60)]
        centers = (np.arange(160) * 80 + 80) / 16000
        rms = np.zeros(len(centers))
        active = (centers >= 0.15) & (centers <= 0.55)
        rms[active] = 1.0
        start_quiet = int(np.argmin(np.abs(centers - 0.20)))
        end_quiet = int(np.argmin(np.abs(centers - 0.50)))
        rms[start_quiet] = 0.0
        rms[end_quiet] = 0.0

        result = refine.refinement_rules(spans, 1, 0.8, rms, centers)

        self.assertAlmostEqual(result["R3"][0], centers[start_quiet])
        self.assertAlmostEqual(result["R3"][1], centers[end_quiet])

    def test_r3_uses_clip_limits_when_no_rms_frames_are_available(self) -> None:
        spans = [(0.10, 0.25), (0.30, 0.40), (0.45, 0.60)]

        result = refine.refinement_rules(spans, 1, 0.8, np.empty(0), np.empty(0))

        self.assertAlmostEqual(result["R3"][0], 0.15)
        self.assertAlmostEqual(result["R3"][1], 0.55)

    def test_refinement_respects_clip_and_raw_span_bounds(self) -> None:
        samples = np.ones(16000, dtype=np.float32)
        rms, centers = refine.rms_frames(samples)
        spans = [(0.0, 0.08), (0.10, 0.20), (0.25, 0.30)]

        result = refine.refinement_rules(spans, 0, 1.0, rms, centers)

        self.assertEqual(result["R3"][0], 0.0)
        self.assertLessEqual(result["R3"][1], 1.0)
        for name in ("R3", "R4"):
            self.assertLessEqual(result[name][0], spans[0][0])
            self.assertGreaterEqual(result[name][1], spans[0][1])

    def test_coverage_and_extra_audio_respect_clip_bounds(self) -> None:
        covered, before, after, total = refine._cover_and_extra(
            (0.02, 0.12), (0.05, 0.15), 0.2, 50, 50
        )

        self.assertTrue(covered)
        self.assertAlmostEqual(before, 50.0)
        self.assertAlmostEqual(after, 20.0)
        self.assertAlmostEqual(total, 70.0)


if __name__ == "__main__":
    unittest.main()
