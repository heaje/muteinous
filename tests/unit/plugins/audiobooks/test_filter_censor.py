"""Deterministic contract tests for the experimental audiobook censor stage."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any

import pytest

from experiments.audiobook_filter import censor
from experiments.audiobook_filter.wordmatch import Match, Wordlist, load_wordlist


@pytest.fixture
def wordlist(tmp_path: Path) -> Wordlist:
    path = tmp_path / "wordlist.toml"
    path.write_text(
        """
[[word]]
text = "hell"
match = "word"
category = "profanity"
level = "moderate"
ambiguous = true
[presets.moderate]
include = ["profanity:moderate"]
[presets.strict]
include = ["profanity:*"]
""",
        encoding="utf-8",
    )
    return load_wordlist(path)


def test_range_construction_merges_padded_intervals_and_clamps() -> None:
    matches = [
        Match((0, 0), "hell", "profanity", "moderate", True, "hell", (0,)),
        Match((1, 1), "hell", "profanity", "moderate", True, "hell", (1,)),
        Match((2, 2), "hell", "profanity", "moderate", True, "hell", (2,)),
    ]
    words = [
        {"start_s": 0.02, "end_s": 0.1},
        {"start_s": 0.18, "end_s": 0.25},
        {"start_s": 9.9, "end_s": 10.0},
    ]
    assert censor.build_ranges(matches, words, 10, 1000, 2, 0.1, 0.1) == [
        (0.02, 0.25),
        (9.9, 10.0),
    ]


def test_tag_masking_preserves_length_and_unselected_fields(wordlist: Wordlist) -> None:
    masked, changed = censor.filter_tags(
        {"title": "Well, hell!", "artist": "hell", "AUDIBLE_ASIN": "hell"},
        wordlist,
    )
    assert masked == {"title": "Well, *****"}
    assert len(masked["title"]) == len("Well, hell!")
    assert changed == {"title": 1}


def _arguments(tmp_path: Path, words: list[dict[str, Any]]) -> argparse.Namespace:
    source_dir = tmp_path / "source"
    source_dir.mkdir(parents=True)
    book = source_dir / "book.m4b"
    book.write_bytes(b"synthetic source")
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"fake executable")
    wordlist_path = tmp_path / "wordlist.toml"
    wordlist_path.write_text(
        """
[[word]]
text = "hell"
match = "word"
category = "profanity"
level = "moderate"
[presets.moderate]
include = ["profanity:moderate"]
[presets.strict]
include = ["profanity:*"]
""",
        encoding="utf-8",
    )
    words_path = tmp_path / "words.json"
    words_path.write_text(json.dumps({"words": words}), encoding="utf-8")
    (tmp_path / "metrics.json").write_text(
        json.dumps(
            {
                "source_before": {"sha256": censor._hash_file(book)},
                "windows_unresolved": [],
            }
        ),
        encoding="utf-8",
    )
    reports, output = tmp_path / "reports", tmp_path / "published"
    reports.mkdir()
    output.mkdir()
    return argparse.Namespace(
        ffmpeg=ffmpeg,
        book=book,
        words_json=words_path,
        wordlist=wordlist_path,
        preset="moderate",
        out_dir=reports,
        output_dir=output,
        before_ms=80,
        after_ms=80,
        fade_ms=8,
        dry_run=False,
    )


def _install_fake_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    metadata: dict[str, Any] = {
        "streams": [
            {
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "1000",
                "channels": 1,
            },
            {
                "codec_type": "video",
                "codec_name": "mjpeg",
                "disposition": {"attached_pic": 1},
            },
        ],
        "format": {"tags": {"title": "hell title", "artist": "Author"}},
        "chapters": [
            {
                "start_time": "0",
                "end_time": "1",
                "tags": {"title": "hell intro"},
            }
        ],
    }

    def probe(_ffmpeg: Path, path: Path) -> dict[str, Any]:
        result = copy.deepcopy(metadata)
        if path.name.endswith(".mux.m4b"):
            result["format"]["tags"]["title"] = "**** title"
            result["chapters"][0]["tags"]["title"] = "**** intro"
        return result

    monkeypatch.setattr(censor, "_probe", probe)
    monkeypatch.setattr(censor, "_count_frames", lambda *_args: 1000)

    def encode(
        _ffmpeg: Path, _book: Path, staging: Path, *_args: Any
    ) -> tuple[int, int, list[str]]:
        staging.write_bytes(b"encoded audio")
        return 1000, 20, ["fake encode"]

    def mux(command: list[str]) -> None:
        Path(command[-1]).write_bytes(b"muxed output")

    monkeypatch.setattr(censor, "_encode", encode)
    monkeypatch.setattr(censor, "_run_child", mux)


def test_refuses_stale_analysis_unresolved_windows_and_unaligned_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _install_fake_pipeline(monkeypatch)
    args = _arguments(
        tmp_path / "stale", [{"text": "hell", "start_s": 0.2, "end_s": 0.4}]
    )
    data = json.loads(args.words_json.read_text(encoding="utf-8"))
    data["source_sha256"] = "stale"
    args.words_json.write_text(json.dumps(data), encoding="utf-8")
    metrics_path = args.words_json.with_name("metrics.json")
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    metrics["source_before"]["sha256"] = "stale"
    metrics_path.write_text(json.dumps(metrics), encoding="utf-8")
    with pytest.raises(ValueError, match="sha256"):
        censor._run(args)

    args = _arguments(
        tmp_path / "unresolved", [{"text": "hell", "start_s": 0.2, "end_s": 0.4}]
    )
    metrics_path = args.words_json.with_name("metrics.json")
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    metrics["windows_unresolved"] = [{"index": 0}]
    metrics_path.write_text(json.dumps(metrics), encoding="utf-8")
    with pytest.raises(ValueError, match="unresolved required analysis"):
        censor._run(args)

    args = _arguments(
        tmp_path / "unaligned", [{"text": "hell", "start_s": None, "end_s": None}]
    )
    assert censor._run(args) == 3
    assert json.loads((args.out_dir / "edits.json").read_text())[
        "unaligned_target_indices"
    ] == [0]
    assert "params" in json.loads((args.out_dir / "edits.json").read_text())
    assert json.loads((args.out_dir / "edits.json").read_text())["regions"] == []
    assert "0" in (args.out_dir / "report.txt").read_text()
    assert capsys.readouterr().out


def test_path_boundaries_and_destination_no_overwrite(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    book_dir = tmp_path / "book-folder"
    repo.mkdir()
    book_dir.mkdir()
    book = book_dir / "book.m4b"
    book.write_bytes(b"source")
    with pytest.raises(ValueError, match="outside the repository"):
        censor.validate_paths(book, repo / "reports", tmp_path / "out", repo)
    with pytest.raises(ValueError, match="outside the book directory"):
        censor.validate_paths(book, tmp_path / "reports", book_dir / "inside", repo)

    staging, destination = tmp_path / "staging", tmp_path / "final"
    staging.write_bytes(b"complete")
    destination.write_bytes(b"racer")
    with pytest.raises(FileExistsError):
        censor._publish_no_replace(staging, destination)
    assert destination.read_bytes() == b"racer"
    assert staging.read_bytes() == b"complete"


def test_fake_pipeline_publishes_and_refuses_racing_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_pipeline(monkeypatch)
    args = _arguments(
        tmp_path,
        [{"text": "hell", "start_s": 0.2, "end_s": 0.4}],
    )
    assert censor._run(args) == 0
    final = args.output_dir / "book (Censored).m4b"
    assert final.read_bytes() == b"muxed output"
    assert (
        json.loads((args.out_dir / "metrics_censor.json").read_text())["frames_edited"]
        == 20
    )
    with pytest.raises(FileExistsError):
        censor._run(args)

    final.unlink()
    real_publish = censor._publish_no_replace

    def create_during_publish(staging: Path, destination: Path) -> None:
        destination.write_bytes(b"racer")
        real_publish(staging, destination)

    monkeypatch.setattr(censor, "_publish_no_replace", create_during_publish)
    with pytest.raises(FileExistsError):
        censor._run(args)
    assert final.read_bytes() == b"racer"
    assert not list(args.output_dir.glob(".exoplanet-staging-*"))


def test_fake_pipeline_reports_params_merged_regions_and_local_ass_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_pipeline(monkeypatch)
    args = _arguments(
        tmp_path,
        [
            {"text": "hell", "start_s": 0.02, "end_s": 0.1},
            {"text": "hell", "start_s": 0.18, "end_s": 0.25},
            {"text": "hell", "start_s": 0.6, "end_s": 0.61},
            {"text": "hell", "start_s": 0.9, "end_s": 1.0},
            {"text": "class", "start_s": 0.4, "end_s": 0.5},
        ],
    )
    assert censor._run(args) == 0
    edits_report = json.loads((args.out_dir / "edits.json").read_text())
    summary = json.loads((args.out_dir / "summary.json").read_text())
    params = edits_report["params"]
    assert params == summary["params"]
    assert params == {
        "before_ms": 80,
        "after_ms": 80,
        "fade_ms": 8,
        "curve": "cosine",
        "preset": "moderate",
        "wordlist_sha256": censor._hash_file(args.wordlist),
        "source_sha256": censor._hash_file(args.book),
        "duration_seconds": 1.0,
        "sample_rate": 1000,
        "channels": 1,
    }
    assert edits_report["edits"][0]["region_index"] == 0
    assert edits_report["edits"][1]["region_index"] == 0
    assert edits_report["edits"][2]["region_index"] == 1
    assert edits_report["edits"][3]["region_index"] == 2
    assert edits_report["regions"] == [
        {
            "start_s": 0.02,
            "end_s": 0.25,
            "padded_start_s": 0.0,
            "padded_end_s": 0.33,
            "core_start_s": 0.028,
            "core_end_s": 0.242,
            "member_edit_indices": [0, 1],
        },
        {
            "start_s": 0.6,
            "end_s": 0.61,
            "padded_start_s": 0.52,
            "padded_end_s": 0.69,
            "core_start_s": 0.605,
            "core_end_s": 0.605,
            "member_edit_indices": [2],
        },
        {
            "start_s": 0.9,
            "end_s": 1.0,
            "padded_start_s": 0.8200000000000001,
            "padded_end_s": 1.0,
            "core_start_s": 0.908,
            "core_end_s": 0.992,
            "member_edit_indices": [3],
        },
    ]
    assert edits_report["unmatched_ass_like"] == [
        {"index": 4, "text": "class", "start_s": 0.4, "end_s": 0.5}
    ]


def test_fake_pipeline_cleans_staging_after_mux_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_pipeline(monkeypatch)
    monkeypatch.setattr(
        censor,
        "_run_child",
        lambda _command: (_ for _ in ()).throw(RuntimeError("mux")),
    )
    args = _arguments(tmp_path, [{"text": "hell", "start_s": 0.2, "end_s": 0.4}])
    with pytest.raises(RuntimeError, match="mux"):
        censor._run(args)
    assert not list(args.output_dir.iterdir())
