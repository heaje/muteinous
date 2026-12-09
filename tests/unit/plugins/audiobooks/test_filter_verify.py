from __future__ import annotations

import numpy as np

from experiments.audiobook_filter.verify import (
    masked_outside,
    seek_comparison,
    snr_db,
    tag_mask_only,
)


def test_tag_mask_only_accepts_only_same_length_asterisk_masks() -> None:
    assert tag_mask_only("bad word", "*** word")
    assert not tag_mask_only("bad word", "***** word")
    assert not tag_mask_only("artist", "Artist")


def test_snr_and_frame_count_mismatch() -> None:
    source = np.ones((100, 1), dtype=np.float32)
    assert snr_db(source, source) == float("inf")
    value = snr_db(source, source * 0.5)
    assert value is not None and value > 0
    assert snr_db(source, source[:99]) is None


def test_guard_mask_excludes_padded_ranges_and_50ms_guards() -> None:
    mask = masked_outside(1000, 1000, [{"padded_start_s": 0.2, "padded_end_s": 0.3}])
    assert not mask[150:350].any()
    assert mask[149]
    assert mask[351]


def test_seek_comparison_reports_error_and_sample_count() -> None:
    result = seek_comparison(
        np.array([1, 2], dtype=np.float32), np.array([1, 3], dtype=np.float32)
    )
    assert result == {"sample_count": 2, "max_abs_error": 1.0}
