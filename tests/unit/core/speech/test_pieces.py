import numpy as np
import pytest

from muteinous.core.speech.pieces import split_pieces

pytestmark = pytest.mark.portable


def test_pieces_cut_in_quiet_window_and_cover_samples_once() -> None:
    samples = np.ones(20_000, dtype=np.float32)
    quiet_start = 16000 * 3 // 4
    samples[quiet_start : quiet_start + 3200] = 0
    pieces = list(split_pieces(samples, 16000))

    assert [start for start, _ in pieces] == [0, quiet_start + 1600]
    assert all(len(piece) <= 16000 for _, piece in pieces)
    assert np.array_equal(np.concatenate([piece for _, piece in pieces]), samples)
