import io
import struct
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.plugins.video_games.formats.containers.p3a import read_p3a
from muteinous.plugins.video_games.formats.containers.p3a_rewriter import rewrite_p3a
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.p3a import build_p3a, xxh64

pytestmark = pytest.mark.portable


def _run(
    tmp_path: Path, archive: bytes, content: bytes = b"replacement"
) -> tuple[Path, Path, Path]:
    source = tmp_path / "source.p3a"
    source.write_bytes(archive)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(content)
    staged = tmp_path / "staged.p3a"
    rewrite_p3a(
        source, staged, {"a": replacement}, fingerprint=fingerprint_file(source)
    )
    return source, replacement, staged


@pytest.mark.parametrize("version", [1100, 1200])
@pytest.mark.parametrize("method", [0, 1, 2, 3])
def test_rewrite_compressions_versions(
    tmp_path: Path, version: int, method: int
) -> None:
    dictionary = b"raw dictionary for zstd" if method == 3 else None
    original = build_p3a(
        [("a", b"old" * 200, method), ("b", b"untouched", 0)],
        version=version,
        dictionary=dictionary,
    )
    source, replacement, staged = _run(tmp_path, original, b"new content" * 40)
    old_directory = read_p3a(io.BytesIO(original), len(original))
    old_entry = next(entry for entry in old_directory.entries if entry.name == "a")
    new_bytes = staged.read_bytes()
    if method == 3:
        dict_start = (48 if version == 1200 else 32) + 2 * (
            304 if version == 1200 else 296
        )
        dict_end = dict_start + 16 + len(dictionary or b"")
        assert original[dict_start:dict_end] == new_bytes[dict_start:dict_end]
    if method in (2, 3):
        old_frame = original[
            old_entry.offset : old_entry.offset + old_entry.compressed_size
        ]
        with staged.open("rb") as stream:
            new_directory = read_p3a(stream, staged.stat().st_size)
        new_entry = next(entry for entry in new_directory.entries if entry.name == "a")
        new_frame = new_bytes[
            new_entry.offset : new_entry.offset + new_entry.compressed_size
        ]
        assert bool(old_frame[4] & 4) == bool(new_frame[4] & 4)
    with staged.open("rb") as stream:
        result = read_p3a(stream, staged.stat().st_size)
        assert not result.problems
        assert result.version == version
        assert len(result.entries) == 2
        for entry in result.entries:
            if entry.name == "b":
                assert entry.compressed_size == 9
                assert entry.stored_hash == xxh64(b"untouched")
        # The independent test XXH64 agrees with every newly written stored hash.
        for entry in result.entries:
            stream.seek(entry.offset)
            assert xxh64(stream.read(entry.compressed_size)) == entry.stored_hash
    old = read_p3a(io.BytesIO(original), len(original))
    new = read_p3a(io.BytesIO(staged.read_bytes()), staged.stat().st_size)
    old_by_name = {entry.name: entry for entry in old.entries}
    new_by_name = {entry.name: entry for entry in new.entries}
    assert old_by_name["b"].compression == new_by_name["b"].compression
    assert old_by_name["b"].compressed_size == new_by_name["b"].compressed_size
    assert old_by_name["b"].uncompressed_size == new_by_name["b"].uncompressed_size
    assert (
        original[
            old_by_name["b"].offset : old_by_name["b"].offset
            + old_by_name["b"].compressed_size
        ]
        == staged.read_bytes()[
            new_by_name["b"].offset : new_by_name["b"].offset
            + new_by_name["b"].compressed_size
        ]
    )
    assert replacement.exists()


def test_layout_preservation_and_identical_content(tmp_path: Path) -> None:
    packed = build_p3a([("a", b"same", 0)], alignment=1)
    src, rep, staged = _run(tmp_path, packed, b"same")
    assert staged.read_bytes() == src.read_bytes()

    padded = build_p3a([("a", b"old", 0), ("b", b"more", 0)], alignment=16)
    other = tmp_path / "aligned"
    other.mkdir()
    _, _, rewritten = _run(other, padded, b"replacement content" * 4)
    with rewritten.open("rb") as stream:
        d = read_p3a(stream, rewritten.stat().st_size)
    original_dir = read_p3a(io.BytesIO(padded), len(padded))
    original_offsets = {entry.name: entry.offset for entry in original_dir.entries}
    assert all(e.offset % 16 == 0 for e in d.entries)
    assert any(e.offset != original_offsets[e.name] for e in d.entries)
    assert rewritten.stat().st_size % 16 == 0


@pytest.mark.parametrize(
    "archive,replacement_name",
    [
        (build_p3a([("a", b"x", 0), ("a", b"y", 0), ("b", b"valid", 0)]), "b"),
        (build_p3a([("a", b"x", 0)]) + b"extra", "a"),
    ],
)
def test_refuses_nonreproducible_archive(
    tmp_path: Path, archive: bytes, replacement_name: str
) -> None:
    source = tmp_path / "source"
    source.write_bytes(archive)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"new")
    staged = tmp_path / "staged"
    with pytest.raises(UnsupportedFormat):
        rewrite_p3a(
            source,
            staged,
            {replacement_name: replacement},
            fingerprint=fingerprint_file(source),
        )
    assert not staged.exists()


def test_table_and_physical_order_are_preserved(tmp_path: Path) -> None:
    archive = bytearray(build_p3a([("a", b"first", 0), ("b", b"keep", 0)]))
    table_start = 48
    first = bytes(archive[table_start : table_start + 304])
    second = bytes(archive[table_start + 304 : table_start + 608])
    archive[table_start : table_start + 304] = second
    archive[table_start + 304 : table_start + 608] = first
    source = tmp_path / "source"
    source.write_bytes(archive)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"replacement content")
    staged = tmp_path / "staged"
    rewrite_p3a(
        source, staged, {"a": replacement}, fingerprint=fingerprint_file(source)
    )

    output = staged.read_bytes()
    assert [
        output[48:304][:256].rstrip(b"\0"),
        output[352:608][:256].rstrip(b"\0"),
    ] == [
        b"b",
        b"a",
    ]
    old_directory = read_p3a(io.BytesIO(archive), len(archive))
    new_directory = read_p3a(io.BytesIO(output), len(output))
    assert [entry.name for entry in old_directory.entries] == ["a", "b"]
    new_offsets = {entry.name: entry.offset for entry in new_directory.entries}
    assert new_offsets["a"] < new_offsets["b"]
    old_b = second
    new_b = output[48:352]
    expected_b = bytearray(old_b)
    actual_b = bytearray(new_b)
    expected_b[280:288] = actual_b[280:288]
    assert expected_b == actual_b


def test_unknown_stale_and_cancelled(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.write_bytes(build_p3a([("a", b"x", 0)]))
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"y")
    staged = tmp_path / "staged"
    fp = fingerprint_file(source)
    with pytest.raises(UnsupportedFormat):
        rewrite_p3a(source, staged, {"missing": replacement}, fingerprint=fp)
    source.write_bytes(source.read_bytes() + b"x")
    with pytest.raises(StaleSourceEvidenceError):
        rewrite_p3a(source, staged, {"a": replacement}, fingerprint=fp)
    source.write_bytes(build_p3a([("a", b"x", 0)]))
    with pytest.raises(ReadCancelled):
        rewrite_p3a(
            source,
            staged,
            {"a": replacement},
            fingerprint=fingerprint_file(source),
            cancelled=lambda: True,
        )
    assert not staged.exists()


@pytest.mark.parametrize("damage", ["gap", "overlap"])
def test_rejects_bad_data_layout(tmp_path: Path, damage: str) -> None:
    raw = bytearray(build_p3a([("a", b"first", 0), ("b", b"second", 0)], alignment=8))
    first_offset = struct.unpack_from("<Q", raw, 48 + 256 + 24)[0]
    second_record = 48 + 304
    if damage == "gap":
        raw[first_offset + 5] = 0x7F
    else:
        struct.pack_into("<Q", raw, second_record + 256 + 24, first_offset)
    source = tmp_path / "source"
    source.write_bytes(raw)
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"x")
    staged = tmp_path / "staged"
    with pytest.raises(UnsupportedFormat):
        rewrite_p3a(
            source, staged, {"a": replacement}, fingerprint=fingerprint_file(source)
        )
    assert not staged.exists()


def test_corrupted_unchanged_entry_fails_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.containers.p3a_rewriter as writer

    source = tmp_path / "source"
    source.write_bytes(build_p3a([("a", b"replace", 0), ("b", b"keep me", 0)]))
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"new")
    staged = tmp_path / "staged"
    original_copy = writer._copy

    def damaged(
        src: BinaryIO,
        out: BinaryIO,
        offset: int,
        size: int,
        cancelled: Callable[[], bool] | None,
    ) -> None:
        original_copy(src, out, offset, size, cancelled)
        if size:
            here = out.tell()
            out.seek(here - 1)
            out.write(b"!")
            out.seek(here)

    monkeypatch.setattr(writer, "_copy", damaged)
    with pytest.raises(MalformedFormat):
        writer.rewrite_p3a(
            source, staged, {"a": replacement}, fingerprint=fingerprint_file(source)
        )
    assert not staged.exists()


def test_corrupted_replacement_fails_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.containers.p3a_rewriter as writer

    source = tmp_path / "source"
    source.write_bytes(build_p3a([("a", b"replace", 0)]))
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"new")
    staged = tmp_path / "staged"
    original_write = writer._write_replacement

    def damaged(out: BinaryIO, data: bytes) -> None:
        original_write(out, bytes([data[0] ^ 1]) + data[1:])

    monkeypatch.setattr(writer, "_write_replacement", damaged)
    with pytest.raises(MalformedFormat):
        writer.rewrite_p3a(
            source, staged, {"a": replacement}, fingerprint=fingerprint_file(source)
        )
    assert not staged.exists()


def test_unchanged_entry_verification_reads_in_chunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.containers.p3a_rewriter as writer

    source = tmp_path / "source"
    source.write_bytes(
        build_p3a([("changed", b"before", 0), ("kept", bytes(range(256)) * 32, 0)])
    )
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"after")
    staged = tmp_path / "staged"
    original_read_at = writer._read_at
    requested = 0

    def tracked_read_at(stream: BinaryIO, offset: int, size: int) -> bytes:
        nonlocal requested
        requested += size
        return original_read_at(stream, offset, size)

    monkeypatch.setattr(writer, "_read_at", tracked_read_at)
    writer.rewrite_p3a(
        source,
        staged,
        {"changed": replacement},
        fingerprint=fingerprint_file(source),
    )
    assert requested <= 4 * source.stat().st_size
