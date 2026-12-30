from __future__ import annotations

import io
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from typing import BinaryIO

import pytest

from muteinous.plugins.video_games.formats.audio.fsb import fsb_format
from muteinous.plugins.video_games.formats.audio.iostore import iostore_format
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.sead import sead_format
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.containers.iostore import read_directory
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    SkippedContent,
    UnsupportedFormat,
)
from tests.support.audio_banks import fsb5, sead_bank
from tests.support.iostore import IoStoreFixtureEntry, build_iostore


@pytest.mark.parametrize("version", range(2, 9))
def test_iostore_reads_named_chunk_tables(version: int) -> None:
    data, _volumes = build_iostore(
        (IoStoreFixtureEntry("Audio/voice.wav", b"sample data"),), version=version
    )
    result = read_directory(io.BytesIO(data), len(data))
    assert result.version == version
    assert result.chunks[0].path == "Audio/voice.wav"
    assert result.chunks[0].size == 11


def test_iostore_compressed_blocks_and_both_hashes() -> None:
    for hash_kind in ("sha1", "blake3"):
        data, _volumes = build_iostore(
            (IoStoreFixtureEntry("voice.wav", b"hello" * 30, "Zlib"),),
            block_size=32,
            method="Zlib",
            hash_kind=hash_kind,
        )
        parsed = read_directory(io.BytesIO(data), len(data))
        assert parsed.block_count == 5
        assert parsed.block(0).method == "Zlib"


def test_iostore_reads_zlib_blocks_and_rejects_hash_mismatch() -> None:
    fmt_chunk = struct.pack("<HHIIHH", 1, 1, 8000, 8000, 1, 8)
    body = b"WAVEfmt " + struct.pack("<I", len(fmt_chunk)) + fmt_chunk
    body += b"data" + struct.pack("<I", 2) + b"\x01\x02"
    audio = b"RIFF" + struct.pack("<I", len(body)) + body
    data, volumes = build_iostore(
        (IoStoreFixtureEntry("voice.wav", audio, "Zlib"),),
        block_size=32,
        method="Zlib",
    )
    parsed = read_directory(io.BytesIO(data), len(data))
    assert parsed.block(0).method == "Zlib"

    # The final region is the version-8 chunk metadata (20-byte hash + 4 flags).
    corrupt = bytearray(data)
    corrupt[-24] ^= 1
    changed_volumes = {0: volumes[0]}

    @contextmanager
    def open_volume(_index: int) -> Iterator[tuple[BinaryIO, int]]:
        yield io.BytesIO(changed_volumes[0]), len(changed_volumes[0])

    fmt = iostore_format((WAV_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(corrupt), len(corrupt), volumes=open_volume)
    assert len(listing.sounds) == 1
    copied = bytearray()
    sound = listing.sounds[0]
    assert fmt.copy_entry is not None
    with open_volume(0) as (source, _size):
        with pytest.raises(MalformedFormat, match="hash mismatch"):
            fmt.copy_entry(source, sound, copied.extend)


def test_iostore_signed_partitions_and_cancelled_reads() -> None:
    data, volumes = build_iostore(
        (IoStoreFixtureEntry("voice.wav", b"payload"),),
        signed=True,
        partition_size=4,
    )
    parsed = read_directory(io.BytesIO(data), len(data))
    assert parsed.block(0).partition == 1
    assert len(volumes) > 1
    with pytest.raises(Exception) as caught:
        read_directory(io.BytesIO(data), len(data), cancelled=lambda: True)
    assert caught.type.__name__ == "ReadCancelled"


@pytest.mark.parametrize(
    ("paths", "expected"),
    (
        (("../escape.wav",), "unsafe"),
        (("same.wav", "same.wav"), "duplicate"),
    ),
)
def test_iostore_rejects_unsafe_and_all_duplicate_paths(
    paths: tuple[str, ...], expected: str
) -> None:
    data, _ = build_iostore(tuple(IoStoreFixtureEntry(path, b"x") for path in paths))
    parsed = read_directory(io.BytesIO(data), len(data))
    assert len(parsed.chunks) == len(paths)
    assert all(
        chunk.error is not None and expected in str(chunk.error)
        for chunk in parsed.chunks
    )


@pytest.mark.parametrize(
    ("change", "error"),
    (
        ("encrypted", UnsupportedFormat),
        ("no_names", SkippedContent),
        ("bad_version", UnsupportedFormat),
    ),
)
def test_iostore_rejects_unsupported_container_modes(
    change: str, error: type[Exception]
) -> None:
    if change == "encrypted":
        data, _ = build_iostore((IoStoreFixtureEntry("a.wav", b"x"),), encrypted=True)
    elif change == "no_names":
        data, _ = build_iostore((IoStoreFixtureEntry("a.wav", b"x"),), indexed=False)
    else:
        data, _ = build_iostore((IoStoreFixtureEntry("a.wav", b"x"),))
    if change == "bad_version":
        patched = bytearray(data)
        patched[16] = 9
        data = bytes(patched)
    with pytest.raises(error) as caught:
        read_directory(io.BytesIO(data), len(data))
    assert type(caught.value) is error


def test_iostore_small_chunks_with_seeded_toc_skip_directory_parse() -> None:
    data, _ = build_iostore(
        (IoStoreFixtureEntry("small.bin", b"x"),),
        version=8,
        seed_count=2,
    )
    assert read_directory(io.BytesIO(data), len(data)).chunks[0].path == "small.bin"

    malformed_directory = bytearray(data)
    struct.pack_into("<I", malformed_directory, 48, 0)
    fmt = iostore_format((WAV_FORMAT,))
    assert fmt.minimum_temporary is not None
    assert (
        fmt.minimum_temporary(io.BytesIO(malformed_directory), len(malformed_directory))
        == 0
    )


def test_iostore_chunk_above_archive_threshold_uses_full_preflight() -> None:
    payload = b"OggS" + bytes(8 * 1024 * 1024)
    data, volumes = build_iostore(
        (IoStoreFixtureEntry("Sounds/large.ogg", payload),),
        block_size=1024 * 1024,
        version=8,
        seed_count=2,
    )

    @contextmanager
    def open_volume(_index: int) -> Iterator[tuple[BinaryIO, int]]:
        yield io.BytesIO(volumes[0]), len(volumes[0])

    fmt = iostore_format((OGG_FORMAT,))
    assert fmt.minimum_temporary is not None
    assert fmt.minimum_temporary(
        io.BytesIO(data), len(data), volumes=open_volume
    ) == len(payload)


def test_iostore_unindexed_truncation_and_inconsistent_index_modes() -> None:
    data, _ = build_iostore((IoStoreFixtureEntry("a.wav", b"x"),), indexed=False)
    with pytest.raises(MalformedFormat):
        read_directory(io.BytesIO(data[:-1]), len(data) - 1)
    indexed, _ = build_iostore((IoStoreFixtureEntry("a.wav", b"x"),))
    inconsistent_flag = bytearray(indexed)
    inconsistent_flag[80] &= ~8
    with pytest.raises(UnsupportedFormat, match="has no file names") as first:
        read_directory(io.BytesIO(inconsistent_flag), len(inconsistent_flag))
    assert type(first.value) is UnsupportedFormat
    inconsistent_size = bytearray(data)
    inconsistent_size[80] |= 8
    with pytest.raises(UnsupportedFormat, match="has no file names") as second:
        read_directory(io.BytesIO(inconsistent_size), len(inconsistent_size))
    assert type(second.value) is UnsupportedFormat


def test_iostore_encrypted_and_unknown_unindexed_still_fail_plainly() -> None:
    encrypted, _ = build_iostore(
        (IoStoreFixtureEntry("a.wav", b"x"),), encrypted=True, indexed=False
    )
    unknown, _ = build_iostore((IoStoreFixtureEntry("a.wav", b"x"),), indexed=False)
    unknown = bytes(bytearray(unknown[:16] + b"\x09" + unknown[17:]))
    for data, message in (
        (encrypted, "encrypted"),
        (unknown, "unknown IoStore version"),
    ):
        with pytest.raises(UnsupportedFormat, match=message) as caught:
            read_directory(io.BytesIO(data), len(data))
        assert type(caught.value) is UnsupportedFormat


def test_iostore_rejects_index_above_aggregate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data, _ = build_iostore((IoStoreFixtureEntry("a.wav", b"payload"),))
    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.containers.iostore.MAX_INDEX_BYTES",
        len(data) - 1,
    )
    with pytest.raises(UnsupportedFormat, match="index exceeds"):
        read_directory(io.BytesIO(data), len(data))


def test_iostore_truncated_regions_are_malformed() -> None:
    data, _ = build_iostore((IoStoreFixtureEntry("a.wav", b"payload"),))
    with pytest.raises(MalformedFormat):
        read_directory(io.BytesIO(data[:-1]), len(data) - 1)


def test_iostore_audio_listing_and_copy_verify_chunk() -> None:
    fmt_chunk = struct.pack("<HHIIHH", 1, 1, 8000, 8000, 1, 8)
    body = b"WAVEfmt " + struct.pack("<I", len(fmt_chunk)) + fmt_chunk
    body += b"data" + struct.pack("<I", 2) + b"\x01\x02"
    audio = b"RIFF" + struct.pack("<I", len(body)) + body
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("Sounds/voice.wav", audio),), block_size=32
    )

    @contextmanager
    def open_volume(index: int) -> Iterator[tuple[BinaryIO, int]]:
        yield io.BytesIO(volumes[index]), len(volumes[index])

    fmt = iostore_format((WAV_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(toc), len(toc), volumes=open_volume)
    assert len(listing.sounds) == 1
    sound = listing.sounds[0]
    assert sound.key == "Sounds/voice.wav"
    assert sound.extents[0].volume == 0
    copied = bytearray()
    with open_volume(0) as (source, _size):
        assert fmt.copy_entry is not None
        fmt.copy_entry(source, sound, copied.extend)
    assert bytes(copied) == audio


def test_iostore_unclaimed_read_error_summary_includes_first_reason() -> None:
    toc, _volumes = build_iostore((IoStoreFixtureEntry("unclaimed.bin", b"payload"),))
    fmt = iostore_format((WAV_FORMAT,))
    assert fmt.sounds is not None

    listing = fmt.sounds(io.BytesIO(toc), len(toc))

    assert len(listing.problems) == 1
    assert str(listing.problems[0].error) == (
        "1 unclaimed IoStore entries had read errors; first: "
        "IoStore volume reader is unavailable"
    )


def test_iostore_mid_block_zlib_head_is_chunk_bounded() -> None:
    fmt_chunk = struct.pack("<HHIIHH", 1, 1, 8000, 8000, 1, 8)
    body = b"WAVEfmt " + struct.pack("<I", len(fmt_chunk)) + fmt_chunk
    body += b"data" + struct.pack("<I", 80) + bytes(range(80))
    audio = b"RIFF" + struct.pack("<I", len(body)) + body
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("padding.bin", b"prefix!"),
            IoStoreFixtureEntry("Sounds/mid.wav", audio, "Zlib"),
        ),
        block_size=32,
        method="Zlib",
    )

    @contextmanager
    def open_volume(index: int) -> Iterator[tuple[BinaryIO, int]]:
        yield io.BytesIO(volumes[index]), len(volumes[index])

    fmt = iostore_format((WAV_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(toc), len(toc), volumes=open_volume)
    matching = [sound for sound in listing.sounds if sound.key == "Sounds/mid.wav"]
    assert len(matching) == 1
    copied = bytearray()
    assert fmt.copy_entry is not None
    with open_volume(0) as (source, _size):
        fmt.copy_entry(source, matching[0], copied.extend)
    assert bytes(copied) == audio


def test_iostore_bounds_named_chunk_block_coverage() -> None:
    entries = tuple(
        IoStoreFixtureEntry(f"chunk-{index}.bin", bytes([index]) * 32)
        for index in range(5)
    )
    data, _ = build_iostore(entries, block_size=16)
    forged = bytearray(data)
    offsets_at = 144 + len(entries) * 12
    for index in range(len(entries)):
        at = offsets_at + index * 10
        forged[at : at + 5] = (0).to_bytes(5, "big")
        forged[at + 5 : at + 10] = (160).to_bytes(5, "big")
    with pytest.raises(MalformedFormat, match="coverage"):
        read_directory(io.BytesIO(forged), len(forged))


def test_iostore_lists_bank_from_volume() -> None:
    bank = fsb5()
    toc, volumes = build_iostore((IoStoreFixtureEntry("Banks/test.fsb", bank),))

    @contextmanager
    def open_volume(index: int) -> Iterator[tuple[BinaryIO, int]]:
        yield io.BytesIO(volumes[index]), len(volumes[index])

    fmt = iostore_format((fsb_format(),))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(toc), len(toc), volumes=open_volume)
    assert listing.sounds
    assert all(sound.key.startswith("Banks/test.fsb::") for sound in listing.sounds)


def test_iostore_minimum_temporary_uses_largest_claimed_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.iostore.ARCHIVE_MINIMUM_ENTRY_BYTES",
        1,
    )
    plain = b"OggS" + b"\0" * 4092
    bank = fsb5()
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("ignored.bin", b"x" * 8192),
            IoStoreFixtureEntry("Sounds/large.ogg", plain),
            IoStoreFixtureEntry("Banks/smaller.fsb", bank),
        )
    )

    @contextmanager
    def open_volume(index: int) -> Iterator[tuple[BinaryIO, int]]:
        yield io.BytesIO(volumes[index]), len(volumes[index])

    fmt = iostore_format((OGG_FORMAT, fsb_format()))
    assert fmt.minimum_temporary is not None
    assert fmt.minimum_temporary(io.BytesIO(toc), len(toc), volumes=open_volume) == len(
        plain
    )


def test_iostore_embedded_sead_contributes_temporary_space_estimate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.iostore.ARCHIVE_MINIMUM_ENTRY_BYTES",
        1,
    )
    payload = bytes(20 * 1024) + sead_bank() + bytes(48)
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("Sound/voice.uasset", payload, "Zlib"),),
        block_size=64 * 1024,
        method="Zlib",
    )

    @contextmanager
    def open_volume(index: int) -> Iterator[tuple[BinaryIO, int]]:
        yield io.BytesIO(volumes[index]), len(volumes[index])

    fmt = iostore_format((sead_format(),))
    assert fmt.minimum_temporary is not None
    assert fmt.minimum_temporary(io.BytesIO(toc), len(toc), volumes=open_volume) == len(
        payload
    )
