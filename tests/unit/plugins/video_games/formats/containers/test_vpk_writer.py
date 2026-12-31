"""Contract tests for VPK extraction and rewriting."""

import hashlib
import struct
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers import vpk_writer
from muteinous.plugins.video_games.formats.containers.vpk_writer import (
    VPKStagedFile,
    extract_entry,
    read_layout,
    target_volume,
    write_vpk,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.vpk import build_vpk, build_vpk_set

pytestmark = pytest.mark.portable


def _source(
    tmp_path: Path, *, version: int = 1, preload: int = 0, chunked: bool = False
) -> tuple[Path, Path | None, dict[int, Path]]:
    directory, chunk = build_vpk(
        "folder/name.wav",
        b"original content",
        version=version,
        preload_size=preload,
        chunked=chunked,
    )
    path = tmp_path / "sample_dir.vpk"
    path.write_bytes(directory)
    volume = None
    volumes = {}
    if chunk is not None:
        volume = tmp_path / "sample_000.vpk"
        volume.write_bytes(chunk)
        volumes[0] = volume
    return path, volume, volumes


def test_layout_extract_and_target_volume(tmp_path: Path) -> None:
    path, volume, _ = _source(tmp_path, preload=3, chunked=True)
    layout = read_layout(path)
    assert target_volume(layout, "folder/name.wav") == 0
    output = tmp_path / "extracted"
    extract_entry(path, layout, "folder/name.wav", output, volume=volume)
    assert output.read_bytes() == b"original content"


def test_extract_crc_damage_removes_partial_file(tmp_path: Path) -> None:
    path, _, _ = _source(tmp_path)
    layout = read_layout(path)
    raw = bytearray(path.read_bytes())
    raw[-1] ^= 1
    path.write_bytes(raw)
    output = tmp_path / "out"
    with pytest.raises(MalformedFormat):
        extract_entry(path, layout, "folder/name.wav", output, volume=None)
    assert not output.exists()


def test_write_rejects_missing_target_without_staging(tmp_path: Path) -> None:
    path, _, volumes = _source(tmp_path)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"new")
    staging = tmp_path / "stage"
    staging.mkdir()
    with pytest.raises(UnsupportedFormat):
        write_vpk(
            path,
            volumes,
            {"missing": replacement},
            staging,
            fingerprints={None: fingerprint_file(path)},
        )
    assert list(staging.iterdir()) == []


def test_v1_replacement_preserves_other_entry_and_reopens(tmp_path: Path) -> None:
    raw, chunks = build_vpk_set(
        [
            ("dir/first.bin", b"first-data", 0, None),
            ("dir/second.bin", b"second-data", 0, None),
        ],
        version=1,
        pad=2,
    )
    directory = tmp_path / "source.vpk"
    directory.write_bytes(raw)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"longer-first-data")
    stage = tmp_path / "stage"
    stage.mkdir()
    staged = write_vpk(
        directory,
        {},
        {"dir/first.bin": replacement},
        stage,
        fingerprints={None: fingerprint_file(directory)},
    )
    assert len(staged) == 1
    layout = read_layout(staged[0].path)
    output = tmp_path / "entry"
    extract_entry(staged[0].path, layout, "dir/first.bin", output, volume=None)
    assert output.read_bytes() == replacement.read_bytes()
    output.unlink()
    extract_entry(staged[0].path, layout, "dir/second.bin", output, volume=None)
    assert output.read_bytes() == b"second-data"


def test_v2_checksums_are_rebuilt(tmp_path: Path) -> None:
    raw, chunks = build_vpk_set([("a.bin", b"abcdefgh", 0, None)], piece=4)
    directory = tmp_path / "source.vpk"
    directory.write_bytes(raw)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"abcdefghijkl")
    stage = tmp_path / "stage"
    stage.mkdir()
    result = write_vpk(
        directory,
        {},
        {"a.bin": replacement},
        stage,
        fingerprints={None: fingerprint_file(directory)},
    )
    assert result
    layout = read_layout(result[0].path)
    assert len(layout.checksums) == 3
    output = tmp_path / "entry"
    extract_entry(result[0].path, layout, "a.bin", output, volume=None)
    assert output.read_bytes() == replacement.read_bytes()


def test_staged_verification_catches_unchanged_data_damage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw, _ = build_vpk_set(
        [("a.bin", b"aaaa", 0, None), ("b.bin", b"bbbb", 0, None)],
        version=1,
        pad=2,
    )
    directory = tmp_path / "source.vpk"
    directory.write_bytes(raw)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"new-a")
    staging = tmp_path / "stage"
    staging.mkdir()
    original = vpk_writer._write_section

    def damaged(
        source: BinaryIO,
        base: int,
        length: int,
        splices: list[tuple[int, int, Path, int, int]],
        output: BinaryIO,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        original(source, base, length, splices, output, cancelled)
        output.flush()
        output.seek(-1, 2)
        byte = output.read(1)
        output.seek(-1, 2)
        output.write(bytes([byte[0] ^ 1]))

    monkeypatch.setattr(vpk_writer, "_write_section", damaged)
    with pytest.raises(MalformedFormat):
        write_vpk(
            directory,
            {},
            {"a.bin": replacement},
            staging,
            fingerprints={None: fingerprint_file(directory)},
        )
    assert list(staging.iterdir()) == []


def _rewrite(
    directory: Path,
    volumes: dict[int, Path],
    replacements: dict[str, Path],
    staging: Path,
) -> tuple[VPKStagedFile, ...]:
    fingerprints: dict[int | None, SourceFingerprint] = {
        None: fingerprint_file(directory)
    }
    fingerprints.update({key: fingerprint_file(path) for key, path in volumes.items()})
    return write_vpk(
        directory, volumes, replacements, staging, fingerprints=fingerprints
    )


def _assert_unchanged_entries(
    original_directory: Path,
    original_volumes: dict[int, Path],
    staged_directory: Path,
    staged_volumes: dict[int, Path],
    changed: set[str],
    tmp_path: Path,
) -> None:
    original = read_layout(original_directory)
    staged = read_layout(staged_directory)
    assert {entry.name for entry in original.entries} == {
        entry.name for entry in staged.entries
    }
    for index, entry in enumerate(original.entries):
        if entry.name in changed:
            continue
        before = tmp_path / f"before-{index}"
        after = tmp_path / f"after-{index}"
        original_volume = (
            original_volumes.get(entry.archive_index)
            if entry.archive_index != 0x7FFF
            else None
        )
        staged_volume = (
            staged_volumes.get(
                entry.archive_index, original_volumes.get(entry.archive_index)
            )
            if entry.archive_index != 0x7FFF
            else None
        )
        extract_entry(
            original_directory, original, entry.name, before, volume=original_volume
        )
        extract_entry(staged_directory, staged, entry.name, after, volume=staged_volume)
        assert after.read_bytes() == before.read_bytes()


@pytest.mark.parametrize("replacement_bytes", [b"x", b"replacement that is longer"])
def test_v1_embedded_rewrite_shifts_later_entry_and_preserves_padding(
    tmp_path: Path, replacement_bytes: bytes
) -> None:
    raw, _ = build_vpk_set(
        [("a.bin", b"aaaa", 0, None), ("b.bin", b"bbbb", 0, None)],
        version=1,
        pad=3,
    )
    source = tmp_path / "origin.vpk"
    source.write_bytes(raw)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(replacement_bytes)
    stage = tmp_path / "stage"
    stage.mkdir()
    result = _rewrite(source, {}, {"a.bin": replacement}, stage)
    assert len(result) == 1
    output = result[0].path.read_bytes()
    old = read_layout(source)
    new = read_layout(result[0].path)
    first, second = old.records
    new_first, new_second = new.records
    data_start = len(new.header) + len(new.tree)
    delta = len(replacement_bytes) - first.data_size
    assert new_first.offset == first.offset
    assert new_second.offset == second.offset + delta
    assert output[data_start:] == replacement_bytes + b"PPPbbbbPPP"
    _assert_unchanged_entries(source, {}, result[0].path, {}, {"a.bin"}, tmp_path)


def test_v2_chunk_change_returns_only_changed_chunk_and_directory(
    tmp_path: Path,
) -> None:
    raw, chunks = build_vpk_set(
        [
            ("one.bin", b"first", 0, 2),
            ("two.bin", b"second", 0, 7),
        ],
        version=2,
    )
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(raw)
    volumes = {}
    for key, data in chunks.items():
        path = tmp_path / f"origin-{key}.vpk"
        path.write_bytes(data)
        volumes[key] = path
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"first has grown")
    stage = tmp_path / "stage"
    stage.mkdir()
    result = _rewrite(directory, volumes, {"one.bin": replacement}, stage)
    assert {item.volume for item in result} == {None, 2}
    assert {item.path.name for item in result} == {"dir.vpk", "002.vpk"}
    staged_volumes = {
        item.volume: item.path for item in result if item.volume is not None
    }
    staged_layout = read_layout(stage / "dir.vpk")
    records = {record.name: record for record in staged_layout.records}
    assert records["two.bin"].offset == 0
    assert records["one.bin"].data_size == len(replacement.read_bytes())
    assert staged_layout.checksums == ()
    _assert_unchanged_entries(
        directory, volumes, stage / "dir.vpk", staged_volumes, {"one.bin"}, tmp_path
    )


def test_preload_chunk_and_preload_only_replacements(tmp_path: Path) -> None:
    raw, chunks = build_vpk_set(
        [("chunk.bin", b"PREold-data", 3, 0), ("only.bin", b"same", 4, None)],
        version=2,
    )
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(raw)
    volume = tmp_path / "origin-0.vpk"
    volume.write_bytes(chunks[0])
    stage = tmp_path / "stage"
    stage.mkdir()
    replacement = tmp_path / "chunk-new"
    replacement.write_bytes(b"NEWlonger-data")
    only = tmp_path / "only-new"
    only.write_bytes(b"diff")
    result = _rewrite(
        directory, {0: volume}, {"chunk.bin": replacement, "only.bin": only}, stage
    )
    assert {item.volume for item in result} == {None, 0}
    layout = read_layout(stage / "dir.vpk")
    for name, expected in (
        ("chunk.bin", replacement.read_bytes()),
        ("only.bin", only.read_bytes()),
    ):
        output = tmp_path / name
        extract_entry(stage / "dir.vpk", layout, name, output, volume=stage / "000.vpk")
        assert output.read_bytes() == expected

    bad = tmp_path / "only-bad"
    bad.write_bytes(b"different")
    rejected = tmp_path / "reject"
    rejected.mkdir()
    with pytest.raises(UnsupportedFormat):
        _rewrite(directory, {0: volume}, {"only.bin": bad}, rejected)
    assert list(rejected.iterdir()) == []


def test_numbered_chunk_preload_only_entry_can_be_rewritten(tmp_path: Path) -> None:
    original_content = b"preload-only"
    raw, chunks = build_vpk_set(
        [("preload.bin", original_content, len(original_content), 7)],
        version=1,
    )
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(raw)
    chunk = tmp_path / "origin-7.vpk"
    chunk.write_bytes(chunks[7])
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"changed-data")
    staging = tmp_path / "stage"
    staging.mkdir()

    result = _rewrite(directory, {7: chunk}, {"preload.bin": replacement}, staging)

    assert len(result) == 1
    layout = read_layout(result[0].path)
    assert layout.records[0].archive_index == 7
    assert layout.records[0].data_size == 0
    output = tmp_path / "entry"
    extract_entry(result[0].path, layout, "preload.bin", output, volume=None)
    assert output.read_bytes() == replacement.read_bytes()


@pytest.mark.parametrize(
    "new_data", [b"abcdefghijklmnopqrstuvw", b"abc", b"ABCDEFGHIJKLMNOP"]
)
def test_v2_piece_checksums_and_hashes_are_rebuilt(
    tmp_path: Path, new_data: bytes
) -> None:
    raw, _ = build_vpk_set([("a.bin", b"abcdefghijklmnop", 0, None)], piece=8)
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(raw)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(new_data)
    stage = tmp_path / "stage"
    stage.mkdir()
    result = _rewrite(directory, {}, {"a.bin": replacement}, stage)
    rewritten = result[0].path.read_bytes()
    layout = read_layout(result[0].path)
    embedded_start = len(layout.header) + len(layout.tree)
    checks_start = embedded_start + layout.embedded
    assert layout.checksums
    for check in layout.checksums:
        section = rewritten[
            embedded_start + check.offset : embedded_start + check.offset + check.count
        ]
        assert hashlib.md5(section).digest() == check.digest
    assert [check.count for check in layout.checksums] == [
        min(8, len(new_data) - offset) for offset in range(0, len(new_data), 8)
    ]
    assert rewritten[-48:-32] == hashlib.md5(layout.tree).digest()
    checksum_size = struct.unpack_from("<I", rewritten, 16)[0]
    checksum_blob = rewritten[checks_start : checks_start + checksum_size]
    assert rewritten[-32:-16] == hashlib.md5(checksum_blob).digest()
    assert rewritten[-16:] == hashlib.md5(rewritten[:-16]).digest()


def test_identical_replacement_returns_empty_and_leaves_staging_empty(
    tmp_path: Path,
) -> None:
    content = b"unchanged bytes"
    raw, _ = build_vpk_set([("same.bin", content, 0, None)])
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(raw)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(content)
    staging = tmp_path / "stage"
    staging.mkdir()

    result = _rewrite(directory, {}, {"same.bin": replacement}, staging)

    assert result == ()
    assert list(staging.iterdir()) == []


def test_directory_backslash_spaces_and_unicode_name_round_trip(tmp_path: Path) -> None:
    name = "dir\\ with spaces/雪.dat"
    raw, _ = build_vpk_set([(name, b"original", 0, None)])
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(raw)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"rewritten")
    stage = tmp_path / "stage"
    stage.mkdir()
    result = _rewrite(directory, {}, {name: replacement}, stage)
    assert read_layout(result[0].path).entries[0].name == name


def _single_target_fixture(
    tmp_path: Path, *, version: int = 1, chunked: bool = False
) -> tuple[Path, dict[int, Path], Path]:
    raw, chunks = build_vpk_set(
        [("target.bin", b"abcdefgh", 0, 0 if chunked else None)], version=version
    )
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(raw)
    volumes = {}
    for key, data in chunks.items():
        path = tmp_path / f"origin-{key}.vpk"
        path.write_bytes(data)
        volumes[key] = path
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"longer replacement")
    return directory, volumes, replacement


@pytest.mark.parametrize(
    "reason", ["signature", "checksum", "version", "shared", "case"]
)
def test_rewrite_refusals_leave_staging_empty(tmp_path: Path, reason: str) -> None:
    if reason == "shared":
        raw, chunks = build_vpk_set(
            [("target.bin", b"aaaa", 0, None), ("other.bin", b"bbbb", 0, None)]
        )
        mutable = bytearray(raw)
        layout_path = tmp_path / "origin.vpk"
        layout_path.write_bytes(raw)
        records = read_layout(layout_path).records
        struct.pack_into("<I", mutable, 28 + records[1].position + 8, records[0].offset)
        raw = bytes(mutable)
    elif reason == "case":
        raw, chunks = build_vpk_set(
            [("Target.bin", b"aaaa", 0, None), ("target.bin", b"bbbb", 0, None)]
        )
    elif reason == "version":
        raw, chunks = build_vpk_set([("target.bin", b"abcdefgh", 0, None)], version=1)
        raw = raw[:4] + struct.pack("<I", 3) + raw[8:]
    else:
        raw, chunks = build_vpk_set([("target.bin", b"abcdefgh", 0, None)], piece=4)
        mutable = bytearray(raw)
        if reason == "signature":
            struct.pack_into("<I", mutable, 24, 1)
            mutable.extend(b"S")
        else:
            mutable[-64] ^= 1
        raw = bytes(mutable)
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(raw)
    volumes = {}
    for key, data in chunks.items():
        path = tmp_path / f"origin-{key}.vpk"
        path.write_bytes(data)
        volumes[key] = path
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"longer replacement")
    staging = tmp_path / "stage"
    staging.mkdir()
    expected = UnsupportedFormat
    with pytest.raises(expected):
        _rewrite(directory, volumes, {"target.bin": replacement}, staging)
    assert list(staging.iterdir()) == []


def test_checksum_records_that_do_not_tile_reject_length_change(tmp_path: Path) -> None:
    raw, _ = build_vpk_set([("target.bin", b"abcdefgh", 0, None)], piece=4)
    mutable = bytearray(raw)
    tree_size = struct.unpack_from("<I", mutable, 8)[0]
    embedded_size = struct.unpack_from("<I", mutable, 12)[0]
    checksum_start = 28 + tree_size + embedded_size
    # Alter the second range while keeping its digest valid and refresh v2 hashes.
    struct.pack_into("<I", mutable, checksum_start + 28 + 4, 5)
    struct.pack_into("<I", mutable, checksum_start + 28 + 8, 3)
    section_start = 28 + tree_size
    mutable[checksum_start + 28 + 12 : checksum_start + 56] = hashlib.md5(
        mutable[section_start + 5 : section_start + 8]
    ).digest()
    checksum_size = struct.unpack_from("<I", mutable, 16)[0]
    tree = bytes(mutable[28 : 28 + tree_size])
    checksum_blob = bytes(mutable[checksum_start : checksum_start + checksum_size])
    mutable[-48:-32] = hashlib.md5(tree).digest()
    mutable[-32:-16] = hashlib.md5(checksum_blob).digest()
    mutable[-16:] = hashlib.md5(mutable[:-16]).digest()
    directory = tmp_path / "origin.vpk"
    directory.write_bytes(mutable)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"longer replacement")
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(UnsupportedFormat):
        _rewrite(directory, {}, {"target.bin": replacement}, stage)
    assert list(stage.iterdir()) == []


@pytest.mark.parametrize("stale", ["directory", "chunk"])
def test_stale_source_fingerprint_rejects_and_cleans_staging(
    tmp_path: Path, stale: str
) -> None:
    directory, volumes, replacement = _single_target_fixture(
        tmp_path, version=2, chunked=True
    )
    fingerprints = {None: fingerprint_file(directory), 0: fingerprint_file(volumes[0])}
    if stale == "directory":
        fingerprints[None] = fingerprint_file(volumes[0])
    else:
        fingerprints[0] = fingerprint_file(directory)
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(StaleSourceEvidenceError):
        write_vpk(
            directory,
            volumes,
            {"target.bin": replacement},
            stage,
            fingerprints=fingerprints,
        )
    assert list(stage.iterdir()) == []


def test_cancellation_rejects_and_cleans_staging(tmp_path: Path) -> None:
    directory, volumes, replacement = _single_target_fixture(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ReadCancelled):
        write_vpk(
            directory,
            volumes,
            {"target.bin": replacement},
            stage,
            fingerprints={None: fingerprint_file(directory)},
            cancelled=lambda: True,
        )
    assert list(stage.iterdir()) == []
