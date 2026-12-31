"""Synthetic WAVC fixture construction."""

import struct


class _BitWriter:
    def __init__(self) -> None:
        self.bits: list[int] = []

    def put(self, value: int, width: int) -> None:
        self.bits.extend((value >> index) & 1 for index in range(width))

    def bytes(self) -> bytes:
        output = bytearray((len(self.bits) + 7) // 8)
        for index, bit in enumerate(self.bits):
            output[index // 8] |= bit << (index % 8)
        return bytes(output)


def build_wavc(
    *,
    level: int = 7,
    rows: int = 16,
    channels: int = 1,
    blocks: int = 1,
    varying: bool = False,
) -> bytes:
    values = rows * (1 << level)
    bits = _BitWriter()
    sequence = 0
    for _ in range(blocks):
        bits.put(0, 4)
        bits.put(1, 16)
        for _ in range(1 << level):
            bits.put(3 if varying else 0, 5)
            if varying:
                for _ in range(rows):
                    bits.put(sequence % 8, 3)
                    sequence += 1
    acm = (
        b"\x97\x28\x03\x01"
        + struct.pack("<IHHH", values * blocks, channels, 8000, (rows << 4) | level)
        + bits.bytes()
    )
    header = struct.pack(
        "<4s4sIIIHHHH",
        b"WAVC",
        b"V1.0",
        values * blocks * 2,
        len(acm),
        28,
        channels,
        16,
        8000,
        0,
    )
    return header + acm


def build_oversized_raw_acm(
    *, channels: int = 2, filler: int | tuple[int, ...] = 16, blocks: int = 1
) -> bytes:
    bits = _BitWriter()
    for _ in range(blocks):
        bits.put(0, 4)
        bits.put(1, 16)
        block_filler = filler[_] if isinstance(filler, tuple) else filler
        for _ in range(2):
            bits.put(block_filler, 5)
            for _ in range(4):
                bits.put(0, 16)
    return (
        b"\x97\x28\x03\x01"
        + struct.pack("<IHHH", blocks * 8, channels, 8000, 0x41)
        + bits.bytes()
    )


def build_variable_oversized_raw_acm() -> bytes:
    bits = _BitWriter()
    bits.put(0, 4)
    bits.put(1, 16)

    def grouped(index: int) -> None:
        row = 0
        long_form = True
        while row < 5:
            if not long_form:
                bits.put(0, 1)
                row += 2
                long_form = True
                continue
            bits.put(1, 1)
            if index == 17:
                bits.put(0, 1)
            elif index == 20:
                bits.put(1, 1)
                bits.put(0, 2)
            elif index == 23:
                bits.put(0, 1)
            else:
                bits.put(1, 1)
                bits.put(0, 3)
            row += 1
            long_form = False

    def single(index: int) -> None:
        for row in range(5):
            long_form = row % 2 == 1
            bits.put(int(long_form), 1)
            if not long_form:
                continue
            if index == 18:
                bits.put(0, 1)
            elif index == 21:
                bits.put(0, 2)
            elif index == 24:
                bits.put(0, 1)
                bits.put(0, 1)
            else:
                bits.put(0, 3)

    for filler in (17, 18, 19, 20, 21, 22, 23, 24, 26, 27, 29):
        bits.put(filler, 5)
        if filler in (17, 20, 23, 26):
            grouped(filler)
        elif filler in (18, 21, 24, 27):
            single(filler)
        elif filler == 19:
            bits.put(1, 5)
            bits.put(2, 5)
        elif filler == 22:
            bits.put(1, 7)
            bits.put(2, 7)
        else:
            bits.put(1, 7)
            bits.put(2, 7)
            bits.put(3, 7)
    for _ in range(21):
        bits.put(16, 5)
        for _ in range(5):
            bits.put(0, 16)
    return (
        b"\x97\x28\x03\x01"
        + struct.pack("<IHHH", 160, 2, 8000, (5 << 4) | 5)
        + bits.bytes()
    )
