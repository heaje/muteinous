"""Bounded Interplay ACM bitstream decoder ported from libacm.

Ported from libacm commit 27a758d5e7bf8f41378f5d4954804170a78c3f64,
copyright (c) 2004-2010 Marko Kreen, under the ISC licence. The Python
implementation and its bounds/error handling are project changes.
"""

import struct
from collections.abc import Callable, Iterator

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
)

READ_WINDOW = 64 * 1024
# The native libacm cap is 1M values; a smaller project cap limits Python memory.
MAX_BLOCK_VALUES = 65_536
_I32_MASK = 0xFFFFFFFF


def _i32(value: int) -> int:
    value &= _I32_MASK
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


def _i16(value: int) -> int:
    value &= 0xFFFF
    return value - 0x1_0000 if value & 0x8000 else value


class _Bits:
    def __init__(self, read: Callable[[int], bytes], remaining: int) -> None:
        self.read = read
        self.remaining = remaining
        self.data = 0
        self.count = 0
        self.buffer = b""
        self.offset = 0
        self.padded_eof = False

    def _byte(self) -> int | None:
        if self.offset == len(self.buffer):
            if not self.remaining:
                if self.padded_eof:
                    return None
                self.padded_eof = True
                return 0
            count = min(READ_WINDOW, self.remaining)
            self.buffer = self.read(count)
            self.remaining -= count
            self.offset = 0
        value = self.buffer[self.offset]
        self.offset += 1
        return value

    def get(self, count: int, *, eof_ok: bool = False) -> int | None:
        while self.count < count:
            value = self._byte()
            if value is None:
                if eof_ok and self.count == 0:
                    return None
                raise MalformedFormat("Truncated ACM bitstream")
            self.data |= value << self.count
            self.count += 8
        mask = (1 << count) - 1
        value = self.data & mask
        self.data >>= count
        self.count -= count
        return value

    def finish(self) -> None:
        if self.count > 7:
            raise MalformedFormat("Invalid unused ACM bit count")
        trailing = len(self.buffer) - self.offset + self.remaining
        while self.offset < len(self.buffer):
            self.offset = len(self.buffer)
        while self.remaining:
            count = min(READ_WINDOW, self.remaining)
            self.read(count)
            self.remaining -= count
        if trailing:
            raise MalformedFormat("Trailing ACM data")


_MAPS = {
    1: (-1, 1),
    2: (-2, -1, 1, 2),
    3: (-3, -2, 2, 3),
    4: (-4, -3, -2, -1, 1, 2, 3, 4),
}


class ACMDecoder:
    """Decode ACM bitstream data after its 14-byte header."""

    def __init__(
        self,
        read: Callable[[int], bytes],
        acm_data_size: int,
        *,
        level: int,
        rows: int,
        total_values: int,
        info: PCMFormat,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._read = read
        self._cancelled = cancelled
        self._level = level
        self._rows = rows
        self._cols = 1 << self._level
        self._remaining_values = total_values
        self._wrap = [0] * (2 * self._cols - 2)
        self._bits = _Bits(read, acm_data_size)
        self.info = info
        # libacm allocates this once and only rewrites [-2**pwr, 2**pwr).
        self._amplitudes = [0] * 0x10000

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ReadCancelled("WAVC decoding cancelled")

    def _fill(self) -> list[int]:
        pwr = self._bits.get(4, eof_ok=True)
        if pwr is None:
            raise MalformedFormat("ACM stream ended before its sample count")
        step = self._bits.get(16)
        assert step is not None
        midpoint = 1 << pwr
        midbuf = self._amplitudes
        for index in range(midpoint):
            midbuf[0x8000 + index] = _i32(index * step)
        for index in range(1, midpoint + 1):
            midbuf[0x8000 - index] = _i32(-index * step)
        block = [0] * (self._rows * self._cols)

        def set_value(row: int, col: int, value: int) -> None:
            block[(row << self._level) + col] = midbuf[0x8000 + value]

        for col in range(self._cols):
            filler = self._bits.get(5)
            assert filler is not None
            if filler == 0:
                continue
            if filler in (1, 2, 25, 28, 30, 31):
                raise MalformedFormat("Invalid ACM filler code")

            def get(n: int) -> int:
                value = self._bits.get(n)
                assert value is not None
                return value

            if 3 <= filler <= 16:
                middle = 1 << (filler - 1)
                for row in range(self._rows):
                    set_value(row, col, get(filler) - middle)
            elif filler == 17:  # k13: 0=>two zeroes; 10=>zero; 11x=>±1
                row = 0
                while row < self._rows:
                    if get(1) == 0:
                        set_value(row, col, 0)
                        if row + 1 < self._rows:
                            set_value(row + 1, col, 0)
                        row += 2
                    elif get(1) == 0:
                        set_value(row, col, 0)
                        row += 1
                    else:
                        set_value(row, col, _MAPS[1][get(1)])
                        row += 1
            elif filler == 18:  # k12
                for row in range(self._rows):
                    set_value(row, col, 0 if get(1) == 0 else _MAPS[1][get(1)])
            elif filler in (20, 21, 23, 24, 26, 27):
                row = 0
                while row < self._rows:
                    if filler == 20:  # k24
                        if get(1) == 0:
                            set_value(row, col, 0)
                            if row + 1 < self._rows:
                                set_value(row + 1, col, 0)
                            row += 2
                            continue
                        if get(1) == 0:
                            set_value(row, col, 0)
                        else:
                            set_value(row, col, _MAPS[2][get(2)])
                    elif filler == 21:  # k23
                        set_value(row, col, 0 if get(1) == 0 else _MAPS[2][get(2)])
                    elif filler == 23:  # k35
                        if get(1) == 0:
                            set_value(row, col, 0)
                            if row + 1 < self._rows:
                                set_value(row + 1, col, 0)
                            row += 2
                            continue
                        if get(1) == 0:
                            set_value(row, col, 0)
                        elif get(1) == 0:
                            set_value(row, col, _MAPS[1][get(1)])
                        else:
                            set_value(row, col, _MAPS[3][get(2)])
                    elif filler == 24:  # k34
                        if get(1) == 0:
                            set_value(row, col, 0)
                        elif get(1) == 0:
                            set_value(row, col, _MAPS[1][get(1)])
                        else:
                            set_value(row, col, _MAPS[3][get(2)])
                    elif filler == 26:  # k45
                        if get(1) == 0:
                            set_value(row, col, 0)
                            if row + 1 < self._rows:
                                set_value(row + 1, col, 0)
                            row += 2
                            continue
                        if get(1) == 0:
                            set_value(row, col, 0)
                        else:
                            set_value(row, col, _MAPS[4][get(3)])
                    else:  # k44
                        set_value(row, col, 0 if get(1) == 0 else _MAPS[4][get(3)])
                    row += 1
            elif filler in (19, 22, 29):
                for row in range(0, self._rows, 3 if filler != 29 else 2):
                    bits = 5 if filler == 19 else 7
                    value = get(bits)
                    base, count = (
                        (3, 3)
                        if filler == 19
                        else ((5, 3) if filler == 22 else (11, 2))
                    )
                    if value >= base**count:
                        raise MalformedFormat("Invalid ACM packed filler value")
                    digits = []
                    for _ in range(count):
                        digits.append(value % base - (base // 2))
                        value //= base
                    for index, digit in enumerate(digits):
                        if row + index < self._rows:
                            set_value(row + index, col, digit)
            else:
                raise MalformedFormat("Invalid ACM filler code")

        self._juggle(block)
        return block

    def _juggle(self, block: list[int]) -> None:
        if self._level == 0:
            return
        step = max(1, (2048 >> self._level) - 2) if self._level <= 9 else 1
        todo = self._rows
        base = 0
        while True:
            count = min(step, todo) * 2
            sub_len = self._cols // 2
            wrap_pos = 0

            def juggle(length: int, n: int, start: int, wp: int) -> None:
                for column in range(length):
                    r0, r1 = self._wrap[wp], self._wrap[wp + 1]
                    pos = start + column
                    for _ in range(n // 2):
                        r2 = block[pos]
                        block[pos] = _i32(r1 * 2 + (r0 + r2))
                        pos += length
                        r3 = block[pos]
                        block[pos] = _i32(r2 * 2 - (r1 + r3))
                        pos += length
                        r0, r1 = r2, r3
                    self._wrap[wp], self._wrap[wp + 1] = r0, r1
                    wp += 2

            juggle(sub_len, count, base, wrap_pos)
            wrap_pos += sub_len * 2
            for index in range(count):
                pos = base + index * sub_len
                block[pos] = _i32(block[pos] + 1)
            while sub_len > 1:
                sub_len //= 2
                count *= 2
                juggle(sub_len, count, base, wrap_pos)
                wrap_pos += sub_len * 2
            if todo <= step:
                return
            todo -= step
            base += step << self._level

    def _native_blocks(self) -> Iterator[bytes]:
        pending: list[int] = []
        frame_values = self.info.channels
        max_block_values = BLOCK_FRAMES * frame_values
        while self._remaining_values:
            self._check()
            block = self._fill()
            values = min(len(block), self._remaining_values)
            consumed_values = values
            if pending:
                block = pending + block[:values]
                values += len(pending)
                pending = []
            usable = values - values % frame_values
            pending = block[usable:values]
            for start in range(0, usable, max_block_values):
                end = min(usable, start + max_block_values)
                yield struct.pack(
                    f"<{end - start}h",
                    *(_i16(value >> self._level) for value in block[start:end]),
                )
            self._remaining_values -= consumed_values
        if pending:
            raise MalformedFormat("ACM stream ended with an incomplete PCM frame")
        self._bits.finish()

    def blocks(self) -> Iterator[bytes]:
        return checked_blocks(self.info, self._native_blocks())
