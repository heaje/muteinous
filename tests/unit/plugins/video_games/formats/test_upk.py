import io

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
