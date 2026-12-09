"""Synthetic contract tests for the experimental audiobook censor stage."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from experiments.audiobook_filter.censor import (
    _publish_no_replace,
    build_ranges,
    filter_tags,
    validate_paths,
)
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


def test_range_construction_merges_padded_intervals_and_clamps(
    wordlist: Wordlist,
) -> None:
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
    assert build_ranges(matches, words, 10, 1000, 2, 0.1, 0.1) == [
        (0.02, 0.25),
        (9.9, 10.0),
    ]


def test_path_boundaries_and_no_overwrite_race(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    book_dir = tmp_path / "book-folder"
    repo.mkdir()
    book_dir.mkdir()
    book = book_dir / "book.m4b"
    book.write_bytes(b"source")
    with pytest.raises(ValueError, match="outside the repository"):
        validate_paths(book, repo / "reports", tmp_path / "out", repo)
    with pytest.raises(ValueError, match="outside the book directory"):
        validate_paths(book, tmp_path / "reports", book_dir / "inside", repo)
    staging, final = tmp_path / "staging", tmp_path / "final"
    staging.write_bytes(b"complete")
    final.write_bytes(b"racer")
    with pytest.raises(FileExistsError):
        _publish_no_replace(staging, final)
    assert final.read_bytes() == b"racer"
    assert staging.read_bytes() == b"complete"


def test_tag_masking_preserves_same_length_and_non_descriptive_tags(
    wordlist: Wordlist,
) -> None:
    masked, changed = filter_tags(
        {
            "title": "Well, hell!",
            "artist": "hell",
            "AUDIBLE_ASIN": "hell",
            "genre": "hell",
        },
        wordlist,
    )
    assert masked == {"title": "Well, *****"}
    assert len(masked["title"]) == len("Well, hell!")
    assert changed == {"title": 1}


def _preflight_args(
    tmp_path: Path,
    words: list[dict[str, object]],
    *,
    source_hash: str | None = None,
    unresolved: list[object] | None = None,
) -> argparse.Namespace:
    from experiments.audiobook_filter.censor import _hash_file

    input_dir = tmp_path / "source"
    input_dir.mkdir(parents=True)
    book = input_dir / "book.m4b"
    book.write_bytes(b"synthetic source")
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"synthetic executable")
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
                "source_before": {
                    "sha256": source_hash or _hash_file(book),
                },
                "windows_unresolved": unresolved or [],
            }
        ),
        encoding="utf-8",
    )
    return argparse.Namespace(
        ffmpeg=ffmpeg,
        book=book,
        words_json=words_path,
        wordlist=wordlist_path,
        preset="moderate",
        out_dir=tmp_path / "reports",
        output_dir=tmp_path / "published",
        before_ms=80,
        after_ms=80,
        fade_ms=8,
        dry_run=False,
    )


def test_refuses_stale_analysis_and_unresolved_windows(tmp_path: Path) -> None:
    from experiments.audiobook_filter.censor import _run

    args = _preflight_args(
        tmp_path,
        [{"text": "hell", "start_s": 1.0, "end_s": 1.2}],
        source_hash="stale",
    )
    with pytest.raises(ValueError, match="sha256"):
        _run(args)
    args = _preflight_args(
        tmp_path / "unresolved",
        [{"text": "hell", "start_s": 1.0, "end_s": 1.2}],
        unresolved=[{"index": 0}],
    )
    with pytest.raises(ValueError, match="unresolved required analysis"):
        _run(args)


def test_unaligned_matching_target_reports_indices_and_refuses(
    tmp_path: Path,
) -> None:
    from experiments.audiobook_filter.censor import _run

    args = _preflight_args(
        tmp_path,
        [{"text": "hell", "start_s": None, "end_s": None}],
    )
    assert _run(args) == 3
    assert json.loads((tmp_path / "reports" / "edits.json").read_text())[
        "unaligned_target_indices"
    ] == [0]
    assert "0" in (tmp_path / "reports" / "report.txt").read_text()


def _ffmpeg_path() -> Path | None:
    value = os.environ.get("MUTEINOUS_TEST_FFMPEG")
    return Path(value).resolve() if value else None


@pytest.mark.skipif(
    _ffmpeg_path() is None,
    reason="MUTEINOUS_TEST_FFMPEG is unset; real FFmpeg integration was not requested",
)
def test_real_ffmpeg_end_to_end_preserves_chapters_cover_and_tags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ffmpeg = _ffmpeg_path()
    assert ffmpeg is not None
    ffprobe = ffmpeg.with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    source = input_dir / "synthetic.m4b"
    cover = tmp_path / "cover.jpg"
    metadata = tmp_path / "metadata.txt"
    metadata.write_text(
        ";FFMETADATA1\n"
        "title=Test Book\nartist=Unchanged Artist\ncomment=hell\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=5000\ntitle=hell Opening\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=5000\nEND=10000\ntitle=Ending\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=32x32:d=0.1",
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(cover),
        ],
        check=True,
    )
    subprocess.run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=10",
            "-i",
            str(metadata),
            "-i",
            str(cover),
            "-map",
            "0:a:0",
            "-map",
            "2:v:0",
            "-map_metadata",
            "1",
            "-map_chapters",
            "1",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-c:v",
            "copy",
            "-disposition:v:0",
            "attached_pic",
            "-f",
            "ipod",
            str(source),
        ],
        check=True,
    )
    source_probe = json.loads(
        subprocess.run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-show_chapters",
                "-show_data_hash",
                "sha256",
                "-of",
                "json",
                str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    source_cover = next(
        stream
        for stream in source_probe["streams"]
        if stream.get("disposition", {}).get("attached_pic")
    )
    source_cover_file = tmp_path / "source-cover.jpg"
    subprocess.run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-c",
            "copy",
            str(source_cover_file),
        ],
        check=True,
    )
    assert (
        hashlib.sha256(source_cover_file.read_bytes()).hexdigest()
        == hashlib.sha256(cover.read_bytes()).hexdigest()
    )

    words_path = tmp_path / "words.json"
    words_path.write_text(
        json.dumps(
            {
                "words": [
                    {"index": 0, "text": "hello", "start_s": 4.0, "end_s": 4.5},
                    {"index": 1, "text": "hell", "start_s": 5.0, "end_s": 5.4},
                    {"index": 2, "text": "world", "start_s": 6.0, "end_s": 6.4},
                ],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "metrics.json").write_text(
        json.dumps(
            {
                "source_before": {
                    "sha256": hashlib.sha256(source.read_bytes()).hexdigest()
                },
                "windows_unresolved": [],
            }
        ),
        encoding="utf-8",
    )
    wordlist = tmp_path / "words.toml"
    wordlist.write_text(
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
    reports, output = tmp_path / "reports", tmp_path / "published"
    reports.mkdir()
    output.mkdir()
    from experiments.audiobook_filter import censor

    assert censor.main.__name__ == "main"
    # Exercise _run directly without mutating process-global argv.
    args = argparse.Namespace(
        ffmpeg=ffmpeg,
        book=source,
        words_json=words_path,
        wordlist=wordlist,
        preset="moderate",
        out_dir=reports,
        output_dir=output,
        before_ms=80,
        after_ms=80,
        fade_ms=8,
        dry_run=False,
    )
    assert censor._run(args) == 0
    final = output / "synthetic (Censored).m4b"
    assert final.is_file()
    assert list(output.glob("*.m4b")) == [final]
    final_probe = json.loads(
        subprocess.run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-show_chapters",
                "-of",
                "json",
                str(final),
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    assert len(final_probe["chapters"]) == len(source_probe["chapters"]) == 2
    assert [c["tags"]["title"] for c in final_probe["chapters"]] == [
        "**** Opening",
        "Ending",
    ]
    assert [c["start_time"] for c in final_probe["chapters"]] == pytest.approx(
        [c["start_time"] for c in source_probe["chapters"]], abs=0.001
    )
    assert final_probe["format"]["tags"]["artist"] == "Unchanged Artist"
    assert final_probe["format"]["tags"]["comment"] == "****"
    final_cover = next(
        stream
        for stream in final_probe["streams"]
        if stream.get("disposition", {}).get("attached_pic")
    )
    assert final_cover["codec_name"] == source_cover["codec_name"]
    assert final_cover["disposition"]["attached_pic"] == 1
    final_cover_file = tmp_path / "final-cover.jpg"
    subprocess.run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(final),
            "-map",
            "0:v:0",
            "-c",
            "copy",
            str(final_cover_file),
        ],
        check=True,
    )
    assert (
        hashlib.sha256(final_cover_file.read_bytes()).hexdigest()
        == hashlib.sha256(source_cover_file.read_bytes()).hexdigest()
    )
    source_pcm = subprocess.run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    ).stdout
    result = subprocess.run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(final),
            "-map",
            "0:a:0",
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    ).stdout
    assert len(result) == len(source_pcm)
    import array
    import math

    source_samples, output_samples = array.array("f"), array.array("f")
    source_samples.frombytes(source_pcm)
    output_samples.frombytes(result)
    channels = next(
        s["channels"] for s in source_probe["streams"] if s["codec_type"] == "audio"
    )
    assert (
        max(
            abs(output_samples[i])
            for i in range(int(5 * 44100 * channels), int(5.3 * 44100 * channels))
        )
        < 0.02
    )
    outside = [
        (a, b)
        for sample, (a, b) in enumerate(zip(source_samples, output_samples))
        if sample // channels < int(4.92 * 44100)
        or sample // channels >= int(5.48 * 44100)
    ]
    assert math.sqrt(sum((a - b) ** 2 for a, b in outside) / len(outside)) < 0.04
    assert (reports / "metrics_censor.json").is_file()
    with pytest.raises(FileExistsError):
        censor._run(args)
    final.unlink()
    real_publish = censor._publish_no_replace

    def race_destination(staging: Path, destination: Path) -> None:
        destination.write_bytes(b"created after check")
        real_publish(staging, destination)

    monkeypatch.setattr(censor, "_publish_no_replace", race_destination)
    with pytest.raises(FileExistsError):
        censor._run(args)
    assert final.read_bytes() == b"created after check"
    assert not list(output.glob(".exoplanet-staging-*"))
