import io
import struct

import pytest

from muteinous.plugins.video_games.formats.audio.opus_packets import (
    OPUS_PACKETS_FORMAT,
)
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.opus_packets import aligned_file, clip, opus_packets


@pytest.mark.parametrize("channels", [1, 2])
def test_listing_and_decoding_aligned_clips(channels: int) -> None:
    packets = opus_packets(channels=channels)
    first = clip(packets)
    second = clip(opus_packets(channels=channels))
    raw = aligned_file(first, second, gap=b"\x91")
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    sounds = listing(io.BytesIO(raw), len(raw)).sounds
    assert [sound.key for sound in sounds] == [str(sound.offset) for sound in sounds]
    assert len(sounds) == 2
    reader = OPUS_PACKETS_FORMAT.open(io.BytesIO(first), len(first))
    assert reader.info.channels == channels
    blocks = list(reader.blocks())
    assert sum(map(len, blocks)) == reader.info.frames * reader.info.frame_bytes
    assert any(any(block) for block in blocks)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(clip(opus_packets()[:7]), id="fewer-than-eight-packets"),
        pytest.param(
            clip([bytes([packet[0] | 3]) + packet[1:] for packet in opus_packets()]),
            id="multi-frame-toc",
        ),
        pytest.param(
            clip([b"\0", *opus_packets()[1:]]),
            id="packet-shorter-than-two-bytes",
        ),
        pytest.param(
            clip([opus_packets()[0][:1] + bytes(1276), *opus_packets()[1:]]),
            id="packet-longer-than-1276-bytes",
        ),
        pytest.param(
            clip(
                opus_packets()[:-1]
                + [bytes([opus_packets()[-1][0] ^ 8]) + opus_packets()[-1][1:]]
            ),
            id="toc-changes",
        ),
        pytest.param(clip(opus_packets(), terminated=False), id="unterminated"),
        pytest.param(
            clip(opus_packets())
            + b"\x01"
            + bytes((-len(clip(opus_packets())) - 1) % 128),
            id="nonzero-padding",
        ),
        pytest.param(bytes(256), id="zero-filled"),
        pytest.param(b"\x10\x00" * 128, id="constant-uint16"),
    ],
)
def test_listing_refuses_invalid_first_clip(data: bytes) -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    valid = clip(opus_packets())
    assert len(listing(io.BytesIO(valid), len(valid)).sounds) == 1
    assert not listing(io.BytesIO(data), len(data)).sounds


def test_listing_finds_clip_after_long_nonclip_region() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    first = clip(opus_packets())
    noise = b"\x10\x00" * 230_400
    second = clip(opus_packets(channels=2))
    prefix = first + bytes((-len(first)) % 128)
    raw = prefix + noise + second
    offset = len(raw) - len(second)
    sounds = listing(io.BytesIO(raw), len(raw)).sounds
    assert [(sound.key, sound.offset, sound.size) for sound in sounds] == [
        ("0", 0, len(first)),
        (str(offset), offset, len(second)),
    ]


def test_head_match_requires_visible_clip_evidence() -> None:
    head_check = OPUS_PACKETS_FORMAT.matches_head
    unterminated = clip(opus_packets(), terminated=False)
    assert not head_check(unterminated)

    terminated = clip([b"\xf8\x00"] * 8)
    assert head_check(terminated)
    nonzero_padding = terminated + b"\x01" + bytes((-len(terminated) - 1) % 128)
    assert not head_check(nonzero_padding)

    constant = b"\x10\x00" * (OPUS_PACKETS_FORMAT.head_size // 2 + 10)
    assert not head_check(constant)

    varying = b"".join(
        struct.pack("<h", 2) + bytes((0xF8, index & 0xFF))
        for index in range(OPUS_PACKETS_FORMAT.head_size // 4 + 1)
    )
    assert len(varying) > OPUS_PACKETS_FORMAT.head_size
    assert head_check(varying)


def test_reader_requires_exact_clip_bytes() -> None:
    data = clip(opus_packets())
    with pytest.raises(MalformedFormat):
        OPUS_PACKETS_FORMAT.open(io.BytesIO(data + b"x"), len(data) + 1)
    with pytest.raises(MalformedFormat):
        OPUS_PACKETS_FORMAT.open(io.BytesIO(data[:-1]), len(data) - 1)


def test_reader_rejects_decoded_frame_count_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import muteinous.plugins.video_games.formats.audio.opus_packets as module

    data = clip(opus_packets())
    reader = OPUS_PACKETS_FORMAT.open(io.BytesIO(data), len(data))
    monkeypatch.setattr(module, "decode_packet", lambda *_args: [])

    with pytest.raises(MalformedFormat):
        list(reader.blocks())


def test_listing_cancellation_and_clip_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    with pytest.raises(ReadCancelled):
        listing(io.BytesIO(bytes(128)), 128, cancelled=lambda: True)
    import muteinous.plugins.video_games.formats.audio.opus_packets as module

    monkeypatch.setattr(module, "MAX_CLIPS", 1)
    raw = aligned_file(clip(opus_packets()), clip(opus_packets()))
    with pytest.raises(UnsupportedFormat):
        listing(io.BytesIO(raw), len(raw))


def test_registration_is_last_content_only() -> None:
    formats = audio_formats()
    assert formats[-1] is OPUS_PACKETS_FORMAT
    assert not OPUS_PACKETS_FORMAT.suffixes
    assert OPUS_PACKETS_FORMAT.matches_head(
        clip(opus_packets())[: OPUS_PACKETS_FORMAT.head_size]
    )
