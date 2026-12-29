from io import BytesIO

import pytest

from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.wwise_chain import (
    list_wwise_chain,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.wwise import build_wem


def test_chain_listing_has_ordinal_identity_and_skips_optional_zero_pad() -> None:
    first = build_wem()
    second = build_wem(b"\x01\x00\x02\x00")
    # Add a harmless odd RIFF payload byte by extending the Wwise data chunk.
    odd = bytearray(first)
    odd.extend(b"\0")
    odd[4:8] = (int.from_bytes(odd[4:8], "little") + 1).to_bytes(4, "little")
    source = bytes(odd) + b"\0" + second
    listing = list_wwise_chain(BytesIO(source), len(source))
    assert [(sound.key, sound.offset, sound.size) for sound in listing.sounds] == [
        ("0", 0, len(odd)),
        ("1", len(odd) + 1, len(second)),
    ]


@pytest.mark.parametrize(
    "value",
    [
        build_wem() + build_wem()[:-1],
        build_wem() + b"trailing",
        b"RIFX" + build_wem()[4:] + build_wem(),
    ],
)
def test_invalid_chain_is_refused_as_a_whole(value: bytes) -> None:
    with pytest.raises((MalformedFormat, UnsupportedFormat)):
        list_wwise_chain(BytesIO(value), len(value))


def test_content_recognition_claims_chain_but_preserves_single_wem() -> None:
    formats = audio_formats()
    single = build_wem()
    chain = single + build_wem()
    assert (
        next(kind.id for kind in formats if kind.matches_head(single[: kind.head_size]))
        == "wem"
    )
    chain_kind = next(kind for kind in formats if kind.id == "wwise-chain")
    assert chain_kind.matches_stream is not None
    assert not chain_kind.matches_stream(
        BytesIO(single), single[: chain_kind.head_size]
    )
    assert chain_kind.matches_stream(BytesIO(chain), chain[: chain_kind.head_size])
    assert chain_kind.matches_head(chain[: chain_kind.head_size]) is False


def test_listing_observes_cancellation() -> None:
    value = build_wem() + build_wem()
    with pytest.raises(ReadCancelled):
        list_wwise_chain(BytesIO(value), len(value), cancelled=lambda: True)
