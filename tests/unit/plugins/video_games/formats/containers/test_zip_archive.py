from __future__ import annotations

import io
import struct
import zipfile
import zlib
from typing import BinaryIO, cast

import pytest
from blake3 import blake3

from muteinous.plugins.video_games.formats.audio.containers import (
    CONTAINER_BLOCK_SIZE,
    VerifiedSlice,
)
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.containers import zip_archive as reader
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


def _archive(items: list[tuple[str, bytes]]) -> bytes:
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in items:
            archive.writestr(name, data)
    return target.getvalue()


def _directory(data: bytes) -> reader.ZipDirectory:
    return reader.read_directory(io.BytesIO(data), len(data))


def test_stored_and_deflated_round_trip() -> None:
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("stored.bin", b"stored", compress_type=zipfile.ZIP_STORED)
        archive.writestr(
            "nested/identity.dat", b"deflated" * 100, compress_type=zipfile.ZIP_DEFLATED
        )
    data = target.getvalue()
    directory = _directory(data)
    assert [item.name for item in directory.entries] == [
        "stored.bin",
        "nested/identity.dat",
    ]
    for entry, expected in zip(directory.entries, (b"stored", b"deflated" * 100)):
        stream = io.BytesIO(data)
        chunks = list(reader.iter_entry(stream, entry))
        assert b"".join(chunks) == expected
    assert (
        reader.read_entry_head(io.BytesIO(data), directory.entries[1], 8) == b"deflated"
    )


def test_per_entry_encryption_method_names_and_duplicates() -> None:
    data = bytearray(_archive([("good", b"x"), ("encrypted", b"y"), ("method", b"z")]))
    directory = _directory(bytes(data))
    for entry in directory.entries:
        if entry.name == "method":
            struct.pack_into("<H", data, entry.offset + 8, 99)
    central_start = data.find(b"PK\x01\x02")
    encrypted_central = data.find(b"encrypted", central_start) - 46
    struct.pack_into("<H", data, encrypted_central + 8, 1)
    method_central = data.find(b"method", central_start) - 46
    struct.pack_into("<H", data, method_central + 10, 99)
    got = _directory(bytes(data))
    assert [entry.name for entry in got.entries] == ["good"]
    assert any(isinstance(problem.error, UnsupportedFormat) for problem in got.problems)
    duplicate = _directory(_archive([("same", b"a"), ("same", b"b")]))
    assert not duplicate.entries
    assert len(duplicate.problems) == 1


def test_duplicate_identity_is_removed_when_other_copy_is_unsupported() -> None:
    data = bytearray(_archive([("same", b"usable"), ("same", b"unsupported")]))
    first_central = data.find(b"PK\x01\x02")
    second_central = data.find(b"PK\x01\x02", first_central + 1)
    struct.pack_into("<H", data, second_central + 10, 99)
    result = _directory(bytes(data))
    assert not result.entries
    assert len(result.problems) == 1
    assert result.problems[0].name == "same"
    assert isinstance(result.problems[0].error, MalformedFormat)


def test_invalid_local_encoding_and_negative_header_offset_are_entry_problems() -> None:
    data = bytearray(_archive([("bad", b"x"), ("offset", b"y")]))
    first = data.find(b"PK\x03\x04")
    struct.pack_into("<H", data, first + 6, 0x800)
    data[first + 30] = 0xFF
    central = data.find(b"PK\x01\x02")
    struct.pack_into("<H", data, central + 8, 0x800)
    central2 = data.find(b"PK\x01\x02", central + 1)
    struct.pack_into("<I", data, central2 + 42, 0xFFFFFFFF)
    result = _directory(bytes(data))
    assert not result.entries
    assert len(result.problems) == 2
    assert all(
        isinstance(problem.error, MalformedFormat) for problem in result.problems
    )


def test_head_keeps_deflate_input_across_bounded_output_reads() -> None:
    expected = b"abcdef0123456789" * 1000
    data = _archive([("large", expected)])
    entry = _directory(data).entries[0]
    assert reader.read_entry_head(io.BytesIO(data), entry, 9000) == expected[:9000]


@pytest.mark.parametrize("name", ["../x", "/x", "C:/x", "bad\x01name", "x" * 1025])
def test_unsafe_names_are_entry_problems(name: str) -> None:
    result = _directory(_archive([(name, b"data")]))
    assert not result.entries
    assert isinstance(result.problems[0].error, MalformedFormat)


def test_directory_limits_and_archive_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _archive([("one", b"a")])
    monkeypatch.setattr(reader, "MAX_DIRECTORY_BYTES", 1)
    with pytest.raises(UnsupportedFormat):
        _directory(data)
    monkeypatch.setattr(reader, "MAX_DIRECTORY_BYTES", 32 * 1024 * 1024)
    monkeypatch.setattr(reader, "MAX_ENTRIES", 0)
    with pytest.raises(UnsupportedFormat):
        _directory(data)
    with pytest.raises(MalformedFormat):
        _directory(b"not zip")
    with pytest.raises(MalformedFormat):
        _directory(data[:-8])


@pytest.mark.parametrize(
    ("data", "entry_count"),
    [(b"PK\x05\x06" + b"\0" * 18, 0), (_archive([("x", b"a")]), 1)],
    ids=["empty", "tiny"],
)
def test_small_archive_through_verified_slice(data: bytes, entry_count: int) -> None:
    digests = tuple(
        blake3(data[offset : offset + CONTAINER_BLOCK_SIZE], max_threads=1).digest()
        for offset in range(0, len(data), CONTAINER_BLOCK_SIZE)
    )
    view = VerifiedSlice(io.BytesIO(data), 0, len(data), digests, len(data))
    assert (
        len(reader.read_directory(cast(BinaryIO, view), len(data)).entries)
        == entry_count
    )


def test_shuffled_zip_listing_reads_blocks_linearly() -> None:
    target = io.BytesIO()
    names = [f"entry-{index:03}.wav" for index in range(36)]
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in names:
            archive.writestr(name, b"x" * 6000)
        archive.filelist[:] = [
            archive.filelist[block * 9 + lane]
            for lane in range(9)
            for block in range(4)
        ]
    data = target.getvalue()

    class CountingSource(io.BytesIO):
        bytes_read = 0

        def read(self, size: int | None = -1) -> bytes:
            data = super().read(size)
            self.bytes_read += len(data)
            return data

    source = CountingSource(data)
    digests = tuple(
        blake3(data[offset : offset + CONTAINER_BLOCK_SIZE], max_threads=1).digest()
        for offset in range(0, len(data), CONTAINER_BLOCK_SIZE)
    )
    view = VerifiedSlice(source, 0, len(data), digests, len(data))
    zip_fmt = next(fmt for fmt in audio_formats() if fmt.id == "zip")
    assert zip_fmt.sounds is not None
    listing = zip_fmt.sounds(cast(BinaryIO, view), len(data))

    assert source.bytes_read <= 4 * len(data), (
        f"read {source.bytes_read} underlying bytes for {len(data)} archive bytes"
    )
    assert [sound.key for sound in listing.sounds] == names


def test_crc_overlong_and_overlapping_records() -> None:
    data = bytearray(_archive([("a", b"payload")]))
    entry = _directory(bytes(data)).entries[0]
    data[entry.offset + entry.data_offset] ^= 1
    with pytest.raises(MalformedFormat):
        list(reader.iter_entry(io.BytesIO(data), entry))
    pristine = bytearray(_archive([("a", b"payload")]))
    central = pristine.find(b"PK\x01\x02")
    pristine[central + 16] ^= 1
    intact_entry = _directory(bytes(pristine)).entries[0]
    with pytest.raises(MalformedFormat):
        list(reader.iter_entry(io.BytesIO(pristine), intact_entry))
    overlong = reader.ZipEntry("x", 0, 1, 0, 1, 0, 0, zlib.crc32(b"x"))
    with pytest.raises(MalformedFormat):
        list(reader.iter_entry(io.BytesIO(b"x"), overlong))
    overlap = bytearray(_archive([("a", b"first" * 20), ("b", b"second")]))
    first, second = _directory(bytes(overlap)).entries
    central = overlap.find(b"PK\x01\x02")
    struct.pack_into(
        "<I",
        overlap,
        central + 20,
        second.offset - first.offset - first.data_offset + 1,
    )
    with pytest.raises(MalformedFormat):
        _directory(bytes(overlap))


def test_cancellation() -> None:
    with pytest.raises(ReadCancelled):
        _directory(_archive([("a", b"x")])) if False else reader.read_directory(
            io.BytesIO(_archive([("a", b"x")])), 100, cancelled=lambda: True
        )
