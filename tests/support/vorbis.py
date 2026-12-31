"""Small deterministic Vorbis-I stream builder for writer contract tests."""

from __future__ import annotations

import math
import random
import struct
from collections.abc import Sequence
from io import BytesIO

import numpy as np

from muteinous.core.audio.pcm import PCMFormat
from muteinous.plugins.video_games.formats.audio.ogg import OGGReader, ogg_checksum


class _Bits:
    def __init__(self) -> None:
        self.data = bytearray()
        self.bit = 0

    def put(self, value: int, count: int) -> None:
        for shift in range(count):
            if self.bit == len(self.data) * 8:
                self.data.append(0)
            if value >> shift & 1:
                self.data[-1] |= 1 << (self.bit & 7)
            self.bit += 1

    def bytes(self) -> bytes:
        return bytes(self.data)

    def huff(self, value: int, count: int) -> None:
        for shift in range(count - 1, -1, -1):
            self.put(value >> shift & 1, 1)


def _float32(value: float) -> int:
    if value == 0:
        return 0
    exponent = math.floor(math.log2(abs(value))) + 1
    mantissa = int(round(abs(value) * 2 ** (20 - exponent)))
    return (int(value < 0) << 31) | ((exponent - 20 + 788) << 21) | mantissa


def _setup(channels: int, short: int, long: int, packed_books: bool) -> bytes:
    bits = _Bits()
    bits.put(1, 8)  # two codebooks
    bits.put(0x564342, 24)
    bits.put(1, 16)
    bits.put(2, 24)
    bits.put(0, 1)
    bits.put(int(packed_books), 1)
    if packed_books:
        for _ in range(2):
            bits.put(1, 1)
            bits.put(0, 5)
    else:
        for _ in range(2):
            bits.put(0, 5)
    bits.put(0, 4)
    bits.put(0x564342, 24)
    bits.put(1, 16)
    bits.put(4, 24)
    bits.put(int(packed_books), 1)
    if packed_books:
        bits.put(0, 5)
        bits.put(0, 3)
        bits.put(4, 3)
    else:
        bits.put(0, 1)
        for _ in range(4):
            bits.put(1, 5)
    bits.put(1, 4)
    bits.put(_float32(-1.5), 32)
    bits.put(_float32(1.0), 32)
    bits.put(1, 4)
    bits.put(0, 1)
    for index in range(4):
        bits.put(index, 2)
    bits.put(0, 6)  # one time transform
    bits.put(0, 16)
    bits.put(1, 6)  # two floors
    for blocksize in (short, long):
        bits.put(1, 16)
        bits.put(0, 5)
        bits.put(1, 2)
        bits.put(int(math.log2(blocksize // 2)), 4)
    bits.put(1, 6)  # two residues
    for blocksize in (short, long):
        bits.put(1, 16)
        bits.put(0, 24)
        bits.put(blocksize // 2, 24)
        bits.put(15, 24)
        bits.put(0, 6)
        bits.put(0, 8)
        bits.put(1, 3)
        bits.put(0, 1)
        bits.put(1, 8)
    bits.put(1, 6)  # two mappings
    for mapping in range(2):
        bits.put(0, 16)
        bits.put(0, 1)
        bits.put(int(channels == 2), 1)
        if channels == 2:
            bits.put(0, 8)
            bits.put(0, 1)
            bits.put(1, 1)
        bits.put(0, 2)
        bits.put(0, 8)  # time
        bits.put(mapping, 8)
        bits.put(mapping, 8)
    bits.put(1, 6)  # two modes
    for flag in (0, 1):
        bits.put(flag, 1)
        bits.put(0, 16)
        bits.put(0, 16)
        bits.put(flag, 8)
    bits.put(1, 1)
    return b"\x05vorbis" + bits.bytes()


def _audio_packet(
    index: int,
    blocks: Sequence[bool],
    channels: int,
    short: int,
    long: int,
    rng: random.Random,
    silence: bool,
) -> bytes:
    is_long = blocks[index]
    bits = _Bits()
    bits.put(0, 1)
    bits.put(int(is_long), 1)
    if is_long:
        bits.put(int(index > 0 and blocks[index - 1]), 1)
        bits.put(int(index + 1 < len(blocks) and blocks[index + 1]), 1)
    if silence:
        for _ in range(channels):
            bits.put(0, 1)
        return bits.bytes()
    for _ in range(channels):
        bits.put(1, 1)
        bits.put(68 + rng.randrange(8), 7)
        bits.put(68 + rng.randrange(8), 7)
    window = (long if is_long else short) // 2
    for _ in range(window // 16):
        for _ in range(channels):
            bits.huff(0, 1)
        for _ in range(channels * 16):
            bits.huff(rng.randrange(4), 2)
    return bits.bytes()


def _page(
    payload: bytes, lacing: list[int], flags: int, granule: int, serial: int, seq: int
) -> bytes:
    raw = bytearray(
        b"OggS"
        + bytes((0, flags))
        + struct.pack("<QII", granule & 0xFFFFFFFFFFFFFFFF, serial, seq)
        + bytes(4)
        + bytes((len(lacing),))
        + bytes(lacing)
        + payload
    )
    struct.pack_into("<I", raw, 22, ogg_checksum(bytes(raw)))
    return bytes(raw)


def synthetic_vorbis(
    *,
    channels: int = 1,
    blocks: Sequence[bool] | None = None,
    rate: int = 48000,
    short: int = 256,
    long: int = 2048,
    trim: int = 0,
    comments: Sequence[str] = ("LOOPSTART=1000", "LOOPLENGTH=2000"),
    packets_per_page: int = 4,
    max_segments_per_page: int = 255,
    seed: int = 0,
    packed_books: bool = False,
    silent_packets: Sequence[int] = (),
) -> bytes:
    """Return a pure-Python mono/stereo Ogg Vorbis stream with stable payloads."""
    if (
        channels not in (1, 2)
        or min(short, long) <= 0
        or short & (short - 1)
        or long & (long - 1)
    ):
        raise ValueError("unsupported synthetic Vorbis geometry")
    selected = (
        tuple(blocks) if blocks is not None else tuple(i % 5 != 4 for i in range(80))
    )
    if len(selected) < 2 or not 0 <= trim < sum(
        (
            (short if not selected[i - 1] else long)
            + (short if not selected[i] else long)
        )
        // 4
        for i in range(1, len(selected))
    ):
        raise ValueError("invalid block sequence or trim")
    ident = (
        b"\x01vorbis"
        + struct.pack("<I", 0)
        + bytes((channels,))
        + struct.pack("<Iiii", rate, 0, 0, 0)
        + bytes((int(math.log2(short)) | (int(math.log2(long)) << 4), 1))
    )
    vendor = b"muteinous synthetic"
    comment = (
        b"\x03vorbis"
        + struct.pack("<I", len(vendor))
        + vendor
        + struct.pack("<I", len(comments))
        + b"".join(
            struct.pack("<I", len(item.encode())) + item.encode() for item in comments
        )
        + b"\x01"
    )
    rng = random.Random(seed)
    packets = [ident, comment, _setup(channels, short, long, packed_books)]
    packets.extend(
        _audio_packet(i, selected, channels, short, long, rng, i in silent_packets)
        for i in range(len(selected))
    )
    samples = [0]
    for i in range(1, len(selected)):
        samples.append(
            samples[-1]
            + (
                (short if not selected[i - 1] else long)
                + (short if not selected[i] else long)
            )
            // 4
        )
    pages: list[bytes] = []
    seq = 0
    pi = 0
    while pi < len(packets):
        group = packets[pi : pi + (1 if pi < 3 else packets_per_page)]
        payload = bytearray()
        lace: list[int] = []
        completed = 0
        granule = -1
        continued = False
        pending = [(p, [255] * (len(p) // 255) + [len(p) % 255]) for p in group]
        while pending:
            p, segs = pending.pop(0)
            room = max_segments_per_page - len(lace)
            take = min(room, len(segs))
            used = sum(segs[:take])
            payload.extend(p[:used])
            lace.extend(segs[:take])
            if take < len(segs):
                pending.insert(0, (p[used:], segs[take:]))
            else:
                completed += 1
                packet_index = pi + completed - 1
                if packet_index >= 3:
                    audio_index = packet_index - 3
                    granule = samples[audio_index] if audio_index else 0
            if len(lace) == max_segments_per_page or not pending:
                flags = (2 if seq == 0 else 0) | (1 if continued else 0)
                is_last = not pending and pi + len(group) == len(packets)
                if is_last:
                    flags |= 4
                    granule = samples[-1] - trim
                pages.append(_page(bytes(payload), lace, flags, granule, 0x470470, seq))
                seq += 1
                payload.clear()
                lace = []
                continued = bool(pending and take < len(segs))
                granule = -1
        pi += len(group)
    return b"".join(pages)


def long_stereo_vorbis() -> bytes:
    """Return a longer synthetic stereo stream for workflow tests."""

    return synthetic_vorbis(channels=2, blocks=tuple(i % 5 != 4 for i in range(240)))


def assert_censored_vorbis(
    original: bytes, censored: bytes, ranges: Sequence[tuple[int, int]]
) -> None:
    """Check packet headers and decoded frame fidelity for staged Vorbis."""

    def inspect(data: bytes) -> tuple[PCMFormat, tuple[bytes, ...], np.ndarray]:
        reader = OGGReader(BytesIO(data), len(data))
        try:
            info = reader.info
            headers = reader._headers
            frames = np.frombuffer(b"".join(reader.blocks()), dtype=np.float32).reshape(
                info.frames, info.channels
            )
            return info, headers, frames
        finally:
            reader.close()

    before_info, before_headers, _ = inspect(original)
    after_info, after_headers, after_frames = inspect(censored)
    assert len(censored) == len(original)
    assert after_headers == before_headers
    assert after_info == before_info
    for start, end in ranges:
        assert np.count_nonzero(after_frames[start:end]) == 0
