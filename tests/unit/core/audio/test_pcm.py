import math
import struct
from collections.abc import Iterator
from typing import cast

import pytest

from muteinous.core.audio.pcm import (
    BLOCK_FRAMES,
    CensorSpan,
    Curve,
    PCMFormat,
    Representation,
    beep_spans,
    censor_blocks,
    censor_spans,
    reverse_spans,
)
from muteinous.core.audio.wav import WaveStorage

pytestmark = pytest.mark.portable


@pytest.mark.parametrize("representation", ["u8", "s16", "s24", "s32", "f32", "f64"])
@pytest.mark.parametrize("style", ["beep", "reverse"])
def test_beep_and_reverse_core_representations(
    representation: Representation, style: str
) -> None:
    info = PCMFormat(8, 2, representation, 8)
    width = info.width
    raw = b"".join(
        (
            bytes([128 + frame, 128 - frame])
            if representation == "u8"
            else struct.pack("<f" if representation == "f32" else "<d", frame / 16)
            + struct.pack("<f" if representation == "f32" else "<d", -frame / 16)
            if representation in ("f32", "f64")
            else b"".join(
                value.to_bytes(width, "little", signed=True)
                for value in (frame, -frame)
            )
        )
        for frame in range(8)
    )
    span = CensorSpan(0.25, 0.25, 0.75, 0.75)
    blocks = [raw[: info.frame_bytes * 3], raw[info.frame_bytes * 3 :]]
    if style == "beep":
        actual = b"".join(beep_spans(info, blocks, [span], frequency=1.0, level=0.5))
    else:
        actual = b"".join(
            reverse_spans(
                info,
                blocks,
                [span],
                read_frames=lambda start, count: raw[
                    start * info.frame_bytes : (start + count) * info.frame_bytes
                ],
            )
        )
    frames = [
        actual[i : i + info.frame_bytes]
        for i in range(0, len(actual), info.frame_bytes)
    ]
    assert frames[:2] == [
        raw[: info.frame_bytes],
        raw[info.frame_bytes : 2 * info.frame_bytes],
    ]
    assert frames[6:] == [
        raw[6 * info.frame_bytes : 7 * info.frame_bytes],
        raw[7 * info.frame_bytes :],
    ]
    if style == "reverse":
        assert frames[2:6] == [
            raw[i * info.frame_bytes : (i + 1) * info.frame_bytes] for i in (5, 4, 3, 2)
        ]
    else:
        for frame in range(2, 6):
            sample = frames[frame][:width]
            if representation.startswith("f"):
                value = struct.unpack(
                    "<f" if representation == "f32" else "<d", sample
                )[0]
                assert value == pytest.approx(
                    0.5 * math.sin(2 * math.pi * (frame - 2) / 8)
                )
            else:
                scale = {"u8": 127, "s16": 32767, "s24": 8388607, "s32": 2147483647}[
                    representation
                ]
                got = int.from_bytes(
                    sample, "little", signed=representation != "u8"
                ) - (128 if representation == "u8" else 0)
                assert got == round(
                    0.5 * math.sin(2 * math.pi * (frame - 2) / 8) * scale
                )


def test_reverse_preserves_nan_payload_inside_core_and_block_shapes() -> None:
    info = PCMFormat(8, 1, "f32", 8)
    nan = bytes.fromhex("4523c17f")
    samples = [struct.pack("<f", value) for value in range(8)]
    samples[3] = nan
    raw = b"".join(samples)
    span = CensorSpan(0.25, 0.25, 0.75, 0.75)
    blocks = [raw[:8], raw[8:16], raw[16:]]

    def reader(start: int, count: int) -> bytes:
        return raw[start * info.frame_bytes : (start + count) * info.frame_bytes]

    result = list(reverse_spans(info, blocks, [span], read_frames=reader))
    assert [len(block) for block in result] == [len(block) for block in blocks]
    output = b"".join(result)
    assert output == b"".join(reverse_spans(info, [raw], [span], read_frames=reader))
    assert output[4 * 4 : 5 * 4] == nan
    assert output[2 * 4 : 6 * 4] == b"".join(samples[i] for i in (5, 4, 3, 2))


def test_beep_fade_is_complementary_and_low_rate_is_refused() -> None:
    info = PCMFormat(16, 1, "s16", 16)
    raw = struct.pack("<h", 12000) * 16
    span = CensorSpan(0.0, 0.25, 0.75, 1.0)
    output = b"".join(
        beep_spans(
            info, [raw], [span], frequency=1, level=0.5, fade=0.25, curve="linear"
        )
    )
    for frame, fraction in ((1, 0.75), (3, 0.25), (12, 0.25), (14, 0.75)):
        original_gain, tone_gain = fraction, 1 - fraction
        tone = 0.5 * math.sin(2 * math.pi * frame / 16)
        expected = round(12000 * original_gain + 32767 * tone * tone_gain)
        assert (
            abs(struct.unpack("<h", output[frame * 2 : frame * 2 + 2])[0] - expected)
            <= 1
        )
    with pytest.raises(ValueError):
        list(
            beep_spans(
                PCMFormat(2, 1, "s16", 16), [raw], [span], frequency=1, level=0.5
            )
        )


def test_reverse_fades_both_margins_with_independent_expected_frames() -> None:
    info = PCMFormat(12, 1, "s16", 12)
    values = [1000 + 700 * frame for frame in range(info.frames)]
    raw = b"".join(struct.pack("<h", value) for value in values)
    span = CensorSpan(1 / 12, 5 / 12, 7 / 12, 11 / 12)
    actual = b"".join(
        reverse_spans(
            info,
            [raw],
            [span],
            read_frames=lambda start, count: raw[start * 2 : (start + count) * 2],
            fade=4 / 12,
            curve="linear",
        )
    )
    actual_values = [
        struct.unpack("<h", actual[i * 2 : i * 2 + 2])[0] for i in range(12)
    ]
    assert actual_values[0] == values[0]
    assert actual_values[11] == values[11]
    assert actual_values[1] == values[1]
    assert actual_values[10] == values[10]
    for frame, fraction in (
        (2, 0.75),
        (3, 0.5),
        (4, 0.25),
        (7, 0.25),
        (8, 0.5),
        (9, 0.75),
    ):
        mirror = 11 - frame
        expected = round(values[frame] * fraction + values[mirror] * (1 - fraction))
        assert actual_values[frame] == expected
    assert actual_values[5:7] == [values[6], values[5]]
    assert actual_values[0] == values[0] and actual_values[11] == values[11]


@pytest.mark.parametrize("style", ["beep", "reverse"])
def test_region_buffering_is_split_independent_and_keeps_block_sizes(
    style: str,
) -> None:
    info = PCMFormat(20, 1, "s16", 14)
    raw = b"".join(struct.pack("<h", 100 + 97 * frame) for frame in range(14))
    spans = (
        CensorSpan(1 / 20, 2 / 20, 7 / 20, 8 / 20),
        CensorSpan(11 / 20, 11 / 20, 12 / 20, 12 / 20),
    )
    blocks = [raw[i : i + 4] for i in range(0, len(raw), 4)]

    def render(items: list[bytes]) -> Iterator[bytes]:
        if style == "beep":
            return beep_spans(info, items, spans, frequency=2, level=0.5)
        return reverse_spans(
            info,
            items,
            spans,
            read_frames=lambda start, count: raw[start * 2 : (start + count) * 2],
        )

    split = list(render(blocks))
    whole = b"".join(render([raw]))
    assert b"".join(split) == whole
    assert [len(block) for block in split] == [len(block) for block in blocks]


def test_beep_yields_each_block_before_requesting_the_next_inside_region() -> None:
    info = PCMFormat(8, 1, "s16", 6)
    blocks = [struct.pack("<h", frame) * 2 for frame in range(0, 6, 2)]
    events: list[str] = []

    def source() -> Iterator[bytes]:
        for index, block in enumerate(blocks):
            events.append(f"read:{index}")
            yield block

    output = beep_spans(
        info, source(), [CensorSpan(0, 0, 0.75, 0.75)], frequency=1, level=0.5
    )
    for index in range(3):
        assert next(output)
        events.append(f"yield:{index}")
        assert events == [
            event
            for item in range(index + 1)
            for event in (f"read:{item}", f"yield:{item}")
        ]


def test_reverse_reads_bounded_mirrors_and_yields_before_next_input_block() -> None:
    info = PCMFormat(10, 1, "s16", BLOCK_FRAMES * 3)
    raw = b"".join(struct.pack("<h", frame % 32768) for frame in range(info.frames))
    blocks = [
        raw[index : index + BLOCK_FRAMES * 2]
        for index in range(0, len(raw), BLOCK_FRAMES * 2)
    ]
    events: list[str] = []

    def source() -> Iterator[bytes]:
        for index, block in enumerate(blocks):
            events.append(f"read:{index}")
            yield block

    read_sizes: list[int] = []

    def read_frames(start: int, count: int) -> bytes:
        events.append(f"frames:{start}:{count}")
        read_sizes.append(count)
        return raw[start * 2 : (start + count) * 2]

    output = reverse_spans(
        info,
        source(),
        [CensorSpan(0, 0, info.frames / info.rate, info.frames / info.rate)],
        read_frames=read_frames,
    )
    results = []
    for index in range(len(blocks)):
        results.append(next(output))
        assert events[2 * index] == f"read:{index}"
        assert (
            events[2 * index + 1]
            == f"frames:{info.frames - (index + 1) * BLOCK_FRAMES}:{BLOCK_FRAMES}"
        )
    expected = b"".join(
        raw[i * 2 : (i + 1) * 2] for i in range(info.frames - 1, -1, -1)
    )
    assert b"".join(results) == expected
    assert max(read_sizes) <= BLOCK_FRAMES
    assert all(count == len(block) // 2 for count, block in zip(read_sizes, blocks))


def test_reverse_rejects_wrong_frame_reader_length() -> None:
    info = PCMFormat(8, 1, "s16", 4)
    span = CensorSpan(0, 0, 0.5, 0.5)
    with pytest.raises(ValueError, match="frame reader"):
        list(
            reverse_spans(
                info, [bytes(8)], [span], read_frames=lambda _start, _count: b""
            )
        )


def test_equal_power_beep_clamps_and_reverse_merges_touching_spans() -> None:
    info = PCMFormat(8, 1, "s16", 8)
    raw = struct.pack("<h", 32767) * 8
    span = CensorSpan(0, 0.25, 0.75, 1)
    output = b"".join(
        beep_spans(
            info, [raw], [span], frequency=1, level=1, fade=0.25, curve="equal_power"
        )
    )
    assert struct.unpack("<h", output[2:4])[0] == 32767
    assert output[:2] == raw[:2]
    assert output[-2:] == raw[-2:]

    samples = [struct.pack("<h", value) for value in range(8)]
    first = CensorSpan(1 / 8, 1 / 8, 2 / 8, 2 / 8)
    second = CensorSpan(2 / 8, 2 / 8, 3 / 8, 3 / 8)
    all_samples = b"".join(samples)

    def reader(start: int, count: int) -> bytes:
        return all_samples[start * 2 : (start + count) * 2]

    reversed_bytes = b"".join(
        reverse_spans(info, [all_samples], [first, second], read_frames=reader)
    )
    assert reversed_bytes[2:6] == samples[2] + samples[1]
    separate = (
        CensorSpan(1 / 8, 1 / 8, 2 / 8, 2 / 8),
        CensorSpan(4 / 8, 4 / 8, 5 / 8, 5 / 8),
    )
    separate_bytes = b"".join(
        reverse_spans(info, [all_samples], separate, read_frames=reader)
    )
    assert separate_bytes[2:4] == samples[1]
    assert separate_bytes[8:10] == samples[4]


def test_beep_preserves_nan_payload_outside_region() -> None:
    info = PCMFormat(8, 1, "f32", 8)
    nan = bytes.fromhex("4523c17f")
    raw = struct.pack("<f", 0.25) * 8
    raw = raw[:4] + nan + raw[8:]
    span = CensorSpan(0.25, 0.25, 0.5, 0.5)
    out = b"".join(beep_spans(info, [raw], [span], frequency=1, level=0.5))
    assert out[4:8] == nan


@pytest.mark.parametrize("mask", [0x40000, 0x80000000])
def test_reserved_channel_mask_bits_are_rejected(mask: int) -> None:
    with pytest.raises(ValueError):
        PCMFormat(48000, 1, "s16", 1, mask)


@pytest.mark.parametrize(("channels", "mask"), [(2, 1), (1, 3)])
def test_channel_mask_bit_count_must_match_channels(channels: int, mask: int) -> None:
    with pytest.raises(ValueError):
        PCMFormat(48000, channels, "s16", 1, mask)


@pytest.mark.parametrize("mask", [0, 1, 0x20000, 3])
def test_valid_channel_masks_are_supported(mask: int) -> None:
    channels = mask.bit_count() if mask else 1
    info = PCMFormat(48000, channels, "s16", 1, mask)
    assert WaveStorage().supports(info)


@pytest.mark.parametrize(
    "representation",
    [cast(Representation, value) for value in ("s64", "u16", "f16", "")],
)
def test_unsupported_sample_representations_are_rejected(
    representation: Representation,
) -> None:
    with pytest.raises(ValueError):
        PCMFormat(48000, 1, representation, 1)


def test_outward_rounding_and_all_channels() -> None:
    info = PCMFormat(10, 2, "s16", 5, 3)
    original = bytes(range(20))
    edited = b"".join(censor_blocks(info, [original[:8], original[8:]], [(0.11, 0.29)]))
    assert edited == original[:4] + bytes(8) + original[12:]


@pytest.mark.parametrize(("rate", "frames"), [(44100, 13), (7, 29), (11, 25)])
def test_segment_end_rounding_stays_within_frame_count(rate: int, frames: int) -> None:
    duration = frames / rate
    assert math.ceil(duration * rate) > frames

    info = PCMFormat(rate, 1, "s16", frames)
    frame = struct.pack("<h", 1234)
    original = frame * frames
    silence = bytes(info.frame_bytes)

    full = b"".join(censor_blocks(info, [original], [(0, duration)]))
    assert len(full) == frames * info.frame_bytes
    assert full == bytes(len(original))

    padded = b"".join(
        censor_blocks(
            info,
            [original],
            [((frames - 1) / rate, duration)],
            before=1 / rate,
            after=1 / rate,
        )
    )
    assert len(padded) == frames * info.frame_bytes
    assert padded[: info.frame_bytes] == original[: info.frame_bytes]
    assert padded[-info.frame_bytes :] == silence


def test_censor_blocks_yields_before_requesting_next_input_block() -> None:
    info = PCMFormat(4096, 1, "s16", 2 * 4096 + 3)
    frame = b"\x34\x12"
    blocks = (
        frame * 4096,
        frame * 4096,
        frame * 3,
    )
    events: list[str] = []

    def source() -> Iterator[bytes]:
        for index, block in enumerate(blocks):
            events.append(f"read:{index}")
            yield block

    edited = censor_blocks(info, source(), [(4095 / 4096, 4097 / 4096)])
    expected = (
        blocks[0][: -info.frame_bytes] + bytes(info.frame_bytes),
        bytes(info.frame_bytes) + blocks[1][info.frame_bytes :],
        blocks[2],
    )

    for index, expected_block in enumerate(expected):
        assert next(edited) == expected_block
        events.append(f"yield:{index}")
        assert events == [
            event
            for block_index in range(index + 1)
            for event in (f"read:{block_index}", f"yield:{block_index}")
        ]

    with pytest.raises(StopIteration):
        next(edited)


@pytest.mark.parametrize(
    "start,end",
    [(-0.01, 0.1), (0.1, 0.1), (0.2, 0.1), (0, 1.01), (math.nan, 0.1), (0, math.inf)],
)
def test_invalid_interval(start: float, end: float) -> None:
    with pytest.raises(ValueError):
        list(
            censor_blocks(
                PCMFormat(10, 1, "s16", 10),
                [bytes(20)],
                [(start, end)],
                before=10,
                after=10,
            )
        )


def test_boundaries_and_merged_ranges() -> None:
    info = PCMFormat(10, 1, "u8", 10)
    # Padding joins the intervals; no internal fade, and boundary margin is clipped.
    out = b"".join(
        censor_blocks(
            info,
            [bytes([200] * 10)],
            [(0.1, 0.3), (0.5, 0.9)],
            before=0.2,
            after=0.2,
            fade=1,
        )
    )
    assert out == bytes([200] + [128] * 8 + [200])


@pytest.mark.parametrize(
    "ranges",
    [
        [(0.25, 0.5), (0.5, 0.75)],  # exactly touching in time
        [(0.26, 0.49), (0.51, 0.74)],  # touching only after frame rounding
        [(0.5, 0.75), (0.25, 0.625)],  # unsorted overlapping
    ],
)
def test_merge_touching_and_overlapping_ranges(
    ranges: list[tuple[float, float]],
) -> None:
    info = PCMFormat(8, 1, "s16", 8)
    data = b"\xff\x01" * 8
    assert b"".join(censor_blocks(info, [data], ranges)) == (
        data[:4] + bytes(8) + data[12:]
    )


@pytest.mark.parametrize("curve", [None, "linear", "cosine", "equal_power"])
def test_rounded_overlap_merges_fade_regions(curve: Curve | None) -> None:
    info = PCMFormat(10, 1, "s16", 10)
    frame = struct.pack("<h", 10000)
    original = frame * info.frames
    options = {} if curve is None else {"curve": curve}
    edited = b"".join(
        censor_blocks(
            info,
            [original],
            [(0.30, 0.36), (0.40, 0.47)],
            before=0.01,
            after=0.01,
            fade=0.1,
            **options,
        )
    )
    frames = [
        edited[index : index + info.frame_bytes]
        for index in range(0, len(edited), info.frame_bytes)
    ]
    # The rounded words cover frames 3 and 4; no internal fade may survive.
    assert frames[3:5] == [bytes(info.frame_bytes)] * 2
    # Only the outer margin is eligible for a fade; at its edge the gain is 1.
    assert frames[2] == frame
    assert frames[:2] == [frame] * 2
    assert frames[5:] == [frame] * 5


@pytest.mark.parametrize(
    "curve,gain",
    [
        ("linear", 0.25),
        ("cosine", (1 - math.cos(math.pi / 4)) / 2),
        ("equal_power", math.sin(math.pi / 8)),
    ],
)
def test_fades_only_in_margins(curve: Curve, gain: float) -> None:
    info = PCMFormat(16, 2, "f32", 16, 3)
    frame = struct.pack("<ff", 1.0, -0.5)
    data = frame * 16
    out = b"".join(
        censor_blocks(
            info,
            [data[:56], data[56:]],
            [(0.375, 0.625)],
            before=0.25,
            after=0.25,
            fade=0.5,
            curve=curve,
        )
    )
    values = list(struct.iter_unpack("<ff", out))
    assert out[:16] == data[:16] and out[-16:] == data[-16:]
    assert values[5] == pytest.approx((gain, -0.5 * gain))
    assert values[10] == pytest.approx((gain, -0.5 * gain))
    assert values[6:10] == [(0.0, 0.0)] * 4


def test_censor_spans_matches_uniformly_padded_blocks() -> None:
    info = PCMFormat(20, 1, "s16", 20)
    original = struct.pack("<h", 9000) * info.frames
    ranges = ((0.2, 0.4), (0.6, 0.8))
    spans = tuple(
        CensorSpan(start - 0.1, start, end, end + 0.1) for start, end in ranges
    )
    legacy = b"".join(
        censor_blocks(info, [original], ranges, before=0.1, after=0.1, fade=0.05)
    )
    planned = b"".join(censor_spans(info, [original], spans, fade=0.05))
    assert planned == legacy


def test_censor_spans_accepts_different_per_span_tails() -> None:
    info = PCMFormat(10, 1, "s16", 10)
    frame = struct.pack("<h", 1000)
    original = frame * 10
    spans = (
        CensorSpan(0.1, 0.2, 0.3, 0.4),
        CensorSpan(0.5, 0.6, 0.7, 0.9),
    )
    edited = b"".join(censor_spans(info, [original], spans))
    assert edited == original[:2] + bytes(6) + original[8:10] + bytes(8) + original[18:]


@pytest.mark.parametrize(
    "span",
    [
        CensorSpan(-0.1, 0.1, 0.2, 0.3),
        CensorSpan(0.2, 0.1, 0.2, 0.3),
        CensorSpan(0.1, 0.2, 0.2, 0.3),
        CensorSpan(0.1, 0.2, 0.3, 0.2),
        CensorSpan(0.1, 0.2, 0.3, 1.1),
        CensorSpan(0.1, math.nan, 0.3, 0.4),
    ],
)
def test_censor_spans_rejects_invalid_values(span: CensorSpan) -> None:
    with pytest.raises(ValueError):
        list(censor_spans(PCMFormat(10, 1, "s16", 10), [bytes(20)], [span]))


@pytest.mark.parametrize("curve", ["linear", "cosine", "equal_power"])
@pytest.mark.parametrize("sample", [200, 40])
def test_u8_fractional_fades_scale_about_unsigned_midpoint(
    curve: Curve, sample: int
) -> None:
    rate = 8000
    info = PCMFormat(rate, 1, "u8", 8)
    original = bytes([sample] * info.frames)
    edited = b"".join(
        censor_blocks(
            info,
            [original],
            [(2 / rate, 4 / rate)],
            before=2 / rate,
            after=2 / rate,
            fade=2 / rate,
            curve=curve,
        )
    )

    # Independent D39 curve formulas; Python round is ties-to-even.
    if curve == "linear":
        gain = 0.5
    elif curve == "cosine":
        gain = (1 - math.cos(math.pi / 2)) / 2
    else:
        gain = math.sin(math.pi / 4)
    faded = round((sample - 128) * gain) + 128
    expected = [sample, faded, 128, 128, faded, sample, sample, sample]
    assert list(edited) == expected
    assert edited[6:] == original[6:]
    if curve == "linear" and sample == 200:
        assert list(edited) == [200, 164, 128, 128, 164, 200, 200, 200]


@pytest.mark.parametrize(("representation", "width"), [("s24", 3), ("s32", 4)])
def test_fractional_signed_integer_fades_handle_extremes(
    representation: Representation, width: int
) -> None:
    rate = 8000
    maximum = (1 << (width * 8 - 1)) - 1
    minimum = -(1 << (width * 8 - 1))
    samples = [maximum, maximum, maximum, minimum, minimum, maximum, minimum, maximum]
    original = b"".join(
        value.to_bytes(width, "little", signed=True) for value in samples
    )
    info = PCMFormat(rate, 1, representation, len(samples))
    edited = b"".join(
        censor_blocks(
            info,
            [original],
            [(2 / rate, 4 / rate)],
            before=2 / rate,
            after=2 / rate,
            fade=2 / rate,
            curve="linear",
        )
    )

    expected = samples.copy()
    expected[1] = round(samples[1] * 0.5)
    expected[2:4] = [0, 0]
    expected[4] = round(samples[4] * 0.5)
    expected_bytes = b"".join(
        value.to_bytes(width, "little", signed=True) for value in expected
    )
    assert edited == expected_bytes
    assert edited[:width] == original[:width]
    assert edited[5 * width :] == original[5 * width :]


def test_fractional_f64_fade_preserves_unmodified_samples() -> None:
    rate = 8000
    samples = (0.75, -0.5, 1.0, -1.0, -0.25, 0.5, -0.75, 1.0)
    original = struct.pack("<8d", *samples)
    info = PCMFormat(rate, 1, "f64", len(samples))
    edited = b"".join(
        censor_blocks(
            info,
            [original],
            [(2 / rate, 4 / rate)],
            before=2 / rate,
            after=2 / rate,
            fade=2 / rate,
            curve="linear",
        )
    )

    expected = list(samples)
    expected[1] *= 0.5
    expected[2:4] = [0.0, 0.0]
    expected[4] *= 0.5
    assert edited == struct.pack("<8d", *expected)
    assert edited[:8] == original[:8]
    assert edited[5 * 8 :] == original[5 * 8 :]


def test_default_cosine_and_zero_margin() -> None:
    info = PCMFormat(16, 1, "s16", 16)
    data = struct.pack("<h", 10000) * 16
    ranges = [(0.375, 0.625)]
    default = list(
        censor_blocks(info, [data], ranges, before=0.25, after=0.25, fade=0.25)
    )
    cosine = list(
        censor_blocks(
            info, [data], ranges, before=0.25, after=0.25, fade=0.25, curve="cosine"
        )
    )
    assert default == cosine
    assert b"".join(censor_blocks(info, [data], ranges, fade=1)) == (
        data[:12] + bytes(8) + data[20:]
    )


@pytest.mark.parametrize("duration", [-1.0, math.nan, math.inf])
def test_invalid_margin_or_fade(duration: float) -> None:
    info = PCMFormat(16, 1, "s16", 16)
    data = bytes(32)
    with pytest.raises(ValueError):
        list(censor_blocks(info, [data], [], before=duration))
    with pytest.raises(ValueError):
        list(censor_blocks(info, [data], [], after=duration))
    with pytest.raises(ValueError):
        list(censor_blocks(info, [data], [], fade=duration))


@pytest.mark.parametrize(
    "blocks", [[b"\x00"], [bytes(6)], [bytes(2)], [bytes(8194)], [b"", bytes(4)]]
)
def test_invalid_blocks(blocks: list[bytes]) -> None:
    with pytest.raises(ValueError):
        list(censor_blocks(PCMFormat(10, 1, "s16", 2), blocks, []))


def test_unaffected_float_bit_patterns() -> None:
    info = PCMFormat(4, 1, "f32", 4)
    # Negative zero, payload-bearing NaN, finite sample and subnormal.
    original = struct.pack("<IIII", 0x80000000, 0x7FC01234, 0x3F800000, 1)
    edited = b"".join(censor_blocks(info, [original], [(0.5, 0.75)]))
    assert edited == original[:8] + bytes(4) + original[12:]
