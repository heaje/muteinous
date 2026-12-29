import io
import struct

import pytest

from muteinous.plugins.video_games.formats.containers.fbq import (
    copy_entry,
    matches_head,
    read_fbq,
    read_head,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.fbq import build_fbq


@pytest.mark.parametrize(("version", "flag"), [(2, 0), (2, 1), (3, 0), (3, 1), (3, 2)])
def test_fbq_round_trip(version: int, flag: int) -> None:
    content = b"synthetic payload" * 8
    archive = build_fbq([("voice", content, flag)], version=version)
    stream = io.BytesIO(archive)
    directory = read_fbq(stream, len(archive))
    entry = directory.entries[0]
    assert (
        read_head(stream, directory, entry, 5, max_compressed_bytes=10000)
        == content[:5]
    )
    output = bytearray()
    copy_entry(stream, directory, entry, output.extend, max_compressed_bytes=10000)
    assert output == content


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"\x02abc", b"abc"),
        (b"\x00a\x20\x00", b"aaaa"),
        (b"\x00a\xe0\x01\x00", b"a" * 11),
    ],
)
def test_lzf_back_references(raw: bytes, expected: bytes) -> None:
    from muteinous.plugins.video_games.formats.containers.fbq import _decode_lzf

    assert _decode_lzf(raw, len(expected), None) == expected


def test_lzf_malformed_and_cancelled() -> None:
    from muteinous.plugins.video_games.formats.containers.fbq import _decode_lzf

    with pytest.raises(MalformedFormat):
        _decode_lzf(b"\xe0\x00a", 8, None)
    with pytest.raises(ReadCancelled):
        _decode_lzf(b"\x00x", 1, lambda: True)


def test_lzf_copy_rejects_trailing_compressed_input() -> None:
    archive = bytearray(build_fbq([("x", b"x", 0)], version=2))
    stored_size_offset = 12 + len(b"x") + 1 + 4 + 1 + 4
    struct.pack_into("<I", archive, stored_size_offset, 3)
    archive.append(0)
    stream = io.BytesIO(archive)
    directory = read_fbq(stream, len(archive))
    with pytest.raises(MalformedFormat):
        copy_entry(
            stream,
            directory,
            directory.entries[0],
            lambda _block: None,
            max_compressed_bytes=100,
        )


def test_fbq_structural_and_entry_scoped_errors() -> None:
    archive = build_fbq([("ok", b"good", 1)])
    for broken in (archive[:-1], archive + b"x"):
        with pytest.raises(MalformedFormat):
            read_fbq(io.BytesIO(broken), len(broken))
    bad_version = bytearray(archive)
    struct.pack_into("<I", bad_version, 0, 9)
    with pytest.raises(UnsupportedFormat):
        read_fbq(io.BytesIO(bad_version), len(bad_version))
    bad_flag = bytearray(build_fbq([("bad", b"x", 1)]))
    bad_flag[12 + len(b"bad") + 1 + 4] = 9
    directory = read_fbq(io.BytesIO(bad_flag), len(bad_flag))
    assert not directory.entries
    assert isinstance(directory.problems[0][1], UnsupportedFormat)
    bad_names = build_fbq([("../bad", b"x", 1), ("ok", b"y", 1)])
    directory = read_fbq(io.BytesIO(bad_names), len(bad_names))
    assert [entry.name for entry in directory.entries] == ["ok"]
    assert isinstance(directory.problems[0][1], MalformedFormat)


def test_fbq_recognition() -> None:
    archive = build_fbq([("audio.wav", b"abc", 1)])
    assert matches_head(archive[:64])
    assert not matches_head(archive[:13])
    assert not matches_head(struct.pack("<III", 3, 0, 0) + b"\0\0")
