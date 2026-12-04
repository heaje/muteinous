import unittest

import prefix_eval


class PrefixLogicTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
