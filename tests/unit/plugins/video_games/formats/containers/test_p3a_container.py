import io
import struct

import pytest

from muteinous.plugins.video_games.formats.containers.p3a import (
    Xxh64Check,
    copy_entry,
    read_head,
    read_p3a,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.p3a import build_p3a, xxh64


@pytest.mark.portable
def test_p3a_versions_and_compression_round_trip() -> None:
    assert xxh64(b"") == 0xEF46DB3751D8E999
    assert xxh64(b"abc") == 0x44BC2CF5AD770999
    for version in (1100, 1200):
        for method in range(4):
            dictionary = b"raw dictionary material" if method == 3 else None
            archive = build_p3a(
                [("voice", b"synthetic audio" * 20, method)],
                version=version,
                dictionary=dictionary,
            )
            stream = io.BytesIO(archive)
            directory = read_p3a(stream, len(archive))
            entry = directory.entries[0]
            output = bytearray()
            copy_entry(
                stream, directory, entry, output.extend, max_compressed_bytes=10000
            )
            assert output == b"synthetic audio" * 20


def test_p3a_bad_header_checksum_is_rejected() -> None:
    archive = bytearray(build_p3a([]))
    archive[24] ^= 1
    with pytest.raises(MalformedFormat):
        read_p3a(io.BytesIO(archive), len(archive))


def test_production_xxh64_check_vectors_and_mismatch() -> None:
    for data, expected in ((b"", 0xEF46DB3751D8E999), (b"abc", 0x44BC2CF5AD770999)):
        check = Xxh64Check()
        check.update(data)
        assert check.matches(expected)
    check = Xxh64Check()
    check.update(b"abc")
    assert not check.matches(0)


def test_p3a_rejects_truncation_and_unsupported_records() -> None:
    archive = build_p3a([("a", b"x", 0)])
    for data in (archive[:31], archive[:40]):
        with pytest.raises(MalformedFormat):
            read_p3a(io.BytesIO(data), len(data))
    bad_version = bytearray(archive)
    struct.pack_into("<I", bad_version, 12, 999)
    struct.pack_into("<Q", bad_version, 24, xxh64(bytes(bad_version[:24])))
    with pytest.raises(UnsupportedFormat):
        read_p3a(io.BytesIO(bad_version), len(bad_version))
    unknown = bytearray(build_p3a([("x", b"x", 0)]))
    struct.pack_into("<Q", unknown, 48 + 256, 4)
    directory = read_p3a(io.BytesIO(unknown), len(unknown))
    assert not directory.entries and isinstance(
        directory.problems[0][1], UnsupportedFormat
    )


def test_p3a_bad_entries_are_scoped_and_copy_detects_corruption() -> None:
    archive = build_p3a(
        [("dup", b"a", 0), ("dup", b"b", 0), ("../bad", b"c", 0), ("ok", b"d", 0)]
    )
    directory = read_p3a(io.BytesIO(archive), len(archive))
    assert [item.name for item in directory.entries] == ["ok"]
    assert len(directory.problems) == 3
    for method in (0, 2):
        damaged = bytearray(build_p3a([("voice", b"payload", method)]))
        damaged[-1] ^= 0x80
        stream = io.BytesIO(damaged)
        parsed = read_p3a(stream, len(damaged))
        with pytest.raises(MalformedFormat):
            copy_entry(
                stream,
                parsed,
                parsed.entries[0],
                lambda _: None,
                max_compressed_bytes=100,
            )


def test_p3a_entry_past_end_and_wrong_declared_size_are_refused() -> None:
    table = 48
    archive = bytearray(build_p3a([("voice", b"abc", 0)]))
    struct.pack_into("<Q", archive, table + 280, len(archive) + 10)
    directory = read_p3a(io.BytesIO(archive), len(archive))
    assert not directory.entries
    assert isinstance(directory.problems[0][1], MalformedFormat)
    archive = bytearray(build_p3a([("voice", b"abc", 0)]))
    struct.pack_into("<Q", archive, table + 272, 99)
    directory = read_p3a(io.BytesIO(archive), len(archive))
    assert not directory.entries
    assert isinstance(directory.problems[0][1], MalformedFormat)


def test_compressed_wrong_declared_size_is_refused() -> None:
    data = b"payload with size"
    for method in (1, 2):
        for delta in (-1, 1):
            archive = bytearray(build_p3a([("voice", data, method)]))
            struct.pack_into("<Q", archive, 48 + 272, len(data) + delta)
            stream = io.BytesIO(archive)
            directory = read_p3a(stream, len(archive))
            output = bytearray()
            with pytest.raises(MalformedFormat):
                copy_entry(
                    stream,
                    directory,
                    directory.entries[0],
                    output.extend,
                    max_compressed_bytes=1000,
                )


def test_read_head_applies_limit_to_zstd_and_dictionary_zstd() -> None:
    for method, dictionary in ((2, None), (3, b"raw dictionary")):
        archive = build_p3a(
            [("voice", b"compressed content", method)], dictionary=dictionary
        )
        stream = io.BytesIO(archive)
        directory = read_p3a(stream, len(archive))
        with pytest.raises(UnsupportedFormat):
            read_head(
                stream,
                directory,
                directory.entries[0],
                4,
                max_compressed_bytes=1,
            )


def test_p3a_prefix_large_multiblock_and_cancellation() -> None:
    content = bytes(range(251)) * 1000
    for method in range(4):
        dictionary = b"dictionary material" if method == 3 else None
        archive = build_p3a([("x", content, method)], dictionary=dictionary)
        stream = io.BytesIO(archive)
        directory = read_p3a(stream, len(archive))
        entry = directory.entries[0]
        assert (
            read_head(stream, directory, entry, 100, max_compressed_bytes=1000000)
            == content[:100]
        )
        output = bytearray()
        copy_entry(
            stream, directory, entry, output.extend, max_compressed_bytes=1000000
        )
        assert output == content
        with pytest.raises(ReadCancelled):
            copy_entry(
                stream,
                directory,
                entry,
                output.extend,
                max_compressed_bytes=1000000,
                cancelled=lambda: True,
            )


def test_p3a_zero_length_all_compressions_and_trained_dictionary() -> None:
    import compression.zstd

    trained = compression.zstd.train_dict(
        [bytes([index]) * 200 for index in range(100)], 256
    ).dict_content
    for version in (1100, 1200):
        for method in range(4):
            dictionary = b"raw dictionary" if method == 3 else None
            archive = build_p3a(
                [("empty", b"", method)], version=version, dictionary=dictionary
            )
            stream = io.BytesIO(archive)
            directory = read_p3a(stream, len(archive))
            output = bytearray()
            copy_entry(
                stream,
                directory,
                directory.entries[0],
                output.extend,
                max_compressed_bytes=10000,
            )
            assert output == b""
        archive = build_p3a(
            [("trained", b"dictionary training content " * 10, 3)], dictionary=trained
        )
        stream = io.BytesIO(archive)
        directory = read_p3a(stream, len(archive))
        output = bytearray()
        copy_entry(
            stream,
            directory,
            directory.entries[0],
            output.extend,
            max_compressed_bytes=10000,
        )
        assert output == b"dictionary training content " * 10


def test_p3a_empty_dictionary_compressed_entry_without_frame() -> None:
    for method in (1, 2, 3):
        archive = build_p3a(
            [("empty", b"", method)],
            dictionary=b"raw dictionary",
            empty_without_frame=True,
        )
        stream = io.BytesIO(archive)
        directory = read_p3a(stream, len(archive))
        entry = directory.entries[0]
        assert entry.compressed_size == entry.uncompressed_size == 0
        assert read_head(stream, directory, entry, 8, max_compressed_bytes=100) == b""
        output = bytearray()
        copy_entry(
            stream,
            directory,
            entry,
            output.extend,
            max_compressed_bytes=100,
        )
        assert output == b""

    malformed = bytearray(
        build_p3a(
            [("empty", b"", 3)],
            dictionary=b"raw dictionary",
            empty_without_frame=True,
        )
    )
    struct.pack_into("<Q", malformed, 48 + 272, 1)
    stream = io.BytesIO(malformed)
    directory = read_p3a(stream, len(malformed))
    with pytest.raises(MalformedFormat):
        copy_entry(
            stream,
            directory,
            directory.entries[0],
            lambda _block: None,
            max_compressed_bytes=100,
        )
