"""Pure-Python decoder for standard LZO1X streams (without LZO-RLE)."""

from __future__ import annotations

from muteinous.plugins.video_games.formats.errors import MalformedFormat


def decompress(data: bytes, expected: int) -> bytes:
    """Decode one complete LZO1X stream into its declared bounded size."""
    if expected < 0:
        raise MalformedFormat("invalid LZO output size")
    pos = 0
    output = bytearray()
    state = 0

    def byte() -> int:
        nonlocal pos
        if pos >= len(data):
            raise MalformedFormat("truncated LZO stream")
        value = data[pos]
        pos += 1
        return value

    def length(low: int, bits: int, base: int) -> int:
        if low:
            return low + base
        count = 0
        while True:
            value = byte()
            if value:
                return ((1 << bits) - 1) + count * 255 + value + base
            count += 1
            if count > (expected + 255) // 255 + 1:
                raise MalformedFormat("LZO length exceeds output bound")

    def literals(count: int) -> None:
        nonlocal pos
        if count < 0 or count > expected - len(output) or count > len(data) - pos:
            raise MalformedFormat("invalid LZO literal range")
        output.extend(data[pos : pos + count])
        pos += count

    def match(distance: int, count: int) -> None:
        if distance <= 0 or distance > len(output):
            raise MalformedFormat("LZO distance precedes output")
        if count < 0 or count > expected - len(output):
            raise MalformedFormat("LZO output exceeds expected size")
        start = len(output) - distance
        if distance >= count:
            output.extend(output[start : start + count])
        else:
            pattern = bytes(output[start:])
            repeats, tail = divmod(count, distance)
            output.extend(pattern * repeats + pattern[:tail])

    first = byte()
    if first > 17:
        state = first - 17
        literals(state)
        state = 4 if state >= 4 else state
        first = byte()

    while True:
        if first < 16:
            if state == 0:
                count = length(first & 15, 4, 3)
                literals(count)
                state = 4
            elif state < 4:
                low = byte()
                distance = (low << 2) + (first >> 2) + 1
                match(distance, 2)
                state = first & 3
                literals(state)
            else:
                low = byte()
                distance = (low << 2) + (first >> 2) + 2049
                match(distance, 3)
                state = first & 3
                literals(state)
            first = byte()
            continue
        if first < 32:
            count = length(first & 7, 3, 2)
            distance_code = byte() | (byte() << 8)
            distance = 16384 + ((first & 8) << 11) + (distance_code >> 2)
            following = distance_code & 3
            if distance == 16384:
                if following:
                    raise MalformedFormat("invalid LZO end marker")
                if pos != len(data) or len(output) != expected:
                    raise MalformedFormat("invalid LZO stream end")
                return bytes(output)
            match(distance, count)
            state = following
            literals(state)
            first = byte()
            continue
        if first < 64:
            count = length(first & 31, 5, 2)
            distance_code = byte() | (byte() << 8)
            distance = (distance_code >> 2) + 1
            following = distance_code & 3
            match(distance, count)
            state = following
            literals(state)
            first = byte()
            continue
        if first < 128:
            count = 3 + ((first >> 5) & 1)
            low = byte()
            distance = (low << 3) + ((first >> 2) & 7) + 1
            following = first & 3
        else:
            count = 5 + ((first >> 5) & 3)
            low = byte()
            distance = (low << 3) + ((first >> 2) & 7) + 1
            following = first & 3
        match(distance, count)
        state = following
        literals(state)
        first = byte()
