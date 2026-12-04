import unittest

import batch_eval


class BatchLogicTests(unittest.TestCase):
    def test_buckets_preserve_indices_by_length(self):
        self.assertEqual(batch_eval.buckets([4, 2, 4, 2, 1]), {4: [0, 2], 2: [1, 3], 1: [4]})

    def test_composition_caps_batches_without_mixing_lengths(self):
        result = batch_eval.batch_composition([3, 3, 3, 2, 2], 2)
        self.assertEqual(result, [(2, [3, 4]), (3, [0, 1]), (3, [2])])

    def test_last_logits_gathers_final_real_position(self):
        import numpy as np
        logits = np.arange(2 * 3 * 5).reshape(2, 3, 5)
        self.assertTrue(np.array_equal(batch_eval.last_logits(logits, 2, 3), logits[:, -1, :]))

    def test_last_logits_accepts_last_only_graph_output(self):
        import numpy as np
        logits = np.arange(2 * 1 * 5).reshape(2, 1, 5)
        self.assertTrue(np.array_equal(batch_eval.last_logits(logits, 2, 9), logits[:, 0, :]))

    def test_padded_matrix_right_pads_and_masks(self):
        import numpy as np
        ids, mask, lengths = batch_eval.padded_matrix([[11, 12, 13], [21]], 99)
        np.testing.assert_array_equal(ids, [[11, 12, 13], [21, 99, 99]])
        np.testing.assert_array_equal(mask, [[1, 1, 1], [1, 0, 0]])
        self.assertEqual(lengths, [3, 1])

    def test_gather_last_uses_each_rows_last_real_position(self):
        import numpy as np
        logits = np.arange(2 * 3 * 2).reshape(2, 3, 2)
        np.testing.assert_array_equal(batch_eval.gather_last(logits, [3, 1]),
                                      [[4, 5], [6, 7]])

    def test_padded_matrix_rejects_empty_sequences(self):
        with self.assertRaises(ValueError):
            batch_eval.padded_matrix([[1], []], 0)

    def test_gather_last_rejects_invalid_lengths(self):
        import numpy as np
        with self.assertRaises(ValueError):
            batch_eval.gather_last(np.zeros((1, 2, 3)), [3])


if __name__ == "__main__":
    unittest.main()
