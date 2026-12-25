import struct
import sys

import pytest
from survey_methods import survey
from unreal_index import (
    ArchiveError,
    Reader,
    _read_utoc_string_array,
    parse_pak,
    parse_utoc,
)


def _ue_string(value: str) -> bytes:
    raw = value.encode() + b"\0"
    return struct.pack("<i", len(raw)) + raw


def _tiny_v11_pak(encoded: bytes | None = None) -> bytes:
    if encoded is None:
        encoded = struct.pack("<I", (1 << 31) | (1 << 30)) + struct.pack("<II", 1, 7)
    fdi = (
        struct.pack("<I", 1)
        + _ue_string("/")
        + struct.pack("<I", 1)
        + _ue_string("x.uasset")
        + struct.pack("<i", 0)
    )
    index_offset = 3
    index = (
        _ue_string("../../../")
        + struct.pack("<IQ", 1, 0)
        + struct.pack("<I", 0)
        + struct.pack("<I", 1)
        + struct.pack("<QQ", index_offset + 4 + 1 + 4 + 4 + 28, len(fdi))
        + bytes(20)
        + struct.pack("<I", len(encoded))
        + encoded
        + struct.pack("<I", 0)
    )
    fdi_offset = index_offset + len(index)
    # FDI offset is in the header; rebuild now that the complete index size is known.
    index = (
        _ue_string("../../../")
        + struct.pack("<IQ", 1, 0)
        + struct.pack("<I", 0)
        + struct.pack("<I", 1)
        + struct.pack("<QQ", fdi_offset, len(fdi))
        + bytes(20)
        + struct.pack("<I", len(encoded))
        + encoded
        + struct.pack("<I", 0)
    )
    footer = (
        bytes(16)
        + b"\0"
        + struct.pack("<IIQQ", 0x5A6F12E1, 11, index_offset, len(index))
        + bytes(20)
        + b"".join(
            name.ljust(32, b"\0")
            for name in (b"Zlib", b"Gzip", b"Oodle", b"Zstd", b"LZ4")
        )
    )
    return b"abc" + index + fdi + footer


def _tiny_utoc(directory_depth: int = 0) -> bytes:
    directory_records = [
        (
            0xFFFFFFFF,
            1 if directory_depth else 0xFFFFFFFF,
            0xFFFFFFFF,
            0xFFFFFFFF if directory_depth else 0,
        )
    ]
    directory_records.extend(
        (
            index - 1,
            index + 1 if index < directory_depth else 0xFFFFFFFF,
            0xFFFFFFFF,
            0 if index == directory_depth else 0xFFFFFFFF,
        )
        for index in range(1, directory_depth + 1)
    )
    strings = [f"d{index}" for index in range(directory_depth)] + ["tiny.uasset"]
    path = (
        _ue_string("/")
        + struct.pack("<I", len(directory_records))
        + b"".join(struct.pack("<IIII", *record) for record in directory_records)
        + struct.pack("<I", 1)
        + struct.pack("<III", directory_depth, 0xFFFFFFFF, 0)
        + struct.pack("<I", len(strings))
        + b"".join(_ue_string(value) for value in strings)
    )
    header = (
        b"-==--==--==--==-"
        + struct.pack("<BBH", 4, 0, 0)
        + struct.pack("<IIIIIIII", 0x90, 1, 2, 12, 1, 32, 8, len(path))
        + struct.pack("<I", 1)
        + struct.pack("<Q", 0)
        + bytes(16)
        + struct.pack("<BBH", 8, 0, 0)
        + struct.pack("<IQII", 0, 1_000_000, 0, 0)
        + struct.pack("<5Q", 0, 0, 0, 0, 0)
    )
    chunk_id = bytes(11) + b"\x01"
    offsets = bytes(5) + (12).to_bytes(5, "big")
    block = (
        bytes(5)
        + (8).to_bytes(3, "little")
        + (8).to_bytes(3, "little")
        + b"\0"
        + (12).to_bytes(5, "little")
        + (4).to_bytes(3, "little")
        + (4).to_bytes(3, "little")
        + b"\1"
    )
    methods = b"Zlib".ljust(32, b"\0")
    meta = bytes(32) + b"\0"
    return header + chunk_id + offsets + block + methods + path + meta


def test_parses_v11_encoded_pak_index():
    result = parse_pak(_tiny_v11_pak())
    assert result.version == 11
    assert [
        (entry.path, entry.offset, entry.uncompressed_size) for entry in result.entries
    ] == [("x.uasset", 1, 7)]


def test_parses_utoc_uncompressed_and_compressed_block_indices():
    result = parse_utoc(_tiny_utoc())
    assert result.version == 4
    assert result.indexed
    assert result.directory_paths == ("tiny.uasset",)
    assert result.chunks[0].length == 12
    assert [block.method for block in result.chunks[0].compression_blocks] == [
        "none",
        "zlib",
    ]
    assert [
        (block.offset, block.compressed_size, block.uncompressed_size)
        for block in result.chunks[0].compression_blocks
    ] == [(0, 8, 8), (12, 4, 4)]


def test_survey_counts_each_utoc_block_by_its_method(tmp_path):
    (tmp_path / "tiny.utoc").write_bytes(_tiny_utoc())
    result = survey((tmp_path,))
    assert result["methods"]["none"]["chunks"] == 0
    assert result["methods"]["none"]["blocks"] == 1
    assert result["methods"]["none"]["uncompressed_bytes"] == 8
    assert result["methods"]["zlib"]["chunks"] == 1
    assert result["methods"]["zlib"]["blocks"] == 1
    assert result["methods"]["zlib"]["uncompressed_bytes"] == 4
    assert result["counts_by_container_kind"]["iostore"] == {
        "audio_entries": 0,
        "package_entries": 1,
    }
    assert result["iostore_chunks_with_path"] == 1
    assert result["iostore_chunks_without_path"] == 0


def test_survey_splits_audio_and_package_counts_by_container_kind(tmp_path):
    (tmp_path / "tiny.pak").write_bytes(_tiny_v11_pak())
    (tmp_path / "tiny.utoc").write_bytes(_tiny_utoc())

    result = survey((tmp_path,))

    assert result["counts_by_container_kind"] == {
        "pak": {"audio_entries": 0, "package_entries": 1},
        "iostore": {"audio_entries": 0, "package_entries": 1},
    }


@pytest.mark.parametrize(("method_slot", "method"), [(0, "zlib"), (2, "oodle")])
def test_survey_counts_encoded_v11_single_block_pak_entries(
    tmp_path, method_slot, method
):
    bits = (1 << 31) | (1 << 30) | (1 << 29) | (1 << 6) | ((method_slot + 1) << 23) | 1
    encoded = struct.pack("<IIII", bits, 1, 7, 4)
    (tmp_path / "single-block.pak").write_bytes(_tiny_v11_pak(encoded))

    result = survey((tmp_path,))

    assert result["methods"][method]["blocks"] == 1
    assert result["methods"][method]["uncompressed_bytes"] == 7


@pytest.mark.parametrize("parser,data", [(parse_pak, b"short"), (parse_utoc, b"short")])
def test_rejects_truncated_data(parser, data):
    with pytest.raises(ArchiveError):
        parser(data)


def test_rejects_bad_utoc_magic():
    with pytest.raises(ArchiveError, match="invalid_utoc_magic"):
        parse_utoc(bytes(200))


def test_rejects_corrupt_utoc_count():
    corrupt = bytearray(_tiny_utoc())
    struct.pack_into("<I", corrupt, 24, 0xFFFFFFFF)
    with pytest.raises(ArchiveError):
        parse_utoc(corrupt)


def test_rejects_utoc_chunk_block_range_out_of_bounds():
    corrupt = bytearray(_tiny_utoc())
    corrupt[161:166] = (17).to_bytes(5, "big")
    with pytest.raises(ArchiveError, match="chunk_block_range_out_of_bounds"):
        parse_utoc(corrupt)


def test_rejects_utoc_compression_method_index_out_of_bounds():
    corrupt = bytearray(_tiny_utoc())
    corrupt[189] = 2
    with pytest.raises(ArchiveError, match="invalid_compression_method_index"):
        parse_utoc(corrupt)


def test_rejects_deep_utoc_directory_tree_before_python_recursion_limit():
    data = _tiny_utoc(sys.getrecursionlimit() + 50)

    with pytest.raises(ArchiveError, match="directory_depth_exceeded"):
        parse_utoc(data)


def _directory_index(mount, directories, files, strings):
    return (
        _ue_string(mount)
        + struct.pack("<I", len(directories))
        + b"".join(struct.pack("<IIII", *record) for record in directories)
        + struct.pack("<I", len(files))
        + b"".join(struct.pack("<III", *record) for record in files)
        + struct.pack("<I", len(strings))
        + b"".join(_ue_string(value) for value in strings)
    )


def test_utoc_directory_index_walks_siblings_and_nested_files_by_chunk_index():
    directories = [
        (0xFFFFFFFF, 1, 0xFFFFFFFF, 0),
        (0, 0xFFFFFFFF, 2, 2),
        (1, 4, 3, 4),
        (2, 0xFFFFFFFF, 0xFFFFFFFF, 5),
        (3, 0xFFFFFFFF, 0xFFFFFFFF, 6),
    ]
    files = [
        (4, 1, 0),
        (5, 0xFFFFFFFF, 1),
        (6, 3, 2),
        (7, 0xFFFFFFFF, 3),
        (8, 0xFFFFFFFF, 4),
        (9, 0xFFFFFFFF, 5),
        (10, 7, 6),
        (11, 0xFFFFFFFF, 7),
    ]
    strings = [
        "first",
        "second",
        "third",
        "nested",
        "root-a.wem",
        "root-b.uasset",
        "first-a.wav",
        "first-b.ogg",
        "second-a.bnk",
        "third-a.mp3",
        "nested-a.uexp",
        "nested-b.ubulk",
    ]

    paths = _read_utoc_string_array(
        Reader(_directory_index("/Game/Root", directories, files, strings)),
        entries=len(files),
        string_count=len(strings),
    )

    assert paths == (
        "Game/Root/root-a.wem",
        "Game/Root/root-b.uasset",
        "Game/Root/first/first-a.wav",
        "Game/Root/first/first-b.ogg",
        "Game/Root/second/second-a.bnk",
        "Game/Root/third/third-a.mp3",
        "Game/Root/second/nested/nested-a.uexp",
        "Game/Root/second/nested/nested-b.ubulk",
    )


def test_utoc_directory_index_rejects_shared_directory_node():
    directories = [
        (0xFFFFFFFF, 1, 0xFFFFFFFF, 0xFFFFFFFF),
        (0, 3, 2, 0xFFFFFFFF),
        (1, 3, 0xFFFFFFFF, 0xFFFFFFFF),
        (2, 0xFFFFFFFF, 0xFFFFFFFF, 0),
    ]
    files = [(3, 0xFFFFFFFF, 0)]
    strings = ["left", "right", "shared", "asset.wem"]
    data = _directory_index("/", directories, files, strings)

    with pytest.raises(ArchiveError, match="directory_cycle"):
        _read_utoc_string_array(Reader(data), entries=1, string_count=len(strings))
