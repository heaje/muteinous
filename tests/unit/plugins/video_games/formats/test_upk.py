import io
import struct

import pytest

from muteinous.plugins.video_games.formats.audio.upk import UPKSound, upk_format
from muteinous.plugins.video_games.formats.containers import upk as upk_container
from muteinous.plugins.video_games.formats.containers.compression import decode_block
from muteinous.plugins.video_games.formats.containers.upk import read_package
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.upk import build_upk, synthetic_ogg


def test_reads_synthetic_soundnodewave_listing() -> None:
    source = io.BytesIO(build_upk(b"OggS" + b"x" * 12))
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(source, len(source.getvalue()))
    assert [sound.key for sound in listing.sounds] == ["Wave"]
    assert listing.sounds[0].size == len(source.getvalue())


def test_package_head_matching_distinguishes_unreal_generations() -> None:
    sound_format = upk_format()
    ue4_head = b"\xc1\x83\x2a\x9e" + struct.pack("<i", -7)
    assert not sound_format.matches_head(ue4_head)
    assert sound_format.matches_head(build_upk()[: sound_format.head_size])


@pytest.mark.parametrize("compression", ["zlib", "LZO"])
def test_reads_compressed_package_tables(compression: str) -> None:
    data = build_upk(b"OggS" + b"x" * 12, compression=compression)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert [sound.key for sound in listing.sounds] == ["Wave"]


def test_sound_can_be_read_from_a_fresh_source_after_listing() -> None:
    data = build_upk(synthetic_ogg(24000), compression="zlib")
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing_source = io.BytesIO(data)
    listing = sound_format.sounds(listing_source, len(data))
    listing_source.close()
    sound = listing.sounds[0]
    assert isinstance(sound, UPKSound)
    assert sound.data_offset > len(data)
    assert (sound.offset, sound.size) == (0, len(data))
    assert sound_format.open_sound is not None
    with sound_format.open_sound(io.BytesIO(data), sound) as reader:
        assert tuple(reader.blocks())


def test_package_listing_and_sound_read_can_be_cancelled() -> None:
    data = build_upk()
    sound_format = upk_format()
    assert sound_format.sounds is not None
    with pytest.raises(ReadCancelled):
        sound_format.sounds(io.BytesIO(data), len(data), cancelled=lambda: True)

    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert listing.sounds
    assert sound_format.open_sound is not None
    with pytest.raises(ReadCancelled):
        with sound_format.open_sound(
            io.BytesIO(data), listing.sounds[0], cancelled=lambda: True
        ):
            pass


@pytest.mark.parametrize("compression", ["none", "zlib"])
def test_truncated_package_is_refused(compression: str) -> None:
    data = build_upk(compression=compression)
    with pytest.raises(MalformedFormat):
        read_package(io.BytesIO(data[:-1]), len(data) - 1)


@pytest.mark.parametrize("version", [0, 490, 901])
def test_unsupported_package_versions_are_refused(version: int) -> None:
    data = bytearray(build_upk())
    struct.pack_into("<H", data, 4, version)
    with pytest.raises(UnsupportedFormat):
        read_package(io.BytesIO(data), len(data))


def test_lzx_package_compression_is_refused() -> None:
    data = bytearray(build_upk())
    struct.pack_into("<I", data, 100, 4)
    with pytest.raises(UnsupportedFormat):
        read_package(io.BytesIO(data), len(data))


def test_corrupt_compressed_block_never_lists_a_sound() -> None:
    data = bytearray(build_upk(compression="zlib"))
    _logical, output_size, stored, _stored_size = struct.unpack_from("<IIII", data, 108)
    block_count = (output_size + 1023) // 1024
    payload_at = stored + 16 + block_count * 8
    data[payload_at] ^= 0xFF
    sound_format = upk_format()
    assert sound_format.sounds is not None
    try:
        listing = sound_format.sounds(io.BytesIO(data), len(data))
    except MalformedFormat, UnsupportedFormat:
        return
    assert listing.sounds == ()


def test_external_bulk_data_returns_references_without_hiding_inline_sound() -> None:
    data = build_upk(external_sounds=2)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert [sound.key for sound in listing.sounds] == ["Wave"]
    assert listing.problems == ()
    assert len(listing.references) == 2
    assert all(reference.owner == "" for reference in listing.references)


@pytest.mark.parametrize(
    ("version", "byte_enum"),
    [(700, True), (594, True), (594, False)],
)
def test_byte_property_enum_layouts_preserve_exact_ogg(
    version: int, byte_enum: bool
) -> None:
    ogg = synthetic_ogg(12000)
    data = build_upk(
        ogg,
        version=version,
        byte_property=True,
        byte_enum=byte_enum,
    )
    source = io.BytesIO(data)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(source, len(data))
    assert len(listing.sounds) == 1
    sound = listing.sounds[0]
    assert isinstance(sound, UPKSound)
    assert sound.package.read(source, sound.data_offset, sound.data_size) == ogg
    assert sound_format.open_sound is not None
    with sound_format.open_sound(io.BytesIO(data), sound) as reader:
        assert tuple(reader.blocks())


def test_listing_does_not_decode_audio_only_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = build_upk(b"OggS" + bytes(8192), compression="zlib", block_size=256)
    package = read_package(io.BytesIO(data), len(data))
    total_blocks = sum(len(chunk.blocks) for chunk in package.chunks)
    decoded: list[int] = []

    def observe(
        method: str, payload: bytes, expected: int, prefix: int | None = None
    ) -> bytes:
        decoded.append(expected)
        return decode_block(method, payload, expected, prefix)

    monkeypatch.setattr(upk_container, "decode_block", observe)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert listing.sounds
    assert len(decoded) < total_blocks


def test_name_character_budget_is_enforced_while_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(upk_container, "MAX_NAME_CHARS", 8)
    data = build_upk()
    with pytest.raises(UnsupportedFormat, match="name table"):
        read_package(io.BytesIO(data), len(data))


def test_package_block_entry_budget_is_enforced_before_block_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(upk_container, "MAX_BLOCK_ENTRIES", 2)
    data = build_upk(compression="zlib", block_size=256)
    with pytest.raises(UnsupportedFormat, match="block table"):
        read_package(io.BytesIO(data), len(data))


def test_sound_path_limit_refuses_package() -> None:
    data = build_upk(outer_chain=("A" * 600, "B" * 600))
    sound_format = upk_format()
    assert sound_format.sounds is not None
    with pytest.raises(UnsupportedFormat, match="sound path exceeds supported limit"):
        sound_format.sounds(io.BytesIO(data), len(data))


def test_sound_export_limit_refuses_package(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.upk.MAX_SOUND_EXPORTS", 1
    )
    data = build_upk(duplicate=True)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    with pytest.raises(UnsupportedFormat, match="more sounds than the supported limit"):
        sound_format.sounds(io.BytesIO(data), len(data))


def test_non_sound_with_broken_outer_chain_is_ignored() -> None:
    data = build_upk(broken_non_sound_outer=True)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert [sound.key for sound in listing.sounds] == ["Wave"]
    assert listing.problems == ()


def test_empty_package_has_no_sound() -> None:
    source = io.BytesIO(build_upk(include_sound=False))
    package = read_package(source, len(source.getvalue()))
    assert package.exports
    sound_format = upk_format()
    assert sound_format.sounds is not None
    data = build_upk(include_sound=False)
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert listing.sounds == ()


def test_duplicate_sound_paths_are_reported_not_listed() -> None:
    data = build_upk(duplicate=True)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert listing.sounds == ()
    assert any("Duplicate" in str(problem.error) for problem in listing.problems)


@pytest.mark.parametrize("data", [b"", b"not an upk", b"\x00" * 128])
def test_invalid_package_is_refused(data: bytes) -> None:
    with pytest.raises(MalformedFormat):
        read_package(io.BytesIO(data), len(data))


@pytest.mark.parametrize(
    ("licensee", "error_type"),
    [(0, MalformedFormat), (7, UnsupportedFormat)],
)
def test_malformed_package_table_is_classified_by_licensee(
    licensee: int, error_type: type[Exception]
) -> None:
    data = bytearray(build_upk(licensee=licensee))
    struct.pack_into("<i", data, 32, len(data) + 1)
    with pytest.raises(error_type):
        read_package(io.BytesIO(data), len(data))


@pytest.mark.parametrize(
    ("licensee", "error_type"),
    [(0, MalformedFormat), (7, UnsupportedFormat)],
)
def test_duplicate_sound_problem_is_classified_by_licensee(
    licensee: int, error_type: type[Exception]
) -> None:
    data = build_upk(duplicate=True, licensee=licensee)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert listing.sounds == ()
    assert any(isinstance(problem.error, error_type) for problem in listing.problems)


@pytest.mark.parametrize(
    ("licensee", "error_type"),
    [(0, MalformedFormat), (7, UnsupportedFormat)],
)
def test_package_read_failure_while_staging_is_classified_by_licensee(
    licensee: int, error_type: type[Exception], monkeypatch: pytest.MonkeyPatch
) -> None:
    data = build_upk(synthetic_ogg(12000), licensee=licensee)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    sound = listing.sounds[0]
    assert isinstance(sound, UPKSound)

    def fail_read(*_args: object) -> bytes:
        raise MalformedFormat("package block failed")

    monkeypatch.setattr(sound.package, "read", fail_read)
    assert sound_format.open_sound is not None
    with pytest.raises(error_type):
        with sound_format.open_sound(io.BytesIO(data), sound):
            pass


def test_nonzero_licensee_package_still_reads_sound() -> None:
    data = build_upk(synthetic_ogg(12000), licensee=7)
    sound_format = upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    assert [sound.key for sound in listing.sounds] == ["Wave"]
    assert listing.problems == ()
    assert sound_format.open_sound is not None
    with sound_format.open_sound(io.BytesIO(data), listing.sounds[0]) as reader:
        assert tuple(reader.blocks())
