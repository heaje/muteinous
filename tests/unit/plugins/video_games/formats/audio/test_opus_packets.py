import io
import random
from collections.abc import Callable, Iterator
from typing import BinaryIO

import numpy as np
import pytest

from muteinous.plugins.video_games.formats.audio.opus_packets import (
    OPUS_PACKETS_FORMAT,
)
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.errors import (
    DecodeFailed,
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
    result = listing(io.BytesIO(raw), len(raw))
    assert [problem.key for problem in result.problems] == ["mostly-unread"]


@pytest.mark.parametrize("extra", [0, 1], ids=["exactly-half", "below-half"])
def test_listing_reports_only_when_less_than_half_is_covered(extra: int) -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    clips = aligned_file(clip(opus_packets()), clip(opus_packets()))
    complete = listing(io.BytesIO(clips), len(clips))
    covered = sum(
        (sound.offset + sound.size + 127) // 128 * 128 - sound.offset
        for sound in complete.sounds
    )
    raw = clips + bytes(2 * covered + extra - len(clips))

    result = listing(io.BytesIO(raw), len(raw))

    assert len(result.sounds) == 2
    if extra:
        assert [problem.key for problem in result.problems] == ["mostly-unread"]
        assert "not known" in str(result.problems[0].error)
    else:
        assert result.problems == ()


def test_listing_reports_unread_damage_and_keeps_later_clips() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    packets = opus_packets(count=48)
    damaged = bytearray(clip(packets))
    offset = sum(2 + len(packet) for packet in packets[:40])
    damaged[offset : offset + 2] = b"\0\0"
    raw = aligned_file(bytes(damaged), clip(opus_packets()))
    result = listing(io.BytesIO(raw), len(raw))
    assert len(result.sounds) == 1
    assert [problem.key for problem in result.problems] == [
        "unread-packets",
        "mostly-unread",
    ]


def test_long_unread_run_is_counted_once() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    raw = clip(opus_packets(count=300), terminated=False)
    result = listing(io.BytesIO(raw), len(raw))
    assert [problem.key for problem in result.problems] == [
        "unread-packets",
        "mostly-unread",
    ]
    assert "(places: 1)" in str(result.problems[0].error)


def test_listing_reports_short_damaged_piece_with_known_configuration() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    packets = opus_packets(count=20)
    damaged = bytearray(clip(packets, terminated=False))
    position = sum(2 + len(packet) for packet in packets[:4])
    damaged[position : position + 2] = b"\0\0"
    raw = aligned_file(clip(opus_packets()), bytes(damaged))

    result = listing(io.BytesIO(raw), len(raw))

    assert len(result.sounds) == 1
    assert "unread-packets" in [problem.key for problem in result.problems]
    unread = next(
        problem.error for problem in result.problems if problem.key == "unread-packets"
    )
    assert "not censored" in str(unread)


def test_listing_reports_12_packet_damaged_piece() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    first = clip(opus_packets())
    short = clip(opus_packets(count=12), terminated=False)
    raw = aligned_file(
        first, b"\x93" * 200 + short + b"\x00" * 100, clip(opus_packets())
    )
    result = listing(io.BytesIO(raw), len(raw))
    assert len(result.sounds) == 2
    assert [problem.key for problem in result.problems] == ["unread-packets"]
    assert "(places: 1)" in str(result.problems[0].error)


def test_piece_under_eight_packets_is_not_reported() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    first = clip(opus_packets())
    short = clip(opus_packets(count=7), terminated=False)
    raw = aligned_file(first, short)

    result = listing(io.BytesIO(raw), len(raw))

    assert len(result.sounds) == 1
    assert result.problems == ()


@pytest.mark.parametrize(
    "multi_frame", [False, True], ids=["single-frame", "multi-frame"]
)
def test_listing_reports_off_boundary_shorter_packet_chain(
    multi_frame: bool,
) -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    packets = opus_packets(count=16)
    if multi_frame:
        packets = [bytes((packet[0] | 1,)) + packet[1:] for packet in packets]
    packets = [
        packet[:1] + bytes((index,)) + packet[2:]
        for index, packet in enumerate(packets)
    ]
    prefix = clip(opus_packets())
    prefix += bytes((-len(prefix)) % 128)
    piece = b"x" + clip(packets)
    raw = prefix + piece + bytes((-len(prefix + piece)) % 128)

    result = listing(io.BytesIO(raw), len(raw))

    assert len(result.sounds) == 1
    assert "unread-packets" in [problem.key for problem in result.problems]


@pytest.mark.parametrize(
    ("packet_count", "reported", "identical"),
    [(2, False, False), (3, True, False), (4, True, False), (4, True, True)],
    ids=["below-minimum", "minimum", "longer-short-clip", "identical-packets"],
)
def test_listing_reports_complete_aligned_short_clip(
    packet_count: int, reported: bool, identical: bool
) -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    packets = opus_packets(count=packet_count)
    if identical:
        packets = [packets[0]] * packet_count
    else:
        packets = [
            packet[:1] + bytes((index,)) + packet[2:]
            for index, packet in enumerate(packets)
        ]
    raw = aligned_file(clip(opus_packets()), clip(packets))

    result = listing(io.BytesIO(raw), len(raw))

    assert len(result.sounds) == 1
    assert (
        "unread-short-clips" in [problem.key for problem in result.problems]
    ) is reported
    if not reported:
        assert result.problems == ()
        return
    assert [problem.key for problem in result.problems] == ["unread-short-clips"]
    assert "(clips: 1)" in str(result.problems[0].error)
    assert "not censored" in str(result.problems[0].error)


@pytest.mark.parametrize(
    "kind",
    [
        "random",
        "small-int16",
        "quiet-pcm-4",
        "quiet-pcm-32",
        "quiet-pcm-dc",
        "correlated-pcm",
        "utf16",
        "zeros",
    ],
)
def test_non_audio_gaps_do_not_report_skipped_opus(kind: str) -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    rng = np.random.default_rng(385)
    if kind == "random":
        gap = random.Random(385).randbytes(128 * 1024)
    elif kind == "small-int16":
        table = np.asarray([-3, -1, 0, 1, 2, 4, 7], dtype="<i2")
        gap = np.resize(table, 64 * 1024).tobytes()
    elif kind.startswith("quiet-pcm"):
        level = 4 if kind.endswith("4") else 32
        offset = 2_000 if kind.endswith("dc") else 0
        values = rng.normal(offset, level, 32 * 1024).clip(-32768, 32767).astype("<i2")
        gap = np.column_stack((values, values[::-1])).tobytes()
    elif kind == "correlated-pcm":
        values = rng.normal(0, 80, 32 * 1024)
        values = np.convolve(values, np.ones(31) / 31, mode="same")
        samples = np.rint(values * 10).astype("<i2")
        gap = np.column_stack((samples, samples)).tobytes()
    elif kind == "utf16":
        gap = ("Synthetic text without audio. " * 1024).encode("utf-16-le")
    else:
        gap = bytes(128 * 1024)
    packets = [
        b"\xf8" + index.to_bytes(2, "little") + bytes(61) for index in range(2_000)
    ]
    sound = clip(packets)
    raw = sound + bytes((-len(sound)) % 128) + gap
    raw += bytes((-len(raw)) % 128) + sound

    result = listing(io.BytesIO(raw), len(raw))

    assert len(result.sounds) == 2
    assert result.problems == ()


def test_variant_clip_at_eof_is_reported() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    packets = [
        bytes((packet[0] | 1,)) + packet[1:] for packet in opus_packets(count=40)
    ]
    first = clip(opus_packets())
    raw = first + bytes((-len(first)) % 128) + clip(packets)
    result = listing(io.BytesIO(raw), len(raw))
    assert [problem.key for problem in result.problems] == [
        "unread-variants",
        "mostly-unread",
    ]
    assert "(clips: 1)" in str(result.problems[0].error)


def test_unaligned_strict_run_is_reported() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    first = clip(opus_packets())
    prefix = first + bytes((-len(first)) % 128)
    unaligned = clip(opus_packets(count=40))
    middle = b"x" + unaligned
    middle += bytes((-len(prefix + middle)) % 128)
    raw = prefix + middle + clip(opus_packets())
    result = listing(io.BytesIO(raw), len(raw))
    assert len(result.sounds) == 2
    assert [problem.key for problem in result.problems] == [
        "unread-packets",
        "mostly-unread",
    ]


def test_identical_two_byte_packets_between_clips_are_not_reported() -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    first = clip(opus_packets())
    repeated = b"\x02\x00\x00\x00" * 40
    raw = aligned_file(first, repeated, clip(opus_packets()))

    result = listing(io.BytesIO(raw), len(raw))

    assert len(result.sounds) == 2
    assert result.problems == ()


@pytest.mark.parametrize("variant", ["multi-frame", "changing-toc"])
def test_listing_reports_complete_variant_clips(variant: str) -> None:
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    packets = opus_packets()
    if variant == "multi-frame":
        packets = [bytes((packet[0] | 1,)) + packet[1:] for packet in packets]
    else:
        packets[-1] = bytes((packets[-1][0] ^ 8,)) + packets[-1][1:]
    raw = aligned_file(clip(opus_packets()), clip(packets), clip(opus_packets()))
    result = listing(io.BytesIO(raw), len(raw))
    assert len(result.sounds) == 2
    assert [problem.key for problem in result.problems] == ["unread-variants"]


def test_head_match_is_a_packet_prefilter() -> None:
    head_check = OPUS_PACKETS_FORMAT.matches_head
    assert head_check(clip(opus_packets(), terminated=False))
    assert not head_check(clip(opus_packets()[:7], terminated=False))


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

    with pytest.raises(DecodeFailed):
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


def test_cancellation_during_unread_region_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import muteinous.plugins.video_games.formats.audio.opus_packets as module

    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    original = module._chain_offsets
    searching = False

    def observed_chain(
        stream: BinaryIO,
        start: int,
        end: int,
        count: int,
        *,
        strict: bool,
        toc_lookup: np.ndarray | None = None,
        alignment: int | None = None,
        cancelled: Callable[[], bool] | None,
    ) -> Iterator[int]:
        nonlocal searching
        searching = True
        yield from original(
            stream,
            start,
            end,
            count,
            strict=strict,
            toc_lookup=toc_lookup,
            alignment=alignment,
            cancelled=cancelled,
        )

    monkeypatch.setattr(module, "_chain_offsets", observed_chain)
    raw = aligned_file(clip(opus_packets()), bytes(512))
    with pytest.raises(ReadCancelled):
        listing(
            io.BytesIO(raw),
            len(raw),
            cancelled=lambda: searching,
        )


def test_registration_is_last_content_only() -> None:
    formats = audio_formats()
    assert formats[-1] is OPUS_PACKETS_FORMAT
    assert not OPUS_PACKETS_FORMAT.suffixes
    assert OPUS_PACKETS_FORMAT.matches_head(
        clip(opus_packets())[: OPUS_PACKETS_FORMAT.head_size]
    )
