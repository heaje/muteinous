from __future__ import annotations

import pytest

from muteinous.plugins.video_games.formats.audio.decoded import (
    is_vgmstream_native_encoding,
)


@pytest.mark.parametrize(
    "encoding",
    [
        "wwise-vorbis",
        "fsb-ima-adpcm",
        "fmod-pcm",
        "unity-atrac9",
        "isb-ima-adpcm",
        "sead-pcm16",
    ],
)
def test_vgmstream_reader_encoding_prefixes(encoding: str) -> None:
    assert is_vgmstream_native_encoding(encoding)


@pytest.mark.parametrize(
    "encoding",
    ["wav-pcm-s16", "wav-extensible-pcm-s16", "ast-pcm16", "vorbis", "mp3"],
)
def test_non_vgmstream_encoding_does_not_match(encoding: str) -> None:
    assert not is_vgmstream_native_encoding(encoding)
