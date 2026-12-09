import unittest

import numpy as np

import batch_padded


class PaddingTests(unittest.TestCase):
    def test_right_padding_builds_mask_and_preserves_lengths(self):
        ids, mask, lengths = batch_padded.padded_matrix([[11, 12, 13], [21]], 99)
        np.testing.assert_array_equal(ids, [[11, 12, 13], [21, 99, 99]])
        np.testing.assert_array_equal(mask, [[1, 1, 1], [1, 0, 0]])
        self.assertEqual(lengths, [3, 1])

    def test_gather_uses_each_rows_last_real_position(self):
        logits = np.arange(2 * 3 * 2).reshape(2, 3, 2)
        np.testing.assert_array_equal(batch_padded.gather_last(logits, [3, 1]),
                                      [[4, 5], [6, 7]])

    def test_gather_rejects_invalid_lengths(self):
        with self.assertRaises(ValueError):
            batch_padded.gather_last(np.zeros((1, 2, 3)), [3])


if __name__ == "__main__":
    unittest.main()
