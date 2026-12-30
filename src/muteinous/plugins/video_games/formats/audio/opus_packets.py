"""Headerless aligned clips of bare Opus packets."""

import struct
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from io import BytesIO
from typing import BinaryIO

import numpy as np

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.decode import (
    create_decoder,
    decode_packet,
    interleaved,
)
from muteinous.plugins.video_games.formats.audio.xbox_adpcm import (
    XBOX_ADPCM_RATE,
    XboxAdpcmReader,
    XboxAdpcmSound,
)
from muteinous.plugins.video_games.formats.audio.xbox_adpcm import (
    find_sounds as find_xbox_adpcm,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

ALIGNMENT = 128
MIN_PACKET_BYTES = 2
MAX_PACKET_BYTES = 1276
MIN_PACKETS = 8
MIN_RUN_PACKETS = 32
UNCLAIMED_CONFIRM_SIZE = 256 * 1024 * 1024
CONFIRM_WINDOW = 1024 * 1024
CONFIRM_CLIPS = 2
MAX_PACKETS = 400_000
MAX_CLIPS = 100_000
HEAD_SIZE = MIN_PACKETS * (2 + MAX_PACKET_BYTES)
_WINDOW = 64 * 1024


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Opus packet read cancelled")


class _Window:
    def __init__(self, stream: BinaryIO, size: int) -> None:
        self.stream, self.size = stream, size
        self.start, self.data = -1, b""

    def get(self, offset: int, count: int) -> bytes:
        if offset < 0 or count < 0 or offset + count > self.size:
            return b""
        if not (self.start <= offset and offset + count <= self.start + len(self.data)):
            self.start = offset
            self.stream.seek(offset)
            self.data = self.stream.read(min(_WINDOW, self.size - offset))
        return self.data[offset - self.start : offset - self.start + count]


def _packet_rule(length: int, packet: bytes, toc: int | None) -> bool:
    return (
        MIN_PACKET_BYTES <= abs(length) <= MAX_PACKET_BYTES
        and len(packet) == abs(length)
        and packet[0] & 3 == 0
        and (toc is None or packet[0] == toc)
    )


def _attempt(
    window: _Window, start: int, cancelled: Callable[[], bool] | None
) -> tuple[bool, int, int | None, int, int]:
    pos, count, toc = start, 0, None
    while pos < window.size and count < MAX_PACKETS:
        _check(cancelled)
        raw = window.get(pos, 2)
        if len(raw) != 2:
            break
        length = struct.unpack("<h", raw)[0]
        packet = window.get(pos + 2, abs(length))
        if not _packet_rule(length, packet, toc):
            break
        if toc is None:
            toc = packet[0]
        count += 1
        pos += 2 + abs(length)
        if length < 0:
            padding_end = min(
                (pos + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT, window.size
            )
            if any(window.get(pos, padding_end - pos)):
                return False, pos, toc, count, pos
            return count >= MIN_PACKETS, pos, toc, count, padding_end
    return False, pos, toc, count, pos


def _aligned_attempts(
    window: _Window,
    size: int,
    cancelled: Callable[[], bool] | None,
) -> Iterator[tuple[int, bool, int, int, int]]:
    pos = 0
    while pos < size:
        _check(cancelled)
        found, end, _, count, stopped = _attempt(window, pos, cancelled)
        yield pos, found, end, count, stopped
        if found:
            pos = (end + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT
        elif count >= MIN_PACKETS:
            pos = max(
                pos + ALIGNMENT, (stopped + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT
            )
        else:
            pos += ALIGNMENT


def _gaps(start: int, end: int, ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    gaps: list[tuple[int, int]] = []
    cursor = start
    for left, right in ranges:
        if cursor < left:
            gaps.append((cursor, left))
        cursor = max(cursor, right)
    if cursor < end:
        gaps.append((cursor, end))
    return gaps


def _loose_clip(window: _Window, start: int) -> tuple[bool, int, bool, bool, int]:
    pos, count, toc = start, 0, None
    multi, changed = False, False
    while pos < window.size and count < MAX_PACKETS:
        raw = window.get(pos, 2)
        if len(raw) != 2:
            return False, pos, multi, changed, count
        length = struct.unpack("<h", raw)[0]
        amount = abs(length)
        packet = window.get(pos + 2, amount)
        if not MIN_PACKET_BYTES <= amount <= MAX_PACKET_BYTES or len(packet) != amount:
            return False, pos, multi, changed, count
        multi |= packet[0] & 3 != 0
        changed |= toc is not None and packet[0] != toc
        toc = packet[0] if toc is None else toc
        count += 1
        pos += 2 + amount
        if length < 0:
            padding_end = min(
                (pos + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT, window.size
            )
            if any(window.get(pos, padding_end - pos)):
                return False, pos, multi, changed, count
            return count >= MIN_PACKETS, padding_end, multi, changed, count
    return False, pos, multi, changed, count


def _chain_offsets(
    stream: BinaryIO,
    start: int,
    end: int,
    count: int,
    *,
    strict: bool,
    cancelled: Callable[[], bool] | None,
) -> Iterator[int]:
    """Yield starts of packet chains, vectorizing candidate byte offsets."""
    chunk_size = 256 * 1024
    overlap = count * (MAX_PACKET_BYTES + 2)
    for chunk_start in range(start, end, chunk_size):
        _check(cancelled)
        chunk_end = min(chunk_start + chunk_size, end)
        read_end = min(end, chunk_end + overlap)
        stream.seek(chunk_start)
        data = stream.read(read_end - chunk_start)
        if len(data) != read_end - chunk_start:
            return
        b = np.frombuffer(data, dtype=np.uint8)
        n = b.size
        if n < 3:
            continue
        v = b[: n - 2].astype(np.int32) | (b[1 : n - 1].astype(np.int32) << 8)
        v = np.where(v >= 32768, v - 65536, v)
        a = np.abs(v)
        t = b[2:]
        good = (a >= MIN_PACKET_BYTES) & (a <= MAX_PACKET_BYTES)
        if strict:
            good &= (t & 3) == 0
        p = np.flatnonzero(good)
        if not p.size:
            continue
        start_offsets = p.copy()
        cur = p.copy()
        sizes = a[p]
        negative = v[p] < 0
        tocs = t[p]
        keep = cur + 2 + sizes <= n
        start_offsets, cur, sizes = (
            start_offsets[keep],
            cur[keep],
            sizes[keep],
        )
        negative, tocs = negative[keep], tocs[keep]
        for _ in range(1, count):
            if not cur.size:
                break
            nxt = cur + 2 + sizes
            keep = (~negative) & (nxt + 3 <= n)
            start_offsets, tocs, nxt = (
                start_offsets[keep],
                tocs[keep],
                nxt[keep],
            )
            if not nxt.size:
                break
            next_lengths = v[nxt]
            next_sizes = np.abs(next_lengths)
            next_tocs = t[nxt]
            keep = (
                (next_sizes >= MIN_PACKET_BYTES)
                & (next_sizes <= MAX_PACKET_BYTES)
                & (nxt + 2 + next_sizes <= n)
            )
            if strict:
                keep &= next_tocs == tocs
            start_offsets, cur, sizes = (
                start_offsets[keep],
                nxt[keep],
                next_sizes[keep],
            )
            negative = next_lengths[keep] < 0
            tocs = next_tocs[keep]
        if cur.size:
            starts_global = start_offsets + chunk_start
            yield from starts_global[starts_global < chunk_end].tolist()


def _matches_head(head: bytes) -> bool:
    # At offset zero, head recognition deliberately checks lengths only.
    pos = 0
    for _ in range(MIN_PACKETS):
        if pos + 2 > len(head):
            break
        length = struct.unpack_from("<h", head, pos)[0]
        amount = abs(length)
        if not MIN_PACKET_BYTES <= amount <= MAX_PACKET_BYTES or pos + 2 + amount > len(
            head
        ):
            break
        pos += 2 + amount
    else:
        return True
    return (
        next(
            _chain_offsets(
                BytesIO(head),
                0,
                len(head),
                MIN_RUN_PACKETS,
                strict=True,
                cancelled=None,
            ),
            None,
        )
        is not None
    )


def _confirms_head(stream: BinaryIO, cancelled: Callable[[], bool]) -> bool:
    stream.seek(0, 2)
    size = stream.tell()
    window = _Window(stream, size)
    found = 0
    limit = min(size, CONFIRM_WINDOW)
    for pos, valid, _, _, _ in _aligned_attempts(window, limit, cancelled):
        if valid:
            if pos == 0:
                return True
            found += 1
            if found >= CONFIRM_CLIPS:
                return True
    return False


def _listing(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> SoundListing:
    window = _Window(stream, size)
    sounds: list[Sound] = []
    covered: list[tuple[int, int]] = []
    for pos, found, end, count, stopped in _aligned_attempts(window, size, cancelled):
        if found:
            sounds.append(Sound(str(pos), pos, end - pos))
            covered.append(
                (pos, min(size, (end + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT))
            )
            if len(sounds) > MAX_CLIPS:
                raise UnsupportedFormat("Too many audio clips")
    adpcm_sounds: list[XboxAdpcmSound] = []
    for left, right in _gaps(0, size, covered):
        adpcm_sounds.extend(
            find_xbox_adpcm(
                stream, left, right, alignment=ALIGNMENT, cancelled=cancelled
            )
        )
    sounds.extend(adpcm_sounds)
    for sound in adpcm_sounds:
        covered.append(
            (
                sound.offset,
                min(
                    size,
                    (sound.offset + sound.size + ALIGNMENT - 1)
                    // ALIGNMENT
                    * ALIGNMENT,
                ),
            )
        )
    sounds.sort(key=lambda item: item.offset)
    if len(sounds) > MAX_CLIPS:
        raise UnsupportedFormat("Too many audio clips")
    regions = _gaps(0, size, sorted(covered))

    variants_by_region: list[list[tuple[int, int]]] = []
    variant_count = 0
    variant_first = 0
    for left, right in regions:
        region_variants: list[tuple[int, int]] = []
        variants_by_region.append(region_variants)
        next_available = left
        for aligned in _chain_offsets(
            stream, left, right, MIN_PACKETS, strict=False, cancelled=cancelled
        ):
            if aligned < next_available or aligned % ALIGNMENT:
                continue
            _check(cancelled)
            valid, finish, multi, changed, count = _loose_clip(window, aligned)
            if valid and finish <= right and (multi or changed):
                if not variant_count:
                    variant_first = aligned
                variant_count += 1
                region_variants.append((aligned, finish))
                next_available = finish
            elif count >= MIN_PACKETS:
                next_available = finish

    problems: list[SoundProblem] = []
    if variant_count:
        problems.append(
            SoundProblem(
                "unread-variants",
                UnsupportedFormat(
                    f"Opus clips with several frames per packet or a changing TOC byte were not read (clips: {variant_count}); the first starts at byte {variant_first}."
                ),
            )
        )
    run_count = 0
    run_first = 0
    for (left, right), exclusions in zip(regions, variants_by_region, strict=True):
        for a, b in _gaps(left, right, exclusions):
            _check(cancelled)
            next_available = a
            for offset in _chain_offsets(
                stream, a, b, MIN_RUN_PACKETS, strict=True, cancelled=cancelled
            ):
                if offset < next_available:
                    continue
                packet_pos = offset
                toc = None
                first_packet: bytes | None = None
                varied = False
                while packet_pos < b:
                    _check(cancelled)
                    raw = window.get(packet_pos, 2)
                    if len(raw) != 2:
                        break
                    length = struct.unpack("<h", raw)[0]
                    amount = abs(length)
                    packet = window.get(packet_pos + 2, amount)
                    if not _packet_rule(length, packet, toc):
                        break
                    if first_packet is None:
                        first_packet = packet
                    elif packet != first_packet:
                        varied = True
                    toc = packet[0] if toc is None else toc
                    packet_pos += 2 + amount
                    if length < 0:
                        break
                if varied:
                    run_count += 1
                    if run_count == 1:
                        run_first = offset
                next_available = packet_pos
    if run_count:
        problems.append(
            SoundProblem(
                "unread-packets",
                MalformedFormat(
                    f"Opus packet data that is damaged or misaligned was not read (places: {run_count}); the first starts at byte {run_first}."
                ),
            )
        )
    covered_bytes = sum(right - left for left, right in covered)
    if size and covered_bytes * 2 < size:
        unread_percent = (size - covered_bytes) * 100 // size
        problems.append(
            SoundProblem(
                "mostly-unread",
                UnsupportedFormat(
                    f"{unread_percent}% of this file was not turned into clips; what that part holds is not known."
                ),
            )
        )
    return SoundListing(tuple(sounds), tuple(problems))


def _samples_per_frame(toc: int) -> int:
    config = toc >> 3
    if config < 12:
        return (480, 960, 1920, 2880)[config % 4]
    if config < 16:
        return (480, 960)[config % 2]
    return (120, 240, 480, 960)[config % 4]


class OpusPacketsReader:
    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self.stream, self.size, self.cancelled = stream, size, cancelled
        self._toc = None
        self._count = 0
        terminated = False
        pos = 0
        while pos < size and self._count < MAX_PACKETS:
            _check(cancelled)
            stream.seek(pos)
            raw = stream.read(2)
            if len(raw) != 2:
                raise MalformedFormat("Truncated Opus packet length")
            length = struct.unpack("<h", raw)[0]
            packet = stream.read(abs(length))
            if observe is not None:
                observe(raw)
                observe(packet)
            if not _packet_rule(length, packet, self._toc):
                raise MalformedFormat("Invalid Opus packet")
            self._toc = packet[0] if self._toc is None else self._toc
            self._count += 1
            pos += 2 + abs(length)
            if length < 0:
                terminated = True
                break
        if pos != size or not terminated or self._count < MIN_PACKETS:
            raise MalformedFormat("Invalid Opus clip")
        assert self._toc is not None
        channels = 2 if self._toc & 4 else 1
        self.info = PCMFormat(
            48000, channels, "f32", self._count * _samples_per_frame(self._toc)
        )

    @property
    def loop(self) -> None:
        return None

    @property
    def native_encoding(self) -> str:
        return "opus"

    def blocks(self) -> Iterator[bytes]:
        channels = self.info.channels
        extradata = (
            b"OpusHead"
            + bytes((1, channels))
            + bytes(2)
            + struct.pack("<IhB", 48000, 0, 0)
        )
        decoder = create_decoder("opus", extradata, 48000, channels)

        def decoded() -> Iterator[bytes]:
            pos = 0
            while pos < self.size:
                _check(self.cancelled)
                self.stream.seek(pos)
                length = struct.unpack("<h", self.stream.read(2))[0]
                packet = self.stream.read(abs(length))
                pos += 2 + abs(length)
                for frame in decode_packet(decoder, packet):
                    yield interleaved(frame)
            for frame in decode_packet(decoder, None):
                yield interleaved(frame)

        def bounded() -> Iterator[bytes]:
            frames = 0
            for data in decoded():
                frames += len(data) // self.info.frame_bytes
                if frames > self.info.frames:
                    raise MalformedFormat(
                        "Decoded Opus frame count differs from packet count"
                    )
                for offset in range(0, len(data), BLOCK_FRAMES * self.info.frame_bytes):
                    yield data[offset : offset + BLOCK_FRAMES * self.info.frame_bytes]
            if frames != self.info.frames:
                raise MalformedFormat(
                    "Decoded Opus frame count differs from packet count"
                )

        try:
            yield from checked_blocks(self.info, bounded())
        except ValueError as error:
            raise MalformedFormat("Invalid decoded Opus PCM block") from error

    def close(self) -> None:
        """The caller owns the stream."""


def _open(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> OpusPacketsReader:
    return OpusPacketsReader(stream, size, observe=observe, cancelled=cancelled)


@contextmanager
def _open_sound(
    source: BinaryIO,
    sound: Sound,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[AudioReader]:
    if isinstance(sound, XboxAdpcmSound):
        reader = XboxAdpcmReader(
            source, sound.size, sound.channels, XBOX_ADPCM_RATE, cancelled=cancelled
        )
        with closing(reader):
            yield reader
        return
    opus_reader = OpusPacketsReader(source, sound.size, cancelled=cancelled)
    with closing(opus_reader):
        yield opus_reader


OPUS_PACKETS_FORMAT = AudioFormat(
    "opus-packets",
    frozenset(),
    HEAD_SIZE,
    _matches_head,
    _open,
    sounds=_listing,
    open_sound=_open_sound,
    confirms_head=_confirms_head,
    unclaimed_confirm_size=UNCLAIMED_CONFIRM_SIZE,
)
