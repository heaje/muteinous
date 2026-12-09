from __future__ import annotations

import json
from pathlib import Path

from experiments.audiobook_filter.analyze import (
    Window,
    make_windows,
    reusable_window,
    stitch_words,
    unresolved_exit_code,
    validate_output_path,
)
from muteinous.models.speech import WordTiming


def test_windows_cover_book_and_merge_short_tail() -> None:
    windows = make_windows(105, 60, 8)
    assert windows == [Window(0, 0, 60), Window(1, 52, 105)]
    assert windows[0].start == 0
    assert windows[-1].end == 105
    assert all(left.end > right.start for left, right in zip(windows, windows[1:]))


def test_stitch_deduplicates_overlap_by_midpoint_and_keeps_straddling_word() -> None:
    windows = [Window(0, 0, 60), Window(1, 52, 112)]
    words = stitch_words(
        windows,
        {
            0: [WordTiming("one", 50.0, 54.0), WordTiming("straddles", 55.0, 59.0)],
            1: [
                WordTiming("one", 0.0, 4.0),
                WordTiming("straddles", 3.0, 7.0),
                WordTiming("two", 10.0, 11.0),
            ],
        },
    )
    assert [word["text"] for word in words] == ["one", "straddles", "two"]
    assert sum(word["text"] == "one" for word in words) == 1
    assert words[0]["window"] == 0


def test_resume_requires_matching_signature_source_and_geometry(tmp_path: Path) -> None:
    window = Window(2, 20, 40)
    path = tmp_path / "window.json"
    path.write_text(
        json.dumps(
            {
                "pipeline_signature": "sig",
                "source_sha256": "src",
                "window_start": 20,
                "window_duration": 20,
                "words": [],
            }
        ),
        encoding="utf-8",
    )
    assert reusable_window(path, "sig", "src", window) is not None
    assert reusable_window(path, "other", "src", window) is None


def test_unresolved_exit_code_only_blocks_full_run() -> None:
    assert unresolved_exit_code("full", ["failed"]) == 3
    assert unresolved_exit_code("sample", ["failed"]) == 0
    assert unresolved_exit_code("full", []) == 0


def test_output_directory_must_be_outside_repo_and_book(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    book_dir = tmp_path / "books"
    repo.mkdir()
    book_dir.mkdir()
    book = book_dir / "book.m4b"
    for output in (repo / "results", book_dir / "results"):
        try:
            validate_output_path(output, repo, book)
        except ValueError:
            pass
        else:
            raise AssertionError("protected output directory was accepted")
