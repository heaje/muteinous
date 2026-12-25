from __future__ import annotations

import io
import struct
import zipfile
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


def _entry_bytes(
    data: bytes | bytearray, entry: reader.ZipEntry, count: int = -1
) -> bytes:
    with entry.archive.open_entry(entry.info, io.BytesIO(data), None) as opened:
        return opened.read(count)


def test_stdlib_reads_stored_and_deflated_entries() -> None:
    data = _archive([("stored.bin", b"stored"), ("deflated.bin", b"deflated" * 100)])
    directory = _directory(data)
    assert [entry.name for entry in directory.entries] == ["stored.bin", "deflated.bin"]
    assert [_entry_bytes(data, entry, 9) for entry in directory.entries] == [
        b"stored",
        b"deflatedd",
    ]


def test_encryption_methods_duplicates_and_unsafe_names_are_refused() -> None:
    data = bytearray(
        _archive(
            [
                ("good", b"x"),
                ("encrypted.wav", b"y"),
                ("patched.wav", b"z"),
                ("method.wav", b"q"),
            ]
        )
    )
    central = data.find(b"PK\x01\x02")
    encrypted = data.find(b"encrypted.wav", central) - 46
    struct.pack_into("<H", data, encrypted + 8, 0x41)
    patched = data.find(b"patched.wav", encrypted + 1) - 46
    struct.pack_into("<H", data, patched + 8, 0x20)
    method = data.find(b"method.wav", patched + 1) - 46
    struct.pack_into("<H", data, method + 10, 99)
    directory = _directory(bytes(data))
    assert [entry.name for entry in directory.entries] == ["good"]
    assert len(directory.problems) == 3
    assert all(isinstance(item.error, UnsupportedFormat) for item in directory.problems)
    duplicate = _directory(_archive([("same", b"a"), ("same", b"b")]))
    assert not duplicate.entries
    assert len(duplicate.problems) == 1
    unsafe = _directory(_archive([("../escape.wav", b"x")]))
    assert isinstance(unsafe.problems[0].error, MalformedFormat)


def test_entry_head_errors_are_isolated_and_cancelled() -> None:
    data = bytearray(_archive([("good", b"good"), ("bad", b"bad")]))
    second = data.find(b"PK\x03\x04", data.find(b"PK\x03\x04") + 4)
    data[second] ^= 1
    directory = _directory(bytes(data))
    assert [entry.name for entry in directory.entries] == ["good", "bad"]
    with pytest.raises(MalformedFormat):
        _entry_bytes(data, directory.entries[1], 20)
    with pytest.raises(ReadCancelled):
        reader.read_directory(
            io.BytesIO(bytes(data)), len(data), cancelled=lambda: True
        )


def test_zipfile_tolerance_and_per_entry_overlap() -> None:
    data = bytearray(_archive([("deflate", b"hello" * 20)]))
    info = zipfile.ZipFile(io.BytesIO(data)).infolist()[0]
    data_position = info.header_offset + 30 + len(info.filename)
    data[data_position + info.compress_size : data_position + info.compress_size] = (
        b"TAIL"
    )
    struct.pack_into("<I", data, info.header_offset + 18, info.compress_size + 4)
    central = data.find(b"PK\x01\x02")
    struct.pack_into("<I", data, central + 20, info.compress_size + 4)
    eocd = data.find(b"PK\x05\x06")
    old_offset = struct.unpack_from("<I", data, eocd + 16)[0]
    struct.pack_into("<I", data, eocd + 16, old_offset + 4)
    directory = _directory(bytes(data))
    assert _entry_bytes(data, directory.entries[0]) == b"hello" * 20

    stored = bytearray(_archive([("stored", b"hello")]))
    central = stored.find(b"PK\x01\x02")
    struct.pack_into("<I", stored, central + 24, 6)
    stored_directory = _directory(bytes(stored))
    assert _entry_bytes(stored, stored_directory.entries[0]) == b"hello"

    overlap = bytearray(_archive([("bad", b"a" * 30), ("good", b"good")]))
    first = zipfile.ZipFile(io.BytesIO(overlap)).infolist()[0]
    central = overlap.find(b"PK\x01\x02")
    struct.pack_into("<I", overlap, first.header_offset + 18, first.compress_size + 1)
    struct.pack_into("<I", overlap, central + 20, first.compress_size + 1)
    entries = _directory(bytes(overlap)).entries
    with pytest.raises(MalformedFormat):
        _entry_bytes(overlap, entries[0], 1)
    assert _entry_bytes(overlap, entries[1], 4) == b"good"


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


def test_shuffled_listing_reads_blocks_linearly() -> None:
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
            chunk = super().read(size)
            self.bytes_read += len(chunk)
            return chunk

    source = CountingSource(data)
    digests = tuple(
        blake3(data[offset : offset + CONTAINER_BLOCK_SIZE], max_threads=1).digest()
        for offset in range(0, len(data), CONTAINER_BLOCK_SIZE)
    )
    view = VerifiedSlice(source, 0, len(data), digests, len(data))
    zip_fmt = next(fmt for fmt in audio_formats() if fmt.id == "zip")
    assert zip_fmt.sounds is not None
    listing = zip_fmt.sounds(cast(BinaryIO, view), len(data))
    assert source.bytes_read <= 4 * len(data)
    assert [sound.key for sound in listing.sounds] == names
