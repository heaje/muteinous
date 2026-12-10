"""Deterministic contract tests for the experimental audiobook censor stage."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
import tracemalloc
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from experiments.audiobook_filter import censor
from experiments.audiobook_filter.wordmatch import Match, Wordlist, load_wordlist
from muteinous.plugins.audiobooks.container import MOOV_LIMIT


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


def test_probe_decodes_ffprobe_json_as_strict_utf8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = "℗ © — ’ “ ” e\u0301"
    payload = json.dumps({"format": {"tags": {"title": expected}}}).encode("utf-8")

    def fake_run(_command: list[str], **kwargs: Any) -> SimpleNamespace:
        assert kwargs["text"] is True
        assert kwargs["encoding"] == "utf-8"
        assert kwargs["errors"] == "strict"
        return SimpleNamespace(
            stdout=payload.decode(kwargs["encoding"], errors=kwargs["errors"])
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = censor._probe(tmp_path / "ffmpeg.exe", tmp_path / "book.m4b")
    assert result["format"]["tags"]["title"] == expected


def test_format_tag_comparison_exempts_container_metadata() -> None:
    source = {
        "major_brand": "isom",
        "minor_version": "512",
        "compatible_brands": "isomiso2mp41",
        "encoder": "source muxer",
    }
    output = {
        "major_brand": "ipod",
        "minor_version": "0",
        "compatible_brands": "M4A mp42isom",
        "encoder": "output muxer",
    }
    mismatches, infos = censor.compare_format_tags(source, output)
    assert mismatches == []
    assert {item["name"] for item in infos} == set(
        censor.CONTAINER_TECHNICAL_FORMAT_TAGS
    )


def test_format_tag_comparison_aggregates_user_tag_mismatches_and_info() -> None:
    source = {
        "AUDIBLE_ASIN": "B000000001",
        "copyright": "© Original Rights",
        "PUBLISHER": "Publisher",
        "language": "en",
        "creation_time": "2020-01-01",
        "major_brand": "isom",
        "album": "hell album",
    }
    output = {
        "copyright": "© Changed Rights",
        "publisher": "Publisher",
        "language": "fr",
        "creation_time": "2026-01-01",
        "major_brand": "ipod",
        "album": "**** album",
    }
    mismatches, infos = censor.compare_format_tags(
        source, output, maskable_names=frozenset({"album"})
    )
    assert [item["name"] for item in mismatches] == [
        "AUDIBLE_ASIN",
        "copyright",
        "language",
    ]
    assert {item["kind"] for item in infos} == {
        "tag_name_case_changed",
        "creation_time_differs",
        "container_technical_tag_exempt",
    }
    publisher_info = next(
        item for item in infos if item["kind"] == "tag_name_case_changed"
    )
    assert publisher_info["name"] == "PUBLISHER"
    assert publisher_info["actual_name"] == "publisher"
    assert all("expected" in item and "actual" in item for item in mismatches)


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
    words_path.write_text(
        json.dumps(
            {
                "source_sha256": censor._hash_file(book),
                "duration_seconds": 1.0,
                "sample_rate": 1000,
                "channels": 1,
                "words": words,
            }
        ),
        encoding="utf-8",
    )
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
        extra_words_json=[],
        wordlist=wordlist_path,
        preset="moderate",
        out_dir=reports,
        output_dir=output,
        before_ms=80,
        after_ms=80,
        fade_ms=8,
        dry_run=False,
    )


def _write_extra_words(
    path: Path,
    words: list[dict[str, Any]],
    *,
    duration: float = 1.0,
    sample_rate: int = 1000,
    channels: int = 1,
    source_sha256: str | None = None,
    derived_from_source_sha256: str | None = None,
) -> None:
    source_hash = source_sha256 or censor._hash_file(
        path.parent / "source" / "book.m4b"
    )
    value: dict[str, Any] = {
        "source_sha256": source_hash,
        "duration_seconds": duration,
        "sample_rate": sample_rate,
        "channels": channels,
        "words": words,
    }
    if derived_from_source_sha256 is not None:
        value["derived_from_source_sha256"] = derived_from_source_sha256
    path.write_text(
        json.dumps(value),
        encoding="utf-8",
    )


def test_extra_transcript_extends_adds_and_records_origins(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _install_fake_pipeline(monkeypatch)
    args = _arguments(
        tmp_path,
        [{"text": "hell", "start_s": 0.3, "end_s": 0.4}],
    )
    args.dry_run = True
    extra = tmp_path / "extra.json"
    _write_extra_words(
        extra,
        [
            {"text": "hell", "start_s": 0.22, "end_s": 0.32},
            {"text": "hell", "start_s": 0.75, "end_s": 0.85},
        ],
    )
    args.extra_words_json = [extra]

    assert censor._run(args) == 0
    report = json.loads((args.out_dir / "edits.json").read_text(encoding="utf-8"))
    summary = json.loads((args.out_dir / "summary.json").read_text(encoding="utf-8"))
    assert report["params"]["extra_words_json_sha256"] == [censor._hash_file(extra)]
    assert report["params"]["extra_ranges_added"] == 1
    assert report["params"]["extra_ranges_extended"] == 1
    assert report["regions"][0]["start_s"] == pytest.approx(0.22)
    assert report["regions"][0]["end_s"] == pytest.approx(0.4)
    assert set(report["regions"][0]["origins"]) == {"source", "extra:1"}
    assert report["regions"][1]["origins"] == ["extra:1"]
    assert report["edits"][0]["origins"] == ["source"]
    assert [edit["origins"] for edit in report["edits"][1:]] == [
        ["extra:1"],
        ["extra:1"],
    ]
    assert summary["extra_ranges_added"] == 1
    assert summary["extra_ranges_extended"] == 1
    printed = json.loads(capsys.readouterr().out)
    assert printed["extra_ranges_added"] == 1


def test_derived_extra_transcript_bound_to_source_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_pipeline(monkeypatch)
    args = _arguments(tmp_path, [{"text": "hello", "start_s": 0.3, "end_s": 0.4}])
    args.dry_run = True
    extra = tmp_path / "derived-extra.json"
    _write_extra_words(
        extra,
        [{"text": "hell", "start_s": 0.5, "end_s": 0.6}],
        source_sha256="censored-output-hash",
        derived_from_source_sha256=censor._hash_file(args.book),
    )
    args.extra_words_json = [extra]
    assert censor._run(args) == 0


@pytest.mark.parametrize(
    ("source_sha256", "derived_from_source_sha256", "message"),
    [
        ("censored-output-hash", "wrong-source", "source sha256"),
        (None, None, "bind_legacy_words_json.py"),
    ],
)
def test_extra_transcript_without_source_binding_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source_sha256: str | None,
    derived_from_source_sha256: str | None,
    message: str,
) -> None:
    _install_fake_pipeline(monkeypatch)
    args = _arguments(tmp_path, [{"text": "hello", "start_s": 0.3, "end_s": 0.4}])
    extra = tmp_path / "unbound-extra.json"
    _write_extra_words(
        extra,
        [{"text": "hell", "start_s": 0.5, "end_s": 0.6}],
        source_sha256=source_sha256,
        derived_from_source_sha256=derived_from_source_sha256,
    )
    if source_sha256 is None:
        value = json.loads(extra.read_text(encoding="utf-8"))
        value.pop("source_sha256")
        extra.write_text(json.dumps(value), encoding="utf-8")
    args.extra_words_json = [extra]
    with pytest.raises(ValueError, match=message):
        censor._run(args)


def test_extra_transcript_requires_compatible_duration_and_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_pipeline(monkeypatch)
    args = _arguments(tmp_path, [{"text": "hell", "start_s": 0.3, "end_s": 0.4}])
    extra = tmp_path / "extra.json"
    _write_extra_words(
        extra,
        [{"text": "hell", "start_s": 0.2, "end_s": 0.3}],
        duration=1.051,
    )
    args.extra_words_json = [extra]
    with pytest.raises(ValueError, match="duration within 50 ms"):
        censor._run(args)
    _write_extra_words(
        extra,
        [{"text": "hell", "start_s": 0.2, "end_s": 0.3}],
        sample_rate=500,
    )
    with pytest.raises(ValueError, match="sample_rate 1000"):
        censor._run(args)
    _write_extra_words(
        extra,
        [{"text": "hell", "start_s": 0.2, "end_s": 0.3}],
        channels=2,
    )
    with pytest.raises(ValueError, match="channels 1"):
        censor._run(args)


def test_extra_ranges_clamp_at_file_edges_and_merge_regions() -> None:
    entries = [
        (0.0, 0.1, "source"),
        (0.16, 0.2, "extra:1"),
        (0.9, 1.0, "extra:2"),
    ]
    regions = censor._merge_origin_ranges(
        entries, duration=1.0, rate=1000, before=0.08, after=0.08
    )
    assert regions == [
        {"start_s": 0.0, "end_s": 0.2, "origins": ["source", "extra:1"]},
        {"start_s": 0.9, "end_s": 1.0, "origins": ["extra:2"]},
    ]
    assert max(0.0, regions[0]["start_s"] - 0.08) == 0.0
    assert min(1.0, regions[1]["end_s"] + 0.08) == 1.0


def _install_fake_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    metadata: dict[str, Any] = {
        "streams": [
            {
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "1000",
                "channels": 1,
                "duration": "1.0",
            },
            {
                "codec_type": "video",
                "codec_name": "mjpeg",
                "index": 1,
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
        def atom(kind: bytes, body: bytes) -> bytes:
            return (len(body) + 8).to_bytes(4, "big") + kind + body

        Path(command[-1]).write_bytes(
            atom(b"ftyp", b"isom")
            + atom(b"mdat", b"audio")
            + atom(b"moov", atom(b"mvhd", b"header"))
        )

    def extract_cover(
        _ffmpeg: Path, _book: Path, _stream_index: int, destination: Path
    ) -> None:
        destination.write_bytes(b"cover")

    monkeypatch.setattr(censor, "_encode", encode)
    monkeypatch.setattr(censor, "_extract_cover", extract_cover)
    monkeypatch.setattr(censor, "_run_child", mux)
    monkeypatch.setattr(censor, "_restore_native_freeform_tags", lambda *_args: [])


def test_fake_pipeline_reports_all_metadata_mismatches_without_leaking_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _install_fake_pipeline(monkeypatch)
    original_probe = censor._probe

    def probe(ffmpeg: Path, path: Path) -> dict[str, Any]:
        result = original_probe(ffmpeg, path)
        tags = result["format"]["tags"]
        if path.name.endswith(".mux.m4b"):
            tags["copyright"] = "© changed rights"
            tags["publisher"] = "Press"
            tags["major_brand"] = "ipod"
        else:
            tags.update(
                {
                    "AUDIBLE_ASIN": "PRIVATE-ASIN",
                    "copyright": "© original rights",
                    "PUBLISHER": "Press",
                    "major_brand": "isom",
                }
            )
        return result

    monkeypatch.setattr(censor, "_probe", probe)
    args = _arguments(tmp_path, [{"text": "hell", "start_s": 0.2, "end_s": 0.4}])
    with pytest.raises(RuntimeError, match="AUDIBLE_ASIN.*copyright"):
        censor._run(args)

    output = capsys.readouterr().out
    assert "PRIVATE-ASIN" not in output
    assert "original rights" not in output
    report = json.loads((args.out_dir / "metadata_validation.json").read_text())
    assert [item["name"] for item in report["mismatches"]] == [
        "AUDIBLE_ASIN",
        "copyright",
    ]
    assert report["mismatches"][0]["expected"] == "PRIVATE-ASIN"
    assert report["mismatches"][0]["actual"] is None
    assert report["mismatches"][1]["expected"] == "© original rights"
    assert {item["kind"] for item in report["info"]} == {
        "tag_name_case_changed",
        "container_technical_tag_exempt",
    }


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


def test_legacy_words_need_explicit_binding_and_bound_copy_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from experiments.audiobook_filter.bind_legacy_words_json import bind

    _install_fake_pipeline(monkeypatch)
    args = _arguments(
        tmp_path / "legacy", [{"text": "hell", "start_s": 0.2, "end_s": 0.4}]
    )
    data = json.loads(args.words_json.read_text(encoding="utf-8"))
    data.pop("source_sha256")
    args.words_json.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="bind_legacy_words_json.py"):
        censor._run(args)
    bound = args.words_json.with_name("bound-words.json")
    bind(args.book, args.words_json, bound)
    args.words_json = bound
    args.dry_run = True
    assert censor._run(args) == 0


def test_extra_words_source_mismatch_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_pipeline(monkeypatch)
    args = _arguments(
        tmp_path / "extra-mismatch", [{"text": "hell", "start_s": 0.2, "end_s": 0.4}]
    )
    args.dry_run = True
    extra = tmp_path / "extra-mismatch" / "extra-mismatch.json"
    _write_extra_words(extra, [{"text": "hell", "start_s": 0.3, "end_s": 0.4}])
    extra_data = json.loads(extra.read_text(encoding="utf-8"))
    extra_data["source_sha256"] = "not-the-source"
    extra.write_text(json.dumps(extra_data), encoding="utf-8")
    args.extra_words_json = [extra]
    with pytest.raises(ValueError, match="source sha256"):
        censor._run(args)


def test_nero_chapter_append_has_expected_bytes(tmp_path: Path) -> None:
    def atom(kind: bytes, payload: bytes) -> bytes:
        return (len(payload) + 8).to_bytes(4, "big") + kind + payload

    original = (
        atom(b"ftyp", b"isom")
        + atom(b"mdat", b"audio")
        + atom(b"moov", atom(b"trak", b"track"))
    )
    path = tmp_path / "expected.mp4"
    path.write_bytes(original)
    chapter = {"start_time": 1.25, "tags": {"title": "Chapter"}}
    entries = b"\x01\x00\x00\x00\x00\x00\x00\x00\x01"
    entries += (12_500_000).to_bytes(8, "big") + b"\x07Chapter"
    chpl = atom(b"chpl", entries)
    old_expected = original[: -len(atom(b"moov", atom(b"trak", b"track")))] + atom(
        b"moov", atom(b"trak", b"track") + atom(b"udta", chpl)
    )
    censor._append_nero_chapters(path, [chapter])
    assert path.read_bytes() == old_expected
    assert not path.with_name(path.name + ".chpl-stage").exists()


def test_nero_chapter_append_refuses_existing_stage_without_modifying_files(
    tmp_path: Path,
) -> None:
    def atom(kind: bytes, payload: bytes) -> bytes:
        return (len(payload) + 8).to_bytes(4, "big") + kind + payload

    original = (
        atom(b"ftyp", b"isom")
        + atom(b"mdat", b"audio")
        + atom(b"moov", atom(b"trak", b"track"))
    )
    path = tmp_path / "pre-existing-stage.mp4"
    path.write_bytes(original)
    stage = path.with_name(path.name + ".chpl-stage")
    sentinel = b"unrelated pre-existing stage"
    stage.write_bytes(sentinel)

    with pytest.raises(FileExistsError, match="chapter staging file already exists"):
        censor._append_nero_chapters(
            path, [{"start_time": 1.25, "tags": {"title": "Chapter"}}]
        )

    assert path.read_bytes() == original
    assert stage.read_bytes() == sentinel


def test_nero_chapter_append_memory_is_bounded_for_large_mdat(tmp_path: Path) -> None:
    def atom(kind: bytes, payload: bytes) -> bytes:
        return (len(payload) + 8).to_bytes(4, "big") + kind + payload

    path = tmp_path / "large.mp4"
    prefix = atom(b"ftyp", b"isom")
    mdat_header = (300 * 1024 * 1024 + 8).to_bytes(4, "big") + b"mdat"
    moov = atom(b"moov", atom(b"trak", b"track"))
    with path.open("wb") as stream:
        stream.write(prefix)
        stream.write(mdat_header)
        stream.seek(len(prefix) + len(mdat_header) + 300 * 1024 * 1024 - 1)
        stream.write(b"\0")
        stream.write(moov)
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        remaining = len(prefix) + len(mdat_header) + 300 * 1024 * 1024
        while remaining:
            block = reader.read(min(1024 * 1024, remaining))
            digest.update(block)
            remaining -= len(block)
    tracemalloc.start()
    censor._append_nero_chapters(
        path, [{"start_time": 1.0, "tags": {"title": "Chapter"}}]
    )
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 32 * 1024 * 1024
    after = hashlib.sha256()
    with path.open("rb") as reader:
        remaining = len(prefix) + len(mdat_header) + 300 * 1024 * 1024
        while remaining:
            block = reader.read(min(1024 * 1024, remaining))
            after.update(block)
            remaining -= len(block)
    assert after.digest() == digest.digest()
    with path.open("rb") as reader:
        reader.seek(len(prefix) + len(mdat_header) + 300 * 1024 * 1024)
        output_moov_size = int.from_bytes(reader.read(4), "big")
        reader.seek(0, 2)
        assert (
            len(prefix) + len(mdat_header) + 300 * 1024 * 1024 + output_moov_size
            == reader.tell()
        )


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


def test_nero_chapter_atom_appends_to_existing_udta_and_refuses_bad_layout(
    tmp_path: Path,
) -> None:
    def atom(kind: bytes, body: bytes) -> bytes:
        return (len(body) + 8).to_bytes(4, "big") + kind + body

    path = tmp_path / "synthetic.m4b"
    ftyp = atom(b"ftyp", b"isom")
    mdat = atom(b"mdat", b"audio")
    udta = atom(b"udta", atom(b"meta", b"keep"))
    moov = atom(b"moov", atom(b"mvhd", b"header") + udta)
    path.write_bytes(ftyp + mdat + moov)
    censor._append_nero_chapters(
        path,
        [{"start_time": "2500", "tags": {"title": "Long chapter"}}],
    )
    result = path.read_bytes()
    assert result.startswith(ftyp + mdat)
    assert b"meta" in result and b"chpl" in result
    assert int.from_bytes(result[len(ftyp) + len(mdat) :][:4], "big") == len(
        result
    ) - len(ftyp) - len(mdat)
    assert b"\x01\x00\x00\x00\x00\x00\x00\x00\x01" in result
    assert "Long chapter".encode() in result

    path.write_bytes(ftyp + mdat + atom(b"free", b"") + moov)
    with pytest.raises(RuntimeError, match="layout"):
        censor._append_nero_chapters(path, [])


def test_nero_chapters_refuse_overlong_titles(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.m4b"
    path.write_bytes(
        (12).to_bytes(4, "big")
        + b"ftyp"
        + b"isom"
        + (9).to_bytes(4, "big")
        + b"mdat"
        + b"x"
        + (16).to_bytes(4, "big")
        + b"moov"
        + (8).to_bytes(4, "big")
        + b"trak"
    )
    with pytest.raises(RuntimeError, match="255 UTF-8 bytes"):
        censor._append_nero_chapters(
            path, [{"start_time": 0, "tags": {"title": "x" * 256}}]
        )


def _mp4_atom(kind: bytes, payload: bytes) -> bytes:
    return (len(payload) + 8).to_bytes(4, "big") + kind + payload


def _freeform_atom(name: str, value: str) -> bytes:
    return _mp4_atom(
        b"----",
        _mp4_atom(b"mean", b"\x00\x00\x00\x00com.apple.iTunes")
        + _mp4_atom(b"name", b"\x00\x00\x00\x00" + name.encode("utf-8"))
        + _mp4_atom(
            b"data", b"\x00\x00\x00\x01\x00\x00\x00\x00" + value.encode("utf-8")
        ),
    )


def _metadata_moov(ilst_atoms: list[bytes]) -> bytes:
    ilst = _mp4_atom(b"ilst", b"".join(ilst_atoms))
    meta = _mp4_atom(b"meta", b"\x00\x00\x00\x00" + ilst)
    udta = _mp4_atom(b"udta", meta + _mp4_atom(b"chpl", b"existing chapter"))
    return _mp4_atom(b"moov", _mp4_atom(b"mvhd", b"header") + udta)


def _freeform_atoms(moov: bytes) -> dict[str, list[bytes]]:
    moov_children = censor._native_boxes(moov[8:], context="test moov")
    udta = next(raw for kind, raw in moov_children if kind == b"udta")
    udta_children = censor._native_boxes(udta[8:], context="test udta")
    meta = next(raw for kind, raw in udta_children if kind == b"meta")
    meta_children = censor._native_boxes(meta[12:], context="test meta")
    ilst = next(raw for kind, raw in meta_children if kind == b"ilst")
    result: dict[str, list[bytes]] = {}
    for kind, raw in censor._native_boxes(ilst[8:], context="test ilst"):
        if kind == b"----":
            result.setdefault(censor._freeform_name(raw), []).append(raw)
    return result


def _write_native_mp4(path: Path, moov: bytes) -> None:
    path.write_bytes(_mp4_atom(b"ftyp", b"isom") + _mp4_atom(b"mdat", b"audio") + moov)


def test_native_freeform_restore_appends_exact_source_atoms_and_skips_duplicates(
    tmp_path: Path,
) -> None:
    exact = _freeform_atom("AUDIBLE_ASIN", "℗ identifier e\u0301")
    publisher = _freeform_atom("PUBLISHER", "Publisher")
    source = tmp_path / "source.m4b"
    output = tmp_path / "output.m4b"
    _write_native_mp4(source, _metadata_moov([exact, publisher]))
    existing_duplicate = _freeform_atom("audible_asin", "muxer version")
    _write_native_mp4(output, _metadata_moov([existing_duplicate]))

    restored = censor._restore_native_freeform_tags(source, output, {})

    final_offset, final_moov = censor._native_read_moov(output, output=True)
    final_atoms = _freeform_atoms(final_moov)
    assert final_offset + len(final_moov) == output.stat().st_size
    assert restored == [("PUBLISHER", publisher)]
    assert final_atoms["audible_asin"] == [existing_duplicate]
    assert final_atoms["PUBLISHER"] == [publisher]
    assert b"chpl" in final_moov
    assert sum(size for _kind, _offset, size in censor._native_top_level(output)) == (
        output.stat().st_size
    )


def test_native_freeform_restore_rebuilds_override_data_as_utf8(tmp_path: Path) -> None:
    source_atom = _freeform_atom("AUDIBLE_ASIN", "source value")
    source, output = tmp_path / "source.m4b", tmp_path / "output.m4b"
    _write_native_mp4(source, _metadata_moov([source_atom]))
    _write_native_mp4(output, _metadata_moov([]))

    censor._restore_native_freeform_tags(
        source, output, {"audible_asin": "replacement ℗ e\u0301"}
    )

    _offset, final_moov = censor._native_read_moov(output, output=True)
    final_atom = _freeform_atoms(final_moov)["AUDIBLE_ASIN"][0]
    children = censor._native_boxes(final_atom[8:], context="test freeform")
    data = next(raw for kind, raw in children if kind == b"data")
    assert data[8:16] == b"\x00\x00\x00\x01\x00\x00\x00\x00"
    assert data[16:].decode("utf-8") == "replacement ℗ e\u0301"


def test_native_freeform_restore_refuses_missing_ilst_and_moov_not_last(
    tmp_path: Path,
) -> None:
    source, output = tmp_path / "source.m4b", tmp_path / "output.m4b"
    source_moov = _metadata_moov([_freeform_atom("PUBLISHER", "Publisher")])
    _write_native_mp4(source, source_moov)
    missing_ilst = _mp4_atom(
        b"moov",
        _mp4_atom(b"mvhd", b"header")
        + _mp4_atom(b"udta", _mp4_atom(b"meta", b"\x00\x00\x00\x00")),
    )
    _write_native_mp4(output, missing_ilst)
    with pytest.raises(RuntimeError, match="meta must contain exactly one ilst"):
        censor._restore_native_freeform_tags(source, output, {})

    output.write_bytes(
        _mp4_atom(b"ftyp", b"isom") + source_moov + _mp4_atom(b"mdat", b"audio")
    )
    with pytest.raises(RuntimeError, match="final moov"):
        censor._restore_native_freeform_tags(source, output, {})


def test_native_freeform_restore_refuses_oversized_and_extended_size_boxes(
    tmp_path: Path,
) -> None:
    source, output = tmp_path / "source.m4b", tmp_path / "output.m4b"
    _write_native_mp4(output, _metadata_moov([]))
    oversized_size = MOOV_LIMIT + 1
    with source.open("wb") as stream:
        stream.write(_mp4_atom(b"ftyp", b"isom"))
        stream.write(_mp4_atom(b"mdat", b"audio"))
        stream.write(oversized_size.to_bytes(4, "big") + b"moov")
        stream.truncate(oversized_size + 25)
    with pytest.raises(RuntimeError, match="moov exceeds"):
        censor._restore_native_freeform_tags(source, output, {})

    source.write_bytes(
        _mp4_atom(b"ftyp", b"isom")
        + (1).to_bytes(4, "big")
        + b"mdat"
        + (16).to_bytes(8, "big")
        + b"12345678"
    )
    with pytest.raises(RuntimeError, match="extended 64-bit"):
        censor._restore_native_freeform_tags(source, output, {})


def test_mux_stderr_is_failure_even_when_ffmpeg_exits_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class MuxProcess:
        returncode = 0

        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            pass

        def communicate(self) -> tuple[None, bytes]:
            return None, b"[ipod @ muxer] chapter duration warning"

        def poll(self) -> int:
            return 0

        def wait(self) -> int:
            return 0

    monkeypatch.setattr(subprocess, "Popen", MuxProcess)
    with pytest.raises(RuntimeError, match="FFmpeg mux failed"):
        censor._run_child(["ffmpeg"])


def test_fake_pipeline_rejects_audio_duration_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_pipeline(monkeypatch)
    original_probe = censor._probe

    def drift_probe(ffmpeg: Path, path: Path) -> dict[str, Any]:
        result = original_probe(ffmpeg, path)
        if path.name.endswith(".mux.m4b"):
            result["streams"][0]["duration"] = "1.03"
        return result

    monkeypatch.setattr(censor, "_probe", drift_probe)
    args = _arguments(tmp_path, [{"text": "hell", "start_s": 0.2, "end_s": 0.4}])
    with pytest.raises(RuntimeError, match="audio duration differs"):
        censor._run(args)
    assert not list(args.output_dir.iterdir())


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
    assert b"chpl" in final.read_bytes()
    assert b"**** intro" in final.read_bytes()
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
    assert {
        key: value for key, value in params.items() if key != "extra_words_json_sha256"
    } == summary["params"]
    assert "extra_words_json_sha256" not in summary["params"]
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
        "extra_words_json_sha256": [],
        "extra_ranges_added": 0,
        "extra_ranges_extended": 0,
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
            "origins": ["source"],
        },
        {
            "start_s": 0.6,
            "end_s": 0.61,
            "padded_start_s": 0.52,
            "padded_end_s": 0.69,
            "core_start_s": 0.605,
            "core_end_s": 0.605,
            "member_edit_indices": [2],
            "origins": ["source"],
        },
        {
            "start_s": 0.9,
            "end_s": 1.0,
            "padded_start_s": 0.8200000000000001,
            "padded_end_s": 1.0,
            "core_start_s": 0.908,
            "core_end_s": 0.992,
            "member_edit_indices": [3],
            "origins": ["source"],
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
