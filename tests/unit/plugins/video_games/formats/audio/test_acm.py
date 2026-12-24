"""Synthetic WAVC/ACM decoder contract tests."""

import io
import struct
from collections.abc import Callable

import pytest

from muteinous.plugins.video_games.formats.audio.acm import MAX_BLOCK_VALUES
from muteinous.plugins.video_games.formats.audio.wavc import WAVCReader
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


class BitWriter:
    def __init__(self) -> None:
        self.bits: list[int] = []

    def put(self, value: int, width: int) -> None:
        self.bits.extend((value >> index) & 1 for index in range(width))

    def bytes(self) -> bytes:
        result = bytearray((len(self.bits) + 7) // 8)
        for index, bit in enumerate(self.bits):
            result[index // 8] |= bit << (index % 8)
        return bytes(result)


def put_values(bits: BitWriter, values: tuple[int, ...], width: int) -> None:
    for value in values:
        bits.put(value, width)


def fixture(
    values: list[int],
    *,
    channels: int = 1,
    rate: int = 8000,
    level: int = 0,
    rows: int | None = None,
    filler: int = 0,
    step: int = 0,
    pwr: int = 0,
    payload: Callable[[BitWriter], None] | None = None,
    block_count: int = 1,
    wavc_channels: int | None = None,
    wavc_rate: int | None = None,
) -> bytes:
    rows = rows or len(values)
    bits = BitWriter()
    for _ in range(block_count):
        bits.put(pwr, 4)
        bits.put(step, 16)
        for _ in range(1 << level):
            bits.put(filler, 5)
            if payload is not None:
                payload(bits)
    bitstream = bits.bytes()
    acm = (
        b"\x97\x28\x03\x01"
        + struct.pack(
            "<IHHH",
            len(values),
            channels,
            rate,
            (rows << 4) | level,
        )
        + bitstream
    )
    wrapper = struct.pack(
        "<4s4sIIIHHHH",
        b"WAVC",
        b"V1.0",
        len(values) * 2,
        len(acm),
        28,
        channels if wavc_channels is None else wavc_channels,
        16,
        rate if wavc_rate is None else wavc_rate,
        0x1234,
    )
    return wrapper + acm


def decode(source: bytes) -> tuple[bytes, list[bytes]]:
    seen: list[bytes] = []
    reader = WAVCReader(io.BytesIO(source), len(source), observe=seen.append)
    blocks = list(reader.blocks())
    assert b"".join(seen) == source
    return b"".join(blocks), blocks


def with_bitstream_prefix(source: bytes, count: int) -> bytes:
    shortened = bytearray(source[: 42 + count])
    struct.pack_into("<I", shortened, 12, len(shortened) - 28)
    return bytes(shortened)


def test_linear_filler_decodes_exact_mono_samples() -> None:
    source = fixture(
        [0, 0, 0, 0],
        filler=3,
        step=5,
        pwr=3,
        payload=lambda bits: put_values(bits, (0, 3, 4, 7), 3),
    )
    pcm, _ = decode(source)
    # Independently apply libacm's linear quantizer (code minus midpoint) * step.
    assert struct.unpack("<4h", pcm) == (-20, -5, 0, 15)


def test_nonzero_level_decodes_exact_stereo_samples() -> None:
    columns = iter(((0, 7), (4, 5)))

    def linear(bits: BitWriter) -> None:
        for value in next(columns):
            bits.put(value, 3)

    source = fixture(
        [0] * 4,
        channels=2,
        level=1,
        rows=2,
        filler=3,
        step=8,
        pwr=3,
        payload=linear,
    )
    pcm, _ = decode(source)
    # Independently construct row/column values [-32,0;24,8], apply libacm's
    # two-row juggle equations and +1 bias, then arithmetic-shift by level 1.
    assert struct.unpack("<4h", pcm) == (-16, -32, -4, 20)


def test_zero_and_k13_fillers_decode_exact_stereo_samples() -> None:
    zero, _ = decode(fixture([0] * 8, channels=2, filler=0))
    assert struct.unpack("<8h", zero) == (0,) * 8

    def k13(bits: BitWriter) -> None:
        for code in (0, 1, 1, 0, 1, 1, 1):
            bits.put(code, 1)

    packed, _ = decode(
        fixture(
            [0] * 4,
            filler=17,
            step=2,
            pwr=1,
            payload=k13,
        )
    )
    # k13 emits 0,0,-2,+2; the expected samples follow its code table directly.
    assert struct.unpack("<4h", packed) == (0, 0, -2, 2)


@pytest.mark.parametrize(
    ("filler", "payload", "width", "expected"),
    [
        (18, (3,), 2, 10),  # k12: 1,1 => +1
        (19, (5,), 5, 10),  # t15: first base-3 digit 2 => +1
        (20, (11,), 5, 10),  # k24: 1,1,10 => +1
        (21, (7,), 5, 20),  # k23: 1,11 => +2
        (22, (3,), 7, 10),  # t27: first base-5 digit 3 => +1
        (23, (11,), 4, 10),  # k35: 1,1,0,1 => +1
        (24, (5,), 4, 10),  # k34: 1,0,1 => +1
        (26, (19,), 5, 10),  # k45: 1,1,100 => +1
        (27, (15,), 5, 40),  # k44: 1,111 => +4
        (29, (6,), 7, 10),  # t37: first base-11 digit 6 => +1
    ],
)
def test_each_remaining_filler_has_nonzero_vector(
    filler: int, payload: tuple[int, ...], width: int, expected: int
) -> None:
    source = fixture(
        [expected],
        filler=filler,
        step=10,
        pwr=3,
        payload=lambda bits: put_values(bits, payload, width),
    )
    pcm, _ = decode(source)
    assert struct.unpack("<h", pcm) == (expected,)


def test_output_blocks_and_observation_are_bounded_and_exact() -> None:
    source = fixture([0] * 6000, rows=3000, level=1)
    seen: list[bytes] = []
    reader = WAVCReader(io.BytesIO(source), len(source), observe=seen.append)
    blocks = list(reader.blocks())
    assert [len(block) // 2 for block in blocks] == [4096, 1904]
    assert b"".join(seen) == source


def test_odd_stereo_blocks_carry_sample_order_across_block_boundary() -> None:
    codes = iter(((5, 6, 7), (2, 3, 4)))

    def linear(bits: BitWriter) -> None:
        put_values(bits, next(codes), 3)

    source = fixture(
        [0] * 4,
        channels=2,
        rows=3,
        filler=3,
        step=10,
        pwr=3,
        payload=linear,
        block_count=2,
    )
    pcm, blocks = decode(source)
    assert struct.unpack("<4h", pcm) == (10, 20, 30, -20)
    assert [len(block) // 4 for block in blocks] == [1, 1]


@pytest.mark.parametrize(
    "source",
    [
        b"no",
        fixture([0, 0], wavc_channels=2),
        fixture([0, 0], wavc_rate=8001),
        fixture([0, 0])[:-1],
        fixture([0, 0]) + b"\x01",
    ],
)
def test_malformed_and_unsupported_inputs_are_refused(source: bytes) -> None:
    with pytest.raises((MalformedFormat, UnsupportedFormat)):
        reader = WAVCReader(io.BytesIO(source), len(source))
        list(reader.blocks())


def test_block_cap_and_cancelled_reads_are_refused() -> None:
    with pytest.raises(UnsupportedFormat, match="size cap"):
        WAVCReader(
            io.BytesIO(fixture([0], level=10, rows=65)),
            len(fixture([0], level=10, rows=65)),
        )
    with pytest.raises(ReadCancelled):
        WAVCReader(
            io.BytesIO(fixture([0, 0])), len(fixture([0, 0])), cancelled=lambda: True
        )


def test_wrapper_and_bitstream_contract_refusals() -> None:
    valid = fixture([0, 0])
    for offset, replacement in (
        (4, b"V0.9"),
        (16, struct.pack("<I", 8)),
        (22, struct.pack("<H", 8)),
        (12, struct.pack("<I", len(valid))),
        (8, struct.pack("<I", 3)),
    ):
        damaged = bytearray(valid)
        damaged[offset : offset + len(replacement)] = replacement
        with pytest.raises(MalformedFormat):
            reader = WAVCReader(io.BytesIO(damaged), len(damaged))
            list(reader.blocks())
    for offset in (20, 24):
        damaged = bytearray(valid)
        struct.pack_into("<H", damaged, offset, 0)
        with pytest.raises(MalformedFormat):
            WAVCReader(io.BytesIO(damaged), len(damaged))

    zero_rows = fixture([0], rows=1)
    damaged = bytearray(zero_rows)
    struct.pack_into("<H", damaged, 40, 0)
    with pytest.raises(MalformedFormat, match="zero rows"):
        WAVCReader(io.BytesIO(damaged), len(damaged))

    bad_filler = fixture([0], filler=1)
    with pytest.raises(MalformedFormat, match="filler"):
        reader = WAVCReader(io.BytesIO(bad_filler), len(bad_filler))
        list(reader.blocks())

    trailing = bytearray(valid + b"\x00")
    # Extend the wrapper's compressed-byte declaration to include the extra byte.
    struct.pack_into("<I", trailing, 12, len(trailing) - 28)
    with pytest.raises(MalformedFormat, match="Trailing"):
        reader = WAVCReader(io.BytesIO(trailing), len(trailing))
        list(reader.blocks())


def test_cap_is_fixed_and_nonzero() -> None:
    assert MAX_BLOCK_VALUES == 65_536


def test_single_zero_eof_byte_is_permitted_and_extra_need_is_truncated() -> None:
    one_pad_needed = fixture([0, 0])
    pcm, _ = decode(with_bitstream_prefix(one_pad_needed, 3))
    assert struct.unpack("<2h", pcm) == (0, 0)

    more_than_one_pad_needed = fixture(
        [0], filler=12, payload=lambda bits: bits.put(2048, 12)
    )
    with pytest.raises(MalformedFormat, match="Truncated"):
        decode(with_bitstream_prefix(more_than_one_pad_needed, 3))


def test_amplitude_table_keeps_zero_for_unwritten_outside_index() -> None:
    source = fixture(
        [0], filler=18, pwr=0, step=10, payload=lambda bits: bits.put(3, 2)
    )
    pcm, _ = decode(source)
    # pwr=0 rewrites amplitude indexes [-1, 0); +1 remains the table's zero.
    assert struct.unpack("<h", pcm) == (0,)
