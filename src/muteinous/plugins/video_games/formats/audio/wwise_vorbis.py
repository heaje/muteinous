"""In-place packet silencing for the supported Wwise Vorbis layout."""

from __future__ import annotations

import struct
from array import array
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import numpy as np

from muteinous.core.audio.pcm import PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.core.temporary_space import require_temporary_space
from muteinous.infrastructure.tools import (
    ToolCancelled,
    ToolError,
    ToolLimitExceeded,
    ToolUnavailable,
)
from muteinous.infrastructure.tools.vgmstream import DecodedWave, VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.ogg_vorbis_writer import (
    _select_packets,
)
from muteinous.plugins.video_games.formats.audio.temporary import temporary_directory
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_WINDOW = 64 * 1024


@dataclass(frozen=True, slots=True)
class VorbisLayout:
    channels: int
    rate: int
    frames: int
    blocksizes: tuple[int, int]
    mode_bits: int
    offsets: array[int]
    sizes: array[int]
    positions: array[int]


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Wwise Vorbis operation cancelled")


class _Bits:
    def __init__(self, data: bytes) -> None:
        self.data, self.position = data, 0

    def read(self, count: int) -> int:
        if self.position + count > len(self.data) * 8:
            raise MalformedFormat("Truncated Wwise Vorbis setup")
        value = sum(
            ((self.data[i >> 3] >> (i & 7)) & 1) << bit
            for bit, i in enumerate(range(self.position, self.position + count))
        )
        self.position += count
        return value


def _setup(data: bytes, channels: int) -> tuple[list[int], int]:
    bits = _Bits(data)
    codebooks = bits.read(8) + 1
    for _ in range(codebooks):
        bits.read(10)
    floors = bits.read(6) + 1
    for _ in range(floors):
        partitions = bits.read(5)
        if not partitions:
            raise UnsupportedFormat("Wwise Vorbis floor has no partitions")
        classes = [bits.read(4) for _ in range(partitions)]
        dimensions = []
        for _ in range(max(classes) + 1):
            dim, subclasses = bits.read(3) + 1, bits.read(2)
            dimensions.append(dim)
            if subclasses and bits.read(8) >= codebooks:
                raise MalformedFormat("Invalid Wwise Vorbis floor masterbook")
            for _ in range(1 << subclasses):
                book = bits.read(8)
                if book and book - 1 >= codebooks:
                    raise MalformedFormat("Invalid Wwise Vorbis floor book")
        bits.read(2)
        rangebits = bits.read(4)
        for cls in classes:
            bits.read(dimensions[cls] * rangebits)
    residues = bits.read(6) + 1
    for _ in range(residues):
        if bits.read(2) > 2:
            raise UnsupportedFormat("Unsupported Wwise Vorbis residue type")
        bits.read(24 * 3)
        classifications = bits.read(6) + 1
        if bits.read(8) >= codebooks:
            raise MalformedFormat("Invalid Wwise Vorbis residue classbook")
        cascades = []
        for _ in range(classifications):
            low, flag = bits.read(3), bits.read(1)
            cascades.append(low | (bits.read(5) << 3 if flag else 0))
        for cascade in cascades:
            for bit in range(8):
                if cascade & (1 << bit) and bits.read(8) >= codebooks:
                    raise MalformedFormat("Invalid Wwise Vorbis residue book")
    mappings = bits.read(6) + 1
    for _ in range(mappings):
        submaps = bits.read(4) + 1 if bits.read(1) else 1
        if bits.read(1):
            steps = bits.read(8) + 1
            width = (channels - 1).bit_length()
            for _ in range(steps):
                magnitude, angle = bits.read(width), bits.read(width)
                if magnitude == angle or max(magnitude, angle) >= channels:
                    raise MalformedFormat("Invalid Wwise Vorbis coupling")
        if bits.read(2):
            raise MalformedFormat("Invalid Wwise Vorbis mapping reserved bits")
        if submaps > 1:
            for _ in range(channels):
                if bits.read(4) >= submaps:
                    raise MalformedFormat("Invalid Wwise Vorbis channel mux")
        for _ in range(submaps):
            bits.read(8)
            if bits.read(8) >= floors or bits.read(8) >= residues:
                raise MalformedFormat("Invalid Wwise Vorbis submap")
    flags = []
    for _ in range(bits.read(6) + 1):
        flags.append(bits.read(1))
        if bits.read(8) >= mappings:
            raise MalformedFormat("Invalid Wwise Vorbis mode mapping")
    if (bits.position + 7) // 8 != len(data):
        raise MalformedFormat("Wwise Vorbis setup size mismatch")
    mode_bits = (len(flags) - 1).bit_length()
    if mode_bits == 0 or 0 not in flags or 1 not in flags:
        raise UnsupportedFormat("Wwise Vorbis needs short and long modes")
    return flags, mode_bits


def read_vorbis_layout(
    stream: BinaryIO,
    offset: int,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> VorbisLayout:
    """Read and validate a complete Wwise Vorbis packet layout."""
    if offset < 0 or size < 12:
        raise MalformedFormat("Invalid Wwise Vorbis region")
    stream.seek(offset)
    if len(stream.read(4)) != 4:
        raise MalformedFormat("Truncated Wwise Vorbis RIFF header")
    stream.seek(offset)
    if stream.read(4) != b"RIFF":
        raise UnsupportedFormat("Only little-endian RIFF Wwise Vorbis is supported")
    stream.seek(offset + 8)
    if len(stream.read(4)) != 4:
        raise MalformedFormat("Truncated Wwise Vorbis form header")
    stream.seek(offset + 8)
    if stream.read(4) != b"WAVE":
        raise MalformedFormat("Invalid Wwise RIFF/WAVE form")
    pos, fmt, data_chunk, forbidden = 12, None, None, False
    while pos < size:
        _check(cancelled)
        remain = size - pos
        stream.seek(offset + pos)
        if remain < 8:
            tail = stream.read(remain)
            if len(tail) != remain or any(tail):
                raise MalformedFormat("Invalid Wwise trailing bytes")
            break
        header = stream.read(8)
        if len(header) != 8:
            raise MalformedFormat("Truncated Wwise Vorbis chunk header")
        name, length = struct.unpack("<4sI", header)
        body, end = pos + 8, pos + 8 + length
        if end > size:
            raise MalformedFormat("Wwise chunk exceeds region")
        if name in (b"vorb", b"meta"):
            forbidden = True
        if name == b"fmt ":
            if fmt is not None or length != 0x42:
                raise MalformedFormat("Invalid Wwise Vorbis fmt chunk")
            raw = stream.read(length)
            if len(raw) != length:
                raise MalformedFormat("Truncated Wwise Vorbis fmt chunk")
            tag, channels, rate = struct.unpack_from("<HHI", raw)
            if tag != 0xFFFF or not 1 <= channels <= 32 or rate == 0:
                raise UnsupportedFormat("Unsupported Wwise Vorbis format")
            if struct.unpack_from("<HHH", raw, 0x0C) != (0, 0, 0x30):
                raise MalformedFormat("Invalid Wwise Vorbis fmt fields")
            frames = struct.unpack_from("<I", raw, 0x18)[0]
            seek_size, first = struct.unpack_from("<II", raw, 0x28)
            short_exp, long_exp = raw[0x40:0x42]
            if not frames or seek_size % 4 or not 6 <= short_exp < long_exp <= 13:
                raise MalformedFormat("Invalid Wwise Vorbis block or frame values")
            fmt = (
                channels,
                rate,
                frames,
                seek_size,
                first,
                1 << short_exp,
                1 << long_exp,
            )
        elif name == b"data":
            if data_chunk is not None:
                raise MalformedFormat("Duplicate Wwise Vorbis data chunk")
            data_chunk = body, length
        pos = end
    if forbidden:
        raise UnsupportedFormat("Wwise Vorbis vorb and meta chunks are unsupported")
    if fmt is None or data_chunk is None:
        raise MalformedFormat("Missing Wwise Vorbis fmt or data chunk")
    channels, rate, frames, seek_size, first, short, long = fmt
    data_start, data_size = data_chunk
    if first < seek_size + 2 or first > data_size:
        raise MalformedFormat("Invalid Wwise Vorbis first packet offset")
    stream.seek(offset + data_start + seek_size)
    raw_size = stream.read(2)
    if len(raw_size) != 2:
        raise MalformedFormat("Missing Wwise Vorbis setup packet")
    setup_size = struct.unpack("<H", raw_size)[0]
    if not setup_size or seek_size + 2 + setup_size != first:
        raise MalformedFormat("Wwise Vorbis setup offset mismatch")
    setup = stream.read(setup_size)
    if len(setup) != setup_size:
        raise MalformedFormat("Truncated Wwise Vorbis setup")
    modes, mode_bits = _setup(setup, channels)
    offsets, sizes, positions = array("Q"), array("I"), array("Q")
    cursor, previous, saw_modified = first, 0, False
    while cursor < data_size:
        _check(cancelled)
        stream.seek(offset + data_start + cursor)
        header = stream.read(2)
        if len(header) != 2:
            raise MalformedFormat("Truncated Wwise Vorbis packet size")
        packet_size = struct.unpack("<H", header)[0]
        payload = cursor + 2
        if packet_size < 1 or payload + packet_size > data_size:
            raise MalformedFormat("Invalid Wwise Vorbis packet size")
        first_byte = stream.read(1)
        if len(first_byte) != 1:
            raise MalformedFormat("Truncated Wwise Vorbis packet")
        mode = first_byte[0] & ((1 << mode_bits) - 1)
        if mode >= len(modes):
            raise MalformedFormat("Invalid Wwise Vorbis mode")
        saw_modified |= bool(first_byte[0] & 1)
        block = long if modes[mode] else short
        positions.append(
            0 if not positions else positions[-1] + (previous + block) // 4
        )
        offsets.append(data_start + payload)
        sizes.append(packet_size)
        previous, cursor = block, payload + packet_size
    if not sizes or not saw_modified:
        raise MalformedFormat("Missing modified Wwise Vorbis audio packet")
    if abs(positions[-1] - frames) > long:
        raise MalformedFormat("Wwise Vorbis sample count mismatch")
    return VorbisLayout(
        channels, rate, frames, (short, long), mode_bits, offsets, sizes, positions
    )


def _selection(layout: VorbisLayout, instruction: AudioInstruction) -> set[int]:
    if instruction.style is not AudioStyle.SILENCE:
        raise UnsupportedFormat("Only silence censorship is supported")
    info = PCMFormat(layout.rate, layout.channels, "s16", layout.frames)
    return _select_packets(
        layout.positions, span_frames(info, instruction.cuts), layout.frames
    )


def censored_vorbis_blocks(
    stream: BinaryIO,
    offset: int,
    size: int,
    instruction: AudioInstruction,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[bytes]:
    """Yield a Wwise Vorbis region with selected audio packets silenced."""
    layout = read_vorbis_layout(stream, offset, size, cancelled=cancelled)
    selected = _selection(layout, instruction)
    packets = sorted((int(layout.offsets[i]), int(layout.sizes[i])) for i in selected)
    cursor = 0
    first = 0
    while cursor < size:
        _check(cancelled)
        amount = min(_WINDOW, size - cursor)
        stream.seek(offset + cursor)
        block = bytearray(stream.read(amount))
        if len(block) != amount:
            raise MalformedFormat("Wwise Vorbis region ended during copy")
        end = cursor + amount
        while first < len(packets) and packets[first][0] + packets[first][1] <= cursor:
            first += 1
        packet_index = first
        while packet_index < len(packets) and packets[packet_index][0] < end:
            packet, length = packets[packet_index]
            lo, hi = max(cursor, packet), min(end, packet + length)
            if lo < hi:
                if lo == packet:
                    block[lo - cursor] &= (1 << layout.mode_bits) - 1
                if hi > packet + 1:
                    block[max(lo, packet + 1) - cursor : hi - cursor] = bytes(
                        hi - max(lo, packet + 1)
                    )
            packet_index += 1
        yield bytes(block)
        cursor = end


def verify_silenced_bytes(
    original: BinaryIO,
    original_offset: int,
    staged: BinaryIO,
    staged_offset: int,
    length: int,
    layout: VorbisLayout,
    instruction: AudioInstruction,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    """Verify only selected Wwise Vorbis packets changed as specified."""
    if length < 0:
        raise MalformedFormat("Invalid staged Wwise Vorbis length")
    selected = _selection(layout, instruction)
    permitted = sorted((int(layout.offsets[i]), int(layout.sizes[i])) for i in selected)
    pos = 0
    first = 0
    while pos < length:
        _check(cancelled)
        amount = min(_WINDOW, length - pos)
        original.seek(original_offset + pos)
        staged.seek(staged_offset + pos)
        left, right = original.read(amount), staged.read(amount)
        if len(left) != amount or len(right) != amount:
            raise MalformedFormat("Short staged Wwise Vorbis region")
        expected = bytearray(left)
        end = pos + amount
        while (
            first < len(permitted) and permitted[first][0] + permitted[first][1] <= pos
        ):
            first += 1
        packet_index = first
        while packet_index < len(permitted) and permitted[packet_index][0] < end:
            packet, packet_size = permitted[packet_index]
            lo, hi = max(pos, packet), min(pos + amount, packet + packet_size)
            if lo < hi:
                if lo == packet:
                    expected[lo - pos] &= (1 << layout.mode_bits) - 1
                if hi > packet + 1:
                    expected[max(lo, packet + 1) - pos : hi - pos] = bytes(
                        hi - max(lo, packet + 1)
                    )
            packet_index += 1
        if right != expected:
            raise MalformedFormat("Staged Wwise Vorbis bytes are invalid")
        pos += amount


def _decoded_piece_is_silent(piece: bytes, representation: str) -> bool:
    """Test whether a decoded PCM byte slice contains only zero-valued samples."""
    if representation == "f32":
        return not bool(np.frombuffer(piece, dtype="<f4").any())
    return not any(piece)


def verify_decoded(
    original: Path,
    censored: Path,
    layout: VorbisLayout,
    instruction: AudioInstruction,
    decoder: VgmstreamDecoder,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    """Verify decoded silence and preservation around Wwise Vorbis cuts."""
    try:
        with temporary_directory() as first_dir, temporary_directory() as second_dir:
            require_temporary_space(original.stat().st_size + censored.stat().st_size)
            a = decoder.decode(original, Path(first_dir), cancelled=cancelled)
            b = decoder.decode(censored, Path(second_dir), cancelled=cancelled)
            if "Wwise" not in a.source_format or "Wwise" not in b.source_format:
                raise MalformedFormat("Decoder did not identify Wwise media")
            if a.pcm != b.pcm or (a.pcm.channels, a.pcm.rate, a.pcm.frames) != (
                layout.channels,
                layout.rate,
                layout.frames,
            ):
                raise MalformedFormat("Decoded Wwise Vorbis format differs")
            ranges = span_frames(
                PCMFormat(layout.rate, layout.channels, "s16", layout.frames),
                instruction.cuts,
            )
            long = layout.blocksizes[1]
            near = sorted(
                (max(0, lo - long), min(layout.frames, hi + long)) for lo, hi in ranges
            )
            frame_bytes = layout.channels * a.pcm.width
            for start in range(0, layout.frames, 4096):
                _check(cancelled)
                count = min(4096, layout.frames - start)
                end = start + count

                def read(decoded: DecodedWave) -> bytes:
                    with decoded.path.open("rb") as source:
                        source.seek(decoded.data_offset + start * frame_bytes)
                        raw = source.read(count * frame_bytes)
                    if len(raw) != count * frame_bytes:
                        raise MalformedFormat("Short decoded Wwise Vorbis PCM")
                    return raw

                left, right = read(a), read(b)
                for lo, hi in ranges:
                    overlap_start = max(start, lo)
                    overlap_end = min(end, hi)
                    if overlap_start < overlap_end:
                        byte_start = (overlap_start - start) * frame_bytes
                        byte_end = (overlap_end - start) * frame_bytes
                        if not _decoded_piece_is_silent(
                            right[byte_start:byte_end], a.pcm.representation
                        ):
                            raise MalformedFormat(
                                "Decoded Wwise Vorbis censorship failed"
                            )
                cursor = start
                for lo, hi in near:
                    gap_end = min(lo, end)
                    if cursor < gap_end:
                        byte_start = (cursor - start) * frame_bytes
                        byte_end = (gap_end - start) * frame_bytes
                        if left[byte_start:byte_end] != right[byte_start:byte_end]:
                            raise MalformedFormat(
                                "Decoded Wwise Vorbis censorship failed"
                            )
                    cursor = max(cursor, hi)
                if cursor < end:
                    byte_start = (cursor - start) * frame_bytes
                    if left[byte_start:] != right[byte_start:]:
                        raise MalformedFormat("Decoded Wwise Vorbis censorship failed")
    except ToolCancelled as error:
        raise ReadCancelled(str(error)) from error
    except (ToolUnavailable, ToolLimitExceeded) as error:
        raise UnsupportedFormat(str(error)) from error
    except ToolError as error:
        raise MalformedFormat(str(error)) from error
