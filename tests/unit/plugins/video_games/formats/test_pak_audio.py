from __future__ import annotations

import io

import pytest

from muteinous.core.audio.limits import LIMIT_RANGES, AudioLimits
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.pak import PakSound, pak_format
from tests.support.pak import PakFixtureEntry, build_pak, build_v11_pak


def _format() -> AudioFormat:
    def open_audio(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("listing must not open an inner decoder")

    return AudioFormat(
        "synthetic",
        frozenset({".aud"}),
        3,
        lambda head: head.startswith(b"AUD"),
        open_audio,  # type: ignore[arg-type]
    )


def test_pak_format_lists_audio_by_content_and_preserves_entry_identity() -> None:
    data = b"AUDsynthetic sound"
    packed = build_pak((PakFixtureEntry("folder/voice.aud", data),), version=5)
    stream = io.BytesIO(packed)
    fmt = pak_format((_format(),))

    assert fmt.sounds is not None
    listing = fmt.sounds(stream, len(packed))

    assert len(listing.sounds) == 1
    sound = listing.sounds[0]
    assert isinstance(sound, PakSound)
    assert sound.key == "folder/voice.aud"
    assert sound.offset == 0
    assert sound.size == len(packed)
    assert not sound.extents


def test_v11_compressed_audio_listing_and_copy_work_without_hash_on_head() -> None:
    content = b"AUD" + b"short payload" * 4
    packed = build_v11_pak("voice.raw", content, method="Zlib", block_size=5)
    stream = io.BytesIO(packed)
    fmt = pak_format((_format(),))
    assert fmt.sounds is not None

    listing = fmt.sounds(stream, len(packed))
    assert len(listing.sounds) == 1
    sound = listing.sounds[0]
    output = io.BytesIO()
    assert fmt.copy_entry is not None
    fmt.copy_entry(stream, sound, output.write)

    assert output.getvalue() == content


def test_pak_declared_sound_size_limit_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(LIMIT_RANGES, "max_sound_bytes", (1, 100))
    packed = build_pak((PakFixtureEntry("voice.raw", b"AUD" + bytes(20)),))
    fmt = pak_format(
        (_format(),),
        AudioLimits(max_sound_bytes=8),
    )
    assert fmt.sounds is not None

    listing = fmt.sounds(io.BytesIO(packed), len(packed))

    assert not listing.sounds
    assert listing.problems
