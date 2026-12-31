"""Layer III frame parsing and reservoir-aware audio replacement."""

from dataclasses import dataclass

from muteinous.plugins.video_games.formats.audio.mp3 import _header
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)


@dataclass(frozen=True, slots=True)
class Mp3Frame:
    offset: int
    size: int
    version: int
    channels: int
    samples: int
    mode: int
    side_offset: int
    area_offset: int
    area_size: int
    stream_start: int
    begin: int
    data_size: int


def _side_size(version: int, channels: int) -> int:
    if version == 1:
        return 17 if channels == 1 else 32
    return 9 if channels == 1 else 17


def _bits(data: bytes, start: int, count: int) -> int:
    value = 0
    for position in range(start, start + count):
        value = (value << 1) | ((data[position // 8] >> (7 - position % 8)) & 1)
    return value


def _inspect(
    data: bytes, offset: int, stream_start: int, end: int | None = None
) -> tuple[Mp3Frame, int]:
    boundary = len(data) if end is None else end
    if offset + 4 > boundary:
        raise MalformedFormat("Truncated MP3 frame header")
    header = _header(data[offset : offset + 4])
    if header is None:
        raise MalformedFormat("Invalid MP3 frame header")
    if header.size < 4 or offset + header.size > boundary:
        raise MalformedFormat("Truncated MP3 frame")
    mode = data[offset + 3] >> 6
    crc_size = 0 if data[offset + 1] & 1 else 2
    side_offset = offset + 4 + crc_size
    side_size = _side_size(header.version, header.channels)
    area_offset = side_offset + side_size
    if area_offset > offset + header.size:
        raise MalformedFormat("MP3 frame is too small for side information")
    side = data[side_offset:area_offset]
    begin_bits = 9 if header.version == 1 else 8
    begin = _bits(side, 0, begin_bits)
    record_bits = 59 if header.version == 1 else 63
    granules = 2 if header.version == 1 else 1
    cursor = begin_bits + (
        5
        if header.version == 1 and header.channels == 1
        else 3
        if header.version == 1
        else 1
        if header.channels == 1
        else 2
    )
    if header.version == 1:
        cursor += 4 * header.channels
    total_bits = 0
    for _ in range(granules * header.channels):
        total_bits += _bits(side, cursor, 12)
        cursor += record_bits
    frame = Mp3Frame(
        offset,
        header.size,
        header.version,
        header.channels,
        header.samples,
        mode,
        side_offset,
        area_offset,
        offset + header.size - area_offset,
        stream_start,
        begin,
        (total_bits + 7) // 8,
    )
    return frame, offset + header.size


def parse_frames(
    data: bytes, start: int, end: int, *, skip_first: bool
) -> list[Mp3Frame]:
    if start < 0 or end < start or end > len(data):
        raise MalformedFormat("Invalid MP3 frame bounds")
    result: list[Mp3Frame] = []
    offset = start
    stream = 0
    first_signature: tuple[int, int, int] | None = None
    frame_count = 0
    while offset < end:
        try:
            frame, next_offset = _inspect(data, offset, stream, end)
        except MalformedFormat as error:
            if not any(data[offset:end]):
                break
            raise error
        signature = (frame.version, frame.channels, data[offset + 2] >> 2 & 3)
        if first_signature is None:
            first_signature = signature
        elif signature != first_signature:
            raise MalformedFormat("MP3 stream changes version, rate, or channels")
        skipped = frame_count == 0 and skip_first
        if not skipped:
            if frame.begin > frame.stream_start:
                raise UnsupportedFormat("MP3 frame data begins before the stream")
            if (
                frame.stream_start - frame.begin + frame.data_size
                > frame.stream_start + frame.area_size
            ):
                raise MalformedFormat("MP3 frame data exceeds its main-data area")
            result.append(frame)
            stream += frame.area_size
        offset = next_offset
        frame_count += 1
    return result


def split_frames(raw: bytes) -> list[bytes]:
    frames: list[bytes] = []
    offset = 0
    while offset < len(raw):
        frame, next_offset = _inspect(raw, offset, 0)
        frames.append(raw[offset:next_offset])
        offset = next_offset
    return frames


def _set_bits(data: bytearray, start: int, count: int, value: int) -> None:
    for index in range(count):
        bit = (value >> (count - index - 1)) & 1
        position = start + index
        mask = 1 << (7 - position % 8)
        data[position // 8] = (data[position // 8] & ~mask) | (
            bit << (7 - position % 8)
        )


def _crc(header: bytes, side: bytes) -> bytes:
    crc = 0xFFFF
    for byte in header[2:4] + side:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ (0x8005 if crc & 0x8000 else 0)) & 0xFFFF
    return crc.to_bytes(2, "big")


def _music_crc(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def refresh_lame_music_crc(
    output: bytearray, source: bytes, tag_frame: Mp3Frame
) -> list[tuple[int, int]]:
    start = tag_frame.offset
    end = start + tag_frame.size
    crc_size = 0 if source[start + 1] & 1 else 2
    side_size = _side_size(tag_frame.version, tag_frame.channels)
    cursor = start + 4 + crc_size + side_size
    if source[cursor : cursor + 4] not in (b"Xing", b"Info") or cursor + 8 > end:
        return []
    flags = int.from_bytes(source[cursor + 4 : cursor + 8], "big")
    cursor += 8
    for bit, length in ((1, 4), (2, 4), (4, 100), (8, 4)):
        if flags & bit:
            cursor += length
    extension = cursor
    music_crc_offset = extension + 32
    tag_crc_offset = extension + 34
    if tag_crc_offset + 2 > end or source[extension : extension + 4] not in (
        b"LAME",
        b"Lavf",
        b"Lavc",
    ):
        return []
    music_length = int.from_bytes(source[extension + 28 : extension + 32], "big")
    music_start = end
    music_end = start + music_length
    if music_end < music_start or music_end > len(source):
        return []
    original_music_crc = int.from_bytes(
        source[music_crc_offset : music_crc_offset + 2], "big"
    )
    if _music_crc(source[music_start:music_end]) != original_music_crc:
        return []
    output[music_crc_offset : music_crc_offset + 2] = _music_crc(
        bytes(output[music_start:music_end])
    ).to_bytes(2, "big")
    output[tag_crc_offset : tag_crc_offset + 2] = _music_crc(
        bytes(output[start:tag_crc_offset])
    ).to_bytes(2, "big")
    return [
        (music_crc_offset, music_crc_offset + 2),
        (tag_crc_offset, tag_crc_offset + 2),
    ]


def transplant(
    output: bytearray, frames: list[Mp3Frame], first: int, new_frames: list[bytes]
) -> list[tuple[int, int]]:
    if not new_frames or first < 0 or first + len(new_frames) > len(frames):
        raise MalformedFormat("Invalid MP3 replacement run")
    originals = frames[first : first + len(new_frames)]
    parsed_new = [split_frames(raw) for raw in new_frames]
    if any(len(value) != 1 for value in parsed_new):
        raise MalformedFormat("Each replacement must contain one MP3 frame")
    prepared: list[tuple[Mp3Frame, bytes, bytes, int]] = []
    for original, [raw] in zip(originals, parsed_new):
        replacement, _ = _inspect(raw, 0, 0)
        old_header = bytes(output[original.offset : original.offset + 4])
        old_info = _header(old_header)
        new_info = _header(raw[:4])
        if old_info is None or new_info is None:
            raise MalformedFormat("Invalid MP3 replacement header")
        if (old_info.version, old_info.channels, old_header[2] >> 2 & 3) != (
            new_info.version,
            new_info.channels,
            raw[2] >> 2 & 3,
        ):
            raise MalformedFormat("Replacement MP3 format differs")
        if replacement.begin != 0:
            raise MalformedFormat("Replacement frame is not self-contained")
        prepared.append((replacement, raw, old_header, original.area_size))
    j = first + len(new_frames)
    pool_start = frames[first].stream_start - frames[first].begin
    pool_end = (
        frames[j].stream_start - frames[j].begin
        if j < len(frames)
        else frames[-1].stream_start + frames[-1].area_size
    )
    if pool_start < 0 or pool_end < pool_start:
        raise UnsupportedFormat("Invalid MP3 reservoir pool")
    cursor = pool_start
    writes: list[tuple[int, bytes]] = []
    areas: list[tuple[int, bytes]] = []
    for original, (replacement, raw, old_header, _) in zip(originals, prepared):
        if replacement.data_size > replacement.area_size:
            raise MalformedFormat("Replacement data exceeds its frame area")
        data = raw[
            replacement.area_offset : replacement.area_offset + replacement.data_size
        ]
        max_begin = 511 if original.version == 1 else 255
        position = max(cursor, original.stream_start - max_begin)
        stop = position + len(data)
        if (
            position > original.stream_start
            or stop > original.stream_start + original.area_size
            or stop > pool_end
        ):
            raise UnsupportedFormat("Replacement audio does not fit the reservoir pool")
        side = bytearray(raw[replacement.side_offset : replacement.area_offset])
        _set_bits(
            side, 0, 9 if original.version == 1 else 8, original.stream_start - position
        )
        header = old_header[:3] + bytes([(old_header[3] & 0x0F) | (raw[3] & 0xF0)])
        header_side = (
            header
            + (_crc(header, bytes(side)) if not (old_header[1] & 1) else b"")
            + bytes(side)
        )
        writes.append((original.offset, header_side))
        areas.append((position, data))
        cursor = stop
    pool = bytearray(pool_end - pool_start)
    for position, data in areas:
        pool[position - pool_start : position - pool_start + len(data)] = data
    # Map stream pool positions into file-area extents.
    pool_writes: list[tuple[int, bytes]] = []
    for frame in frames:
        lo = max(pool_start, frame.stream_start)
        hi = min(pool_end, frame.stream_start + frame.area_size)
        if lo < hi:
            pool_writes.append(
                (
                    frame.area_offset + lo - frame.stream_start,
                    bytes(pool[lo - pool_start : hi - pool_start]),
                )
            )
    ranges = [(offset, offset + len(value)) for offset, value in writes]
    ranges.extend((offset, offset + len(value)) for offset, value in pool_writes)
    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(ranges):
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
        else:
            merged.append((lo, hi))
    if any(lo < 0 or hi > len(output) for lo, hi in merged):
        raise UnsupportedFormat("MP3 output does not contain the parsed frames")
    for offset, value in writes + pool_writes:
        output[offset : offset + len(value)] = value
    return merged
