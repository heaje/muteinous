import unittest

import prefix_eval


class PrefixLogicTests(unittest.TestCase):
    class FakeRunner:
        def __init__(self):
            self.fallbacks = []

        def score_ids(self, ids, *, fallback=False):
            self.fallbacks.append(fallback)
            return {"ids": ids}

    def test_boundary_requires_exact_leading_token_slice(self):
        self.assertTrue(prefix_eval.is_exact_prefix([4, 5, 6], [4, 5]))
        self.assertFalse(prefix_eval.is_exact_prefix([4, 8, 6], [4, 5]))

    def test_exact_prefix_and_suffix_split(self):
        self.assertEqual(prefix_eval.split_ids([4, 5, 6, 7], [4, 5]), [6, 7])

    def test_nonleading_prefix_requests_full_prompt_fallback(self):
        self.assertIsNone(prefix_eval.split_ids([4, 8, 6], [4, 5]))

    def test_empty_suffix_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "suffix must include"):
            prefix_eval.split_ids([4, 5], [4, 5])

    def test_every_exact_row_uses_prefix_path_and_counts_are_reported(self):
        rows = [{"id": "one"}, {"id": "two"}, {"id": "three"}]
        encoded = {"one": [1], "two": [2], "three": [3]}
        exact = {"one": True, "two": True, "three": True}
        runner = self.FakeRunner()

        candidate, counts = prefix_eval._score_equivalence_rows(
            runner, rows, encoded, exact)

        self.assertEqual(runner.fallbacks, [False, False, False])
        self.assertEqual(set(candidate), {"one", "two", "three"})
        self.assertEqual(counts, {
            "n_items": 3, "n_prefix_path": 3, "n_fallback": 0,
        })

    def test_only_nonexact_row_uses_full_prompt_fallback(self):
        rows = [{"id": "exact"}, {"id": "bad"}, {"id": "also-exact"}]
        encoded = {"exact": [1], "bad": [2], "also-exact": [3]}
        exact = {"exact": True, "bad": False, "also-exact": True}
        runner = self.FakeRunner()

        _, counts = prefix_eval._score_equivalence_rows(
            runner, rows, encoded, exact)

        self.assertEqual(runner.fallbacks, [False, True, False])
        self.assertEqual(counts, {
            "n_items": 3, "n_prefix_path": 2, "n_fallback": 1,
        })


if __name__ == "__main__":
    unittest.main()
