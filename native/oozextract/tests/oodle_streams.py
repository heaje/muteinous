"""Tiny pure-Python encoder for one authored Mermaid raw-literal stream."""

from __future__ import annotations


def _raw_array(data: bytes) -> bytes:
    if len(data) > 0xFFF:
        raise ValueError("raw stream array exceeds its 12-bit size")
    return bytes((0x80 | (len(data) >> 8), len(data) & 0xFF)) + data


def _length(value: int) -> bytes:
    if value <= 251:
        return bytes((value,))
    low = 252 + ((value - 252) & 3)
    high = (value - low) // 4
    return bytes((low,)) + high.to_bytes(2, "little")


def mermaid_periodic(data: bytes, period: int) -> bytes:
    """Encode data matching the documented single-distance Mermaid subset."""
    if not 8 <= period <= 72 or len(data) < 163:
        raise ValueError("unsupported Mermaid fixture shape")
    if any(data[index] != data[index - period] for index in range(72, len(data))):
        raise ValueError("data does not repeat with the requested period")
    literals = _raw_array(data[8:72])
    commands = _raw_array(b"\x00\x01")
    offsets = (1).to_bytes(2, "little") + period.to_bytes(2, "little")
    lengths = _length(0) + _length(len(data) - 72 - 91)
    body = literals + commands + offsets + b"\0\0\0" + lengths
    if len(body) >= len(data):
        raise ValueError("fixture is not compressed")
    chunk = 0x800000 | (1 << 19) | (len(body) + 8)
    return (
        b"\x8c\x0a"
        + (3 + 8 + len(body) - 1).to_bytes(3, "big")
        + chunk.to_bytes(3, "big")
        + data[:8]
        + body
    )
