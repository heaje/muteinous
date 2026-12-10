from __future__ import annotations

import unittest

import robustness


class RobustnessGeneratorsTest(unittest.TestCase):
    def test_truncation_keeps_target_and_whitespace_window(self):
        self.assertEqual(robustness.truncate_marked("one two three [[four five]] six seven eight", 1), "three [[four five]] six")

    def test_truncation_handles_zero_and_full_context(self):
        self.assertEqual(robustness.truncate_marked("a [[b]] c", 0), "[[b]]")
        self.assertEqual(robustness.truncate_marked("a [[b]] c", 12), "a [[b]] c")

    def test_truncation_rejects_invalid_marker(self):
        with self.assertRaisesRegex(ValueError, "no target marker"):
            robustness.truncate_marked("plain words", 2)
        with self.assertRaisesRegex(ValueError, "exactly one"):
            robustness.truncate_marked("[[one]] and [[two]]", 2)

    def test_duplicate_line_marks_first_occurrence_only(self):
        row = {"text": "A word here", "span": [2, 6], "matched": "word"}
        self.assertEqual(robustness.duplicate_line(row), "A [[word]] here A word here")

    def test_repeated_pairs_require_same_text_different_span_and_label(self):
        rows = [
            {"id": "a", "text": "same word", "span": [0, 4], "label": "keep"},
            {"id": "b", "text": "same word", "span": [5, 9], "label": "censor"},
            {"id": "c", "text": "same word", "span": [0, 4], "label": "censor"},
            {"id": "d", "text": "other", "span": [0, 5], "label": "censor"},
        ]
        self.assertEqual([[r["id"] for r in pair] for pair in robustness.repeated_pairs(rows)], [["a", "b"]])

    def test_marked_context_uses_exact_corpus_span(self):
        row = {"text": "a target target", "span": [2, 8]}
        self.assertEqual(robustness.marked_context(row), "a [[target]] target")


if __name__ == "__main__":
    unittest.main()
