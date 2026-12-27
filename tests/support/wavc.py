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


def build_wavc(*, level: int = 7, rows: int = 16, channels: int = 1) -> bytes:
    values = rows * (1 << level)
    bits = _BitWriter()
    bits.put(0, 4)
    bits.put(1, 16)
    for _ in range(1 << level):
        bits.put(0, 5)
    acm = (
        b"\x97\x28\x03\x01"
        + struct.pack("<IHHH", values, channels, 8000, (rows << 4) | level)
        + bits.bytes()
    )
    header = struct.pack(
        "<4s4sIIIHHHH",
        b"WAVC",
        b"V1.0",
        values * 2,
        len(acm),
        28,
        channels,
        16,
        8000,
        0,
    )
    return header + acm
