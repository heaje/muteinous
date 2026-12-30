from __future__ import annotations

import hashlib
import io
import struct
import zlib
from dataclasses import replace

import pytest

from muteinous.core.archive_key import ArchiveKey
from muteinous.plugins.video_games.formats.audio.pak import check_pak_key
from muteinous.plugins.video_games.formats.containers import pak as pak_module
from muteinous.plugins.video_games.formats.containers.compression import decode_block
from muteinous.plugins.video_games.formats.containers.pak import (
    PakFooter,
    _block_ranges,
    _compact_entry,
    copy_entry,
    read_directory,
    read_head,
)
from muteinous.plugins.video_games.formats.errors import (
    IncorrectKey,
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    SkippedContent,
    UnsupportedFormat,
)
from tests.support.pak import (
    PakFixtureEntry,
    build_pak,
    build_v11_pak,
    build_v11_pak_many,
)

KEY = bytes(range(32))
KEY_VALUE = ArchiveKey(KEY)


@pytest.mark.parametrize("version", (5, 11))
def test_encrypted_pak_reads_plain_and_multiblock_compressed_entries(
    version: int,
) -> None:
    plain = b"generic encrypted payload"
    compressed = b"multi block compressed content" * 3
    entries = (
        PakFixtureEntry("plain.bin", plain, encrypted=True),
        PakFixtureEntry("compressed.bin", compressed, "Zlib", 19, encrypted=True),
    )
    if version < 10:
        raw = build_pak(entries, version=version, key=KEY)
    else:
        raw = build_v11_pak_many(entries, key=KEY)
    stream = io.BytesIO(raw)
    directory = read_directory(stream, len(raw), archive_key=KEY_VALUE)
    assert len(directory.entries) == 2
    for entry, expected in zip(directory.entries, (plain, compressed)):
        target = io.BytesIO()
        copy_entry(stream, directory, entry, target.write, archive_key=KEY_VALUE)
        assert target.getvalue() == expected
        assert (
            read_head(stream, directory, entry, 4, archive_key=KEY_VALUE)
            == expected[:4]
        )


@pytest.mark.parametrize("version", (5, 11))
def test_encrypted_index_requires_and_verifies_key(version: int) -> None:
    entries = (
        PakFixtureEntry("plain.bin", b"payload", encrypted=True),
        PakFixtureEntry(
            "compressed.bin",
            b"compressed payload" * 3,
            "Zlib",
            11,
            encrypted=True,
        ),
    )
    raw = (
        build_pak(entries, version=version, key=KEY, encrypted_index=True)
        if version < 10
        else build_v11_pak_many(entries, key=KEY, encrypted_index=True)
    )
    stream = io.BytesIO(raw)
    with pytest.raises(KeyRequired):
        read_directory(stream, len(raw))
    with pytest.raises(IncorrectKey):
        read_directory(stream, len(raw), archive_key=ArchiveKey(bytes(reversed(KEY))))
    directory = read_directory(stream, len(raw), archive_key=KEY_VALUE)
    assert len(directory.entries) == 2
    for entry, expected in zip(
        directory.entries, (b"payload", b"compressed payload" * 3)
    ):
        target = io.BytesIO()
        copy_entry(stream, directory, entry, target.write, archive_key=KEY_VALUE)
        assert target.getvalue() == expected


def test_entry_only_key_verification_and_wrong_key_refusal() -> None:
    compressed = PakFixtureEntry(
        "opaque.bin", b"compressible block" * 4, "Zlib", 12, encrypted=True
    )
    raw = build_pak((compressed,), key=KEY)
    stream = io.BytesIO(raw)
    assert check_pak_key(stream, len(raw), KEY_VALUE, ())
    assert not check_pak_key(stream, len(raw), ArchiveKey(bytes(reversed(KEY))), ())


def test_encrypted_entry_without_key_is_required() -> None:
    raw = build_pak(
        (PakFixtureEntry("plain.bin", b"payload", encrypted=True),), key=KEY
    )
    stream = io.BytesIO(raw)
    directory = read_directory(stream, len(raw))
    with pytest.raises(KeyRequired):
        read_head(stream, directory, directory.entries[0], 1)


def test_corrupted_encrypted_entry_fails_its_stored_hash() -> None:
    raw = bytearray(
        build_pak(
            (PakFixtureEntry("opaque.bin", b"uncompressed payload", encrypted=True),),
            key=KEY,
        )
    )
    stream = io.BytesIO(raw)
    directory = read_directory(stream, len(raw))
    entry = directory.entries[0]
    payload = entry.offset + pak_module._entry_header_size(directory.footer, entry)
    raw[payload] ^= 0x80
    with pytest.raises(MalformedFormat, match="SHA-1"):
        copy_entry(
            io.BytesIO(raw),
            directory,
            entry,
            io.BytesIO().write,
            archive_key=KEY_VALUE,
        )


@pytest.mark.parametrize(
    ("version", "method", "block_size"),
    (
        (3, "", 0),
        (3, "Zlib", 0),
        (5, "Gzip", 0),
        (5, "Zlib", 5),
        (8, "Zstd", 0),
        (8, "LZ4", 0),
    ),
)
def test_pak_entry_copy_supports_legacy_compression_and_blocks(
    version: int, method: str, block_size: int
) -> None:
    payload = b"audio payload for pak parsing"
    archive = io.BytesIO(
        build_pak(
            (PakFixtureEntry("audio.bin", payload, method, block_size),),
            version=version,
        )
    )
    directory = read_directory(archive, len(archive.getvalue()))
    target = io.BytesIO()

    copy_entry(archive, directory, directory.entries[0], target.write)

    assert target.getvalue() == payload


def test_intact_foreign_zlib_blocks_are_unsupported_but_damage_is_malformed() -> None:
    def foreign(part: bytes) -> bytes:
        return b"foreign:" + part

    packed = build_pak(
        (
            PakFixtureEntry(
                "entry.bin",
                b"arbitrary synthetic payload",
                "Zlib",
                8,
                compressor=foreign,
            ),
        ),
        version=5,
    )
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    with pytest.raises(UnsupportedFormat, match="intact pak entry data is not Zlib"):
        copy_entry(stream, directory, directory.entries[0], io.BytesIO().write)

    damaged = bytearray(packed)
    payload_at = directory.entries[0].offset + pak_module._entry_header_size(
        directory.footer, directory.entries[0]
    )
    damaged[payload_at] ^= 1
    damaged_stream = io.BytesIO(damaged)
    damaged_directory = read_directory(damaged_stream, len(damaged))
    with pytest.raises(MalformedFormat):
        copy_entry(
            damaged_stream,
            damaged_directory,
            damaged_directory.entries[0],
            io.BytesIO().write,
        )


def test_foreign_later_block_and_broken_zlib_stream_remain_malformed() -> None:
    payload = b"synthetic data for block boundaries"
    mixed = build_pak(
        (
            PakFixtureEntry(
                "entry.bin",
                payload,
                "Zlib",
                10,
                compressor=lambda part: (
                    zlib.compress(part) if part == payload[:10] else b"foreign:" + part
                ),
            ),
        ),
        version=5,
    )
    stream = io.BytesIO(mixed)
    directory = read_directory(stream, len(mixed))
    with pytest.raises(MalformedFormat):
        copy_entry(stream, directory, directory.entries[0], io.BytesIO().write)

    broken = build_pak(
        (
            PakFixtureEntry(
                "entry.bin",
                b"synthetic",
                "Zlib",
                compressor=lambda _p: b"\x78\x9cbroken",
            ),
        ),
        version=5,
    )
    stream = io.BytesIO(broken)
    directory = read_directory(stream, len(broken))
    with pytest.raises(MalformedFormat):
        copy_entry(stream, directory, directory.entries[0], io.BytesIO().write)


@pytest.mark.parametrize(
    ("version", "four_slots"),
    (
        *((version, False) for version in range(1, 8)),
        (8, True),
        (8, False),
        (9, False),
    ),
)
def test_pak_legacy_footer_and_index_layouts_copy_entry(
    version: int, four_slots: bool
) -> None:
    payload = b"layout fixture"
    packed = build_pak(
        (PakFixtureEntry("entry.bin", payload),),
        version=version,
        v8_four_slots=four_slots,
    )
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    output = io.BytesIO()

    copy_entry(stream, directory, directory.entries[0], output.write)

    assert output.getvalue() == payload


@pytest.mark.parametrize("version", (10, 11))
def test_pak_compact_full_directory_layouts_copy_entry(version: int) -> None:
    payload = b"compact fixture"
    packed = build_v11_pak("entry.bin", payload, version=version)
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    output = io.BytesIO()

    copy_entry(stream, directory, directory.entries[0], output.write)

    assert output.getvalue() == payload


def test_pak_index_hash_corruption_is_refused() -> None:
    packed = bytearray(build_pak((PakFixtureEntry("a.bin", b"content"),), version=5))
    packed[-44 + 24] ^= 1

    with pytest.raises(MalformedFormat, match="SHA-1"):
        read_directory(io.BytesIO(packed), len(packed))


def test_pak_truncation_and_unsupported_footer_are_refused() -> None:
    archive = build_pak((PakFixtureEntry("a.bin", b"content"),), version=5)
    with pytest.raises(UnsupportedFormat, match="truncated"):
        read_directory(io.BytesIO(archive[:-20]), len(archive) - 20)

    unknown = bytearray(archive)
    unknown[-40:-36] = (99).to_bytes(4, "little")
    with pytest.raises(UnsupportedFormat):
        read_directory(io.BytesIO(unknown), len(unknown))


@pytest.mark.parametrize("foreign", (b"MZrandom", b"MZ" + b"\xff" * 80))
def test_non_unreal_pak_is_skipped(foreign: bytes) -> None:
    with pytest.raises(SkippedContent, match="not an Unreal pak archive"):
        read_directory(io.BytesIO(foreign), len(foreign))


@pytest.mark.parametrize(
    "packed",
    (
        build_pak((PakFixtureEntry("a", b"payload"),), version=5)[:3],
        build_pak((PakFixtureEntry("a", b"payload"),), version=5)[:40],
        build_pak((PakFixtureEntry("a", b"payload"),), version=5)[:0],
        build_pak((), version=5)[:10],
    ),
)
def test_truncated_unreal_pak_keeps_failure_message(packed: bytes) -> None:
    with pytest.raises(
        UnsupportedFormat, match="not a supported Unreal pak or is truncated"
    ) as caught:
        read_directory(io.BytesIO(packed), len(packed))
    assert type(caught.value) is UnsupportedFormat


@pytest.mark.parametrize(
    "packed",
    (
        build_pak((PakFixtureEntry("a", b"x"),), version=5, encrypted_index=True),
        build_pak((PakFixtureEntry("a", b"x"),), version=9, frozen=True),
        build_pak((PakFixtureEntry("a", b"x"),), version=99),
    ),
)
def test_unsupported_index_variants_are_refused(packed: bytes) -> None:
    with pytest.raises(UnsupportedFormat):
        read_directory(io.BytesIO(packed), len(packed))


def test_oodle_and_encrypted_entries_are_unsupported() -> None:
    packed = build_pak((PakFixtureEntry("a", b"payload", "Oodle"),), version=8)
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    with pytest.raises(UnsupportedFormat, match="muteinous-oozextract"):
        copy_entry(stream, directory, directory.entries[0], io.BytesIO().write)

    packed = build_pak((PakFixtureEntry("a", b"payload", encrypted=True),), version=8)
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    with pytest.raises(UnsupportedFormat):
        copy_entry(stream, directory, directory.entries[0], io.BytesIO().write)


def test_duplicate_and_unsafe_paths_are_reported_as_entry_problems() -> None:
    packed = build_pak(
        (
            PakFixtureEntry("../unsafe.raw", b"a"),
            PakFixtureEntry("duplicate.raw", b"b"),
            PakFixtureEntry("duplicate.raw", b"c"),
        ),
        version=5,
    )
    directory = read_directory(io.BytesIO(packed), len(packed))

    assert not directory.entries
    assert {name for name, _error in directory.problems} == {
        "../unsafe.raw",
        "duplicate.raw",
    }


def test_out_of_range_entry_is_reported_without_rejecting_archive() -> None:
    packed = bytearray(build_pak((PakFixtureEntry("audio.raw", b"a"),), version=5))
    index_offset = struct.unpack_from("<Q", packed, len(packed) - 44 + 8)[0]
    # FString mount, entry count, FString path, then entry offset.
    path_at = index_offset + 4 + len("../../../") + 1 + 4
    entry_offset_at = path_at + 4 + len("audio.raw") + 1
    struct.pack_into("<Q", packed, entry_offset_at, len(packed))
    index_size = struct.unpack_from("<Q", packed, len(packed) - 44 + 16)[0]
    index = packed[index_offset : index_offset + index_size]
    packed[len(packed) - 44 + 24 : len(packed) - 44 + 44] = hashlib.sha1(index).digest()

    directory = read_directory(io.BytesIO(packed), len(packed))

    assert not directory.entries
    assert directory.problems[0][0] == "audio.raw"


@pytest.mark.parametrize(
    ("second_offset", "problem"),
    ((0, "overlapping pak entry data"), (1, "overlapping pak entry data")),
)
def test_overlapping_entry_data_is_refused_without_hiding_neighbors(
    second_offset: int, problem: str
) -> None:
    payload = b"abc"
    packed = build_pak(
        (
            PakFixtureEntry("first.raw", payload),
            PakFixtureEntry("overlap.raw", payload),
            PakFixtureEntry("last.raw", payload),
        ),
        version=5,
        index_offsets=(None, second_offset, None),
    )
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))

    assert [entry.path for entry in directory.entries] == ["first.raw", "last.raw"]
    assert len(directory.problems) == 1
    assert directory.problems[0][0] == "overlap.raw"
    assert isinstance(directory.problems[0][1], MalformedFormat)
    assert str(directory.problems[0][1]) == problem
    for entry in directory.entries:
        output = io.BytesIO()
        copy_entry(stream, directory, entry, output.write)
        assert output.getvalue() == payload


def test_pak_entry_hash_damage_and_cancellation_are_refused() -> None:
    packed = bytearray(build_pak((PakFixtureEntry("a.bin", b"content"),), version=5))
    packed[53] ^= 1
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    with pytest.raises(MalformedFormat, match="SHA-1"):
        copy_entry(stream, directory, directory.entries[0], io.BytesIO().write)

    with pytest.raises(ReadCancelled):
        read_directory(
            io.BytesIO(bytes(archive := build_pak((PakFixtureEntry("a", b"x"),)))),
            len(archive),
            cancelled=lambda: True,
        )


def test_v11_compact_full_directory_entry_is_readable() -> None:
    payload = b"generic audio data"
    packed = build_v11_pak("voice.raw", payload)
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    output = io.BytesIO()

    copy_entry(stream, directory, directory.entries[0], output.write)

    assert directory.entries[0].path == "voice.raw"
    assert output.getvalue() == payload


@pytest.mark.parametrize(
    ("payload", "block_size"),
    ((b"tiny", 0), (b"small compressed audio" * 9, 7), (b"x" * 1600, 64)),
)
def test_v11_compressed_head_listing_and_full_read(
    payload: bytes, block_size: int
) -> None:
    packed = build_v11_pak(
        "voice.raw", b"AUD" + payload, method="Zlib", block_size=block_size
    )
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    entry = directory.entries[0]

    assert read_head(stream, directory, entry, 1450).startswith(b"AUD")
    output = io.BytesIO()
    copy_entry(stream, directory, entry, output.write)
    assert output.getvalue() == b"AUD" + payload


def test_v11_single_compressed_block_ignores_local_block_size_difference() -> None:
    payload = b"one compressed block"
    packed = build_v11_pak(
        "voice.raw",
        payload,
        method="Zlib",
        block_size=len(payload),
        compact_block_size=0,
    )
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    output = io.BytesIO()

    copy_entry(stream, directory, directory.entries[0], output.write)

    assert output.getvalue() == payload


def test_block_range_cannot_extend_past_entry_span() -> None:
    packed = build_pak(
        (PakFixtureEntry("voice.raw", b"compressed", method="Zlib"),), version=5
    )
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    entry = directory.entries[0]
    start, end = entry.blocks[0]
    invalid = replace(entry, blocks=((start, end + 1),))

    with pytest.raises(MalformedFormat, match="entry data bounds"):
        _block_ranges(
            invalid, pak_module._entry_header_size(directory.footer, entry), 5
        )


def test_read_head_only_decodes_requested_zlib_prefix_but_copy_is_strict() -> None:
    payload = b"AUD" + b"later payload"
    compressed = zlib.compress(payload)
    packed = bytearray(
        build_pak((PakFixtureEntry("voice.raw", payload, method="Zlib"),), version=5)
    )
    compressed_at = packed.find(compressed)
    assert compressed_at >= 0
    packed[compressed_at + len(compressed) - 1] ^= 0x01
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))
    entry = directory.entries[0]

    assert read_head(stream, directory, entry, 3) == b"AUD"
    with pytest.raises(MalformedFormat, match="compressed block"):
        copy_entry(stream, directory, entry, io.BytesIO().write)


def test_oodle_prefix_read_uses_optional_decoder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    from types import ModuleType

    payload = b"complete Oodle block"
    calls: list[int] = []
    module = ModuleType("muteinous_oozextract")

    def decompress(_data: bytes, expected: int) -> bytes:
        calls.append(expected)
        return payload

    module.decompress = decompress  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    packed = build_pak(
        (PakFixtureEntry("voice.raw", payload, method="Oodle"),), version=8
    )
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))

    assert read_head(stream, directory, directory.entries[0], 3) == payload[:3]
    assert calls == [len(payload)]


def test_oodle_stored_hash_is_checked_after_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    from types import ModuleType

    payload = b"decoded Oodle block"
    module = ModuleType("muteinous_oozextract")
    module.decompress = lambda _data, expected: payload[:expected]  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    packed = bytearray(
        build_pak((PakFixtureEntry("voice.raw", payload, method="Oodle"),), version=8)
    )
    packed[packed.find(payload)] ^= 1
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))

    with pytest.raises(MalformedFormat, match="SHA-1"):
        copy_entry(stream, directory, directory.entries[0], io.BytesIO().write)


@pytest.mark.parametrize("method", ("Zlib", "Gzip", "Zstd", "LZ4"))
def test_corrupt_compressed_payload_is_malformed_for_every_codec(method: str) -> None:
    with pytest.raises(MalformedFormat, match="compressed block"):
        decode_block(method, b"not a valid compressed block", 32)


def test_v11_full_path_is_checked_before_problem_key_truncation() -> None:
    packed = build_v11_pak(f"{'a' * 1018}/unsafe.raw", b"x")
    directory = read_directory(io.BytesIO(packed), len(packed))

    assert not directory.entries
    assert directory.problems
    assert directory.problems[0][0] == f"{'a' * 1018}/unsafe.raw"[:1024]


def test_archive_total_block_budget_refuses_excess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pak_module, "MAX_TOTAL_BLOCKS", 1)
    packed = build_pak((PakFixtureEntry("audio.raw", b"abcdef", "Zlib", 2),), version=5)

    with pytest.raises(UnsupportedFormat, match="block count"):
        read_directory(io.BytesIO(packed), len(packed))


def test_archive_total_path_budget_refuses_excess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pak_module, "MAX_TOTAL_PATH_CHARACTERS", 4)
    packed = build_pak((PakFixtureEntry("audio.raw", b"x"),), version=5)

    with pytest.raises(UnsupportedFormat, match="path data"):
        read_directory(io.BytesIO(packed), len(packed))


def test_local_block_count_is_checked_before_reading_local_table() -> None:
    packed = bytearray(
        build_pak((PakFixtureEntry("audio.raw", b"abcdef", "Zlib", 2),), version=5)
    )
    packed[48:52] = (4).to_bytes(4, "little")
    stream = io.BytesIO(packed)
    directory = read_directory(stream, len(packed))

    with pytest.raises(MalformedFormat, match="block count"):
        copy_entry(stream, directory, directory.entries[0], io.BytesIO().write)


def test_compact_entry_rejects_selector_past_method_table() -> None:
    bits = (1 << 31) | (1 << 30) | (1 << 6) | (6 << 23)
    blob = bits.to_bytes(4, "little") + bytes(4) + bytes(4) + bytes(8) + bytes(4)
    footer = PakFooter(11, 0, 0, 0, bytes(20), False, False, ("Zlib",))

    with pytest.raises(MalformedFormat, match="compression selector"):
        _compact_entry(blob, 0, "audio.raw", footer, cancelled=None)
