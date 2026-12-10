from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from experiments.audiobook_filter.verify import (
    _require_source_bound_words,
    _stamp_derived_words,
    compare_streams,
    masked_outside,
    render_stdout_summary,
    render_summary,
    retranscription_metrics,
    seek_comparison,
    snr_db,
    tag_mask_only,
)


def test_tag_mask_only_accepts_only_same_length_asterisk_masks() -> None:
    assert tag_mask_only("bad word", "*** word")
    assert not tag_mask_only("bad word", "***** word")
    assert not tag_mask_only("artist", "Artist")


def test_verify_requires_words_json_source_binding() -> None:
    _require_source_bound_words({"source_sha256": "source"}, "source")
    with pytest.raises(ValueError, match="bind_legacy_words_json.py"):
        _require_source_bound_words({}, "source")
    with pytest.raises(ValueError, match="does not match"):
        _require_source_bound_words({"source_sha256": "other"}, "source")


def test_verify_stamps_derived_source_without_changing_output_binding(
    tmp_path: Path,
) -> None:
    path = tmp_path / "words.json"
    path.write_text('{"source_sha256":"output-hash","words":[]}', encoding="utf-8")
    _stamp_derived_words(path, "source-hash", "output-hash")
    words = json.loads(path.read_text(encoding="utf-8"))
    assert words["source_sha256"] == "output-hash"
    assert words["derived_from_source_sha256"] == "source-hash"


def test_stdout_tag_validation_lists_mismatches_without_tag_values() -> None:
    summary = render_stdout_summary(
        [
            {
                "status": "FAIL",
                "label": "tag preservation",
                "value": {
                    "mismatches": [
                        {
                            "name": "AUDIBLE_ASIN",
                            "expected": "PRIVATE-ASIN",
                            "actual": None,
                        },
                        {
                            "name": "copyright",
                            "expected": "© private rights",
                            "actual": "© changed rights",
                        },
                    ],
                    "info": [
                        {
                            "name": "PUBLISHER",
                            "actual_name": "publisher",
                            "kind": "tag_name_case_changed",
                        }
                    ],
                },
            }
        ]
    )
    assert "AUDIBLE_ASIN (expected length 12, actual length n/a)" in summary
    assert "copyright (expected length 16, actual length 16)" in summary
    assert "PUBLISHER" in summary
    assert "PRIVATE-ASIN" not in summary
    assert "private rights" not in summary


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


def test_compare_streams_is_lazy_and_matches_whole_array_statistics() -> None:
    rng = np.random.default_rng(9)
    source = rng.normal(size=(320, 2)).astype(np.float32)
    output = source.copy()
    output[10:18] = 0
    pulls = [0, 0]

    def blocks(data: np.ndarray, slot: int) -> Iterable[np.ndarray]:
        for start in range(0, len(data), 4):
            pulls[slot] += 1
            assert abs(pulls[0] - pulls[1]) <= 1
            yield data[start : start + 4]

    region = [
        {
            "core_start_s": 0.3125,
            "core_end_s": 0.5,
            "padded_start_s": 0.2,
            "padded_end_s": 0.55,
        }
    ]
    chapters = [{"start_time": 0, "end_time": 10}]
    actual = compare_streams(
        blocks(source, 0),
        blocks(output, 1),
        32,
        2,
        region,
        chapters,
        block_frames=4,
        duration_frames=320,
    )
    outside = np.ones(len(source), dtype=bool)
    outside[round(0.2 * 32) - 2 : round(0.55 * 32) + 2] = False
    error = source.astype(np.float64) - output.astype(np.float64)
    assert actual.core_peaks[0] == 0
    assert actual.signal_energy == float(
        np.sum(source[outside].astype(np.float64) ** 2)
    )
    assert actual.error_energy == float(np.sum(error[outside] ** 2))
    assert actual.max_abs_error == float(np.max(np.abs(error[outside])))
    assert actual.frames_source == actual.frames_output == len(source)


def test_render_summary_excludes_surface_context_and_transcript_sentinels() -> None:
    summary = render_summary(
        [
            {
                "status": "PASS",
                "label": "output checked",
                "value": {
                    "surface": "SENTINEL_SURFACE",
                    "context": "SENTINEL_CONTEXT",
                    "word": "SENTINEL_TRANSCRIPT",
                },
            }
        ]
    )
    assert "SENTINEL_" not in summary
    stdout = render_stdout_summary(
        [
            {
                "status": "INFO",
                "label": "safe check",
                "value": {
                    "surface": "SENTINEL_SURFACE",
                    "context": "SENTINEL_CONTEXT",
                    "word": "SENTINEL_TRANSCRIPT",
                },
            }
        ]
    )
    assert "SENTINEL_" not in stdout


def test_retranscription_metrics_report_padded_match_and_word_ratios() -> None:
    source = [
        {"text": "before", "start_s": 0.0, "end_s": 0.1},
        {"text": "target", "start_s": 0.4, "end_s": 0.6},
        {"text": "after", "start_s": 0.9, "end_s": 1.0},
    ]
    output = [dict(source[0]), dict(source[1])]
    region = [
        {
            "start_s": 0.4,
            "end_s": 0.6,
            "padded_start_s": 0.2,
            "padded_end_s": 0.8,
        }
    ]
    match = SimpleNamespace(token_range=(1, 1))
    actual = retranscription_metrics([match], output, source, region)
    assert actual["fraction_padded_time_with_target"] == pytest.approx(1 / 3)
    assert actual["output_to_source_word_count_ratio"] == pytest.approx(2 / 3)
    assert actual["outside_edit_words_disappeared_ratio"] == pytest.approx(0.5)
