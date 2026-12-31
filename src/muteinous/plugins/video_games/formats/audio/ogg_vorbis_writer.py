"""Packet-preserving silence edits for loose Ogg Vorbis streams."""

from __future__ import annotations

import struct
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import BinaryIO

import numpy as np

from muteinous.core.audio.pcm import PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import AudioReader
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT, ogg_checksum
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


class _Bits:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.position = 0

    def read(self, count: int) -> int:
        if count < 0 or self.position + count > len(self.data) * 8:
            raise MalformedFormat("Truncated Vorbis setup header")
        value = 0
        for bit in range(count):
            value |= ((self.data[self.position >> 3] >> (self.position & 7)) & 1) << bit
            self.position += 1
        return value

    def skip(self, count: int) -> None:
        if count < 0 or self.position + count > len(self.data) * 8:
            raise MalformedFormat("Truncated Vorbis setup header")
        self.position += count


def _ilog(value: int) -> int:
    return value.bit_length()


def _setup(data: bytes, channels: int) -> list[int]:
    if not data.startswith(b"\x05vorbis"):
        raise MalformedFormat("Invalid Vorbis setup header")
    bits = _Bits(data[7:])
    codebooks = bits.read(8) + 1
    for _ in range(codebooks):
        if bits.read(24) != 0x564342:
            raise MalformedFormat("Invalid Vorbis codebook sync")
        dimensions, entries, ordered = bits.read(16), bits.read(24), bits.read(1)
        if dimensions == 0 or entries == 0:
            raise MalformedFormat("Invalid Vorbis codebook dimensions")
        if not ordered:
            sparse = bits.read(1)
            for _ in range(entries):
                if not sparse or bits.read(1):
                    bits.skip(5)
        else:
            current, length = 0, bits.read(5) + 1
            while current < entries:
                if length > 32:
                    raise MalformedFormat("Invalid ordered Vorbis codebook")
                number = bits.read(_ilog(entries - current))
                if current + number > entries:
                    raise MalformedFormat("Invalid ordered Vorbis codebook")
                current += number
                length += 1
        lookup = bits.read(4)
        if lookup > 2:
            raise MalformedFormat("Invalid Vorbis codebook lookup")
        if lookup:
            bits.skip(32 + 32)
            value_bits = bits.read(4) + 1
            bits.skip(1)
            if lookup == 1:
                if dimensions >= entries.bit_length():
                    count = 1
                else:
                    low, high = 1, entries + 1
                    while low + 1 < high:
                        middle = (low + high) // 2
                        if middle**dimensions <= entries:
                            low = middle
                        else:
                            high = middle
                    count = low
            else:
                count = entries * dimensions
            bits.skip(count * value_bits)
    for _ in range(bits.read(6) + 1):
        if bits.read(16) != 0:
            raise MalformedFormat("Unsupported Vorbis time transform")
    for _ in range(bits.read(6) + 1):
        floor = bits.read(16)
        if floor == 0:
            bits.skip(8 + 16 + 16 + 6 + 8)
            for _ in range(bits.read(4) + 1):
                bits.skip(8)
        elif floor == 1:
            partitions = bits.read(5)
            classes = [bits.read(4) for _ in range(partitions)]
            floor_dimensions: list[int] = []
            for cls in range(max(classes, default=-1) + 1):
                dim, subclasses = bits.read(3) + 1, bits.read(2)
                floor_dimensions.append(dim)
                if subclasses:
                    bits.skip(8)
                bits.skip((1 << subclasses) * 8)
            bits.skip(2)
            rangebits = bits.read(4)
            for cls in classes:
                bits.skip(floor_dimensions[cls] * rangebits)
        else:
            raise UnsupportedFormat("Unsupported Vorbis floor type")
    for _ in range(bits.read(6) + 1):
        if bits.read(16) > 2:
            raise UnsupportedFormat("Unsupported Vorbis residue type")
        bits.skip(24 * 3)
        classifications = bits.read(6) + 1
        bits.skip(8)
        cascades = []
        for _ in range(classifications):
            low = bits.read(3)
            high = bits.read(5) if bits.read(1) else 0
            cascades.append(high * 8 + low)
        for cascade in cascades:
            for bit in range(8):
                if cascade & (1 << bit):
                    bits.skip(8)
    mapping_count = bits.read(6) + 1
    for _ in range(mapping_count):
        if bits.read(16) != 0:
            raise UnsupportedFormat("Unsupported Vorbis mapping type")
        submaps = bits.read(4) + 1 if bits.read(1) else 1
        if bits.read(1):
            for _ in range(bits.read(8) + 1):
                bits.skip(2 * _ilog(channels - 1))
        if bits.read(2):
            raise MalformedFormat("Invalid Vorbis mapping reserved bits")
        if submaps > 1:
            bits.skip(channels * 4)
        bits.skip(submaps * 24)
    blockflags, mappings = [], []
    for _ in range(bits.read(6) + 1):
        blockflags.append(bits.read(1))
        if bits.read(16) or bits.read(16):
            raise UnsupportedFormat("Unsupported Vorbis mode transform")
        mappings.append(bits.read(8))
        if mappings[-1] >= mapping_count:
            raise MalformedFormat("Invalid Vorbis mode mapping")
    if bits.read(1) != 1:
        raise MalformedFormat("Missing Vorbis setup framing bit")
    return blockflags


def _select_packets(
    positions: Sequence[int], ranges: Sequence[tuple[int, int]], frames: int
) -> set[int]:
    selected: set[int] = set()
    for lo, hi in ranges:
        j = max(0, bisect_right(positions, lo) - 1)
        k = bisect_left(positions, hi)
        if hi >= frames or k == len(positions):
            k = len(positions) - 1
        selected.update(range(j, k + 1))
    return selected


def _silent_packet(packet_length: int, prefix: bytes, header_bits: int) -> bytes:
    result = bytearray(packet_length)
    for bit in range(header_bits):
        result[bit >> 3] |= prefix[bit >> 3] & (1 << (bit & 7))
    return bytes(result)


def _cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Ogg Vorbis writing cancelled")


def _parse_pages(
    stream: BinaryIO, size: int, cancelled: Callable[[], bool] | None
) -> tuple[
    list[tuple[int, bytes, bytes]],
    list[tuple[int, bytes, list[tuple[int, int, int]]]],
]:
    pages: list[tuple[int, bytes, bytes]] = []
    packets: list[tuple[int, bytes, list[tuple[int, int, int]]]] = []
    current = bytearray()
    packet_length = 0
    prefix = bytearray()
    segments: list[tuple[int, int, int]] = []
    position = packet_index = 0
    while position < size:
        _cancel(cancelled)
        stream.seek(position)
        header = stream.read(27)
        if len(header) != 27:
            raise MalformedFormat("Truncated Ogg page")
        count = header[26]
        lacing = stream.read(count)
        payload = stream.read(sum(lacing))
        if len(lacing) != count or len(payload) != sum(lacing):
            raise MalformedFormat("Truncated Ogg page payload")
        page_end = position + len(header) + count + len(payload)
        pages.append((position, header, lacing))
        offset = 0
        for length in lacing:
            segments.append((len(pages) - 1, offset, length))
            packet_length += length
            if packet_index < 3:
                current.extend(payload[offset : offset + length])
            elif len(prefix) < 2:
                prefix.extend(payload[offset : offset + min(length, 2 - len(prefix))])
            offset += length
            if length < 255:
                packets.append(
                    (
                        packet_length,
                        bytes(current[:2]) if packet_index < 3 else bytes(prefix),
                        segments,
                    )
                )
                current, prefix, segments = bytearray(), bytearray(), []
                packet_length = 0
                packet_index += 1
        position = page_end
    if packet_length:
        raise MalformedFormat("Incomplete Ogg packet")
    return pages, packets


def _packet_data(
    stream: BinaryIO,
    pages: Sequence[tuple[int, bytes, bytes]],
    segments: Sequence[tuple[int, int, int]],
) -> bytes:
    result = bytearray()
    for page, offset, amount in segments:
        start, header, lacing = pages[page]
        stream.seek(start + len(header) + len(lacing) + offset)
        data = stream.read(amount)
        if len(data) != amount:
            raise MalformedFormat("Truncated Ogg packet")
        result.extend(data)
    return bytes(result)


def write_censored_vorbis(
    source: Path,
    staged: Path,
    instruction: AudioInstruction,
    *,
    fingerprint: SourceFingerprint,
    pcm: PCMFormat,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    created = False
    try:
        with open_stable_source(source) as (stream, size):
            hasher = SourceHasher()
            reader = OGG_FORMAT.open(
                stream, size, observe=hasher.update, cancelled=cancelled
            )
            try:
                if reader.native_encoding != "vorbis":
                    raise UnsupportedFormat("Only Ogg Vorbis can be written")
                if hasher.bytes_read != size or hasher.fingerprint() != fingerprint:
                    raise StaleSourceEvidenceError(
                        "Ogg Vorbis source fingerprint changed"
                    )
                if reader.info != pcm:
                    raise StaleSourceEvidenceError("Ogg Vorbis PCM format changed")
                if instruction.style is not AudioStyle.SILENCE:
                    raise UnsupportedFormat("Only silence censorship is supported")
                stream.seek(0)
                pages, packets = _parse_pages(stream, size, cancelled)
                if len(packets) < 4:
                    raise MalformedFormat("Vorbis stream has no audio packets")
                headers = []
                for index in range(3):
                    length, _, segs = packets[index]
                    headers.append(_packet_data(stream, pages, segs))
                    if len(headers[-1]) != length:
                        raise MalformedFormat("Invalid Vorbis header packet")
                ident = headers[0]
                if len(ident) != 30 or not ident.startswith(b"\x01vorbis"):
                    raise MalformedFormat("Invalid Vorbis identification header")
                channels = ident[11]
                blockbyte = ident[28]
                block0, block1 = 1 << (blockbyte & 15), 1 << (blockbyte >> 4)
                modeflags = _setup(headers[2], channels)
                mode_count = len(modeflags)
                packet_modes: list[tuple[int, int]] = []
                audio = packets[3:]
                for length, prefix, _ in audio:
                    if length == 0:
                        raise MalformedFormat("Empty Vorbis audio packet")
                    bit = _Bits(prefix)
                    if bit.read(1):
                        raise UnsupportedFormat("Invalid Vorbis audio packet type")
                    mode = bit.read(_ilog(mode_count - 1))
                    if mode >= mode_count:
                        raise MalformedFormat("Invalid Vorbis mode number")
                    header_bits = 1 + _ilog(mode_count - 1) + 2 * modeflags[mode]
                    if length * 8 < header_bits:
                        raise MalformedFormat("Truncated Vorbis audio packet")
                    if modeflags[mode]:
                        bit.read(1)
                        bit.read(1)
                    packet_modes.append((mode, header_bits))
                positions = [0]
                for previous, current in zip(packet_modes, packet_modes[1:]):
                    previous_block = block1 if modeflags[previous[0]] else block0
                    current_block = block1 if modeflags[current[0]] else block0
                    positions.append(
                        positions[-1] + (previous_block + current_block) // 4
                    )
                ranges = span_frames(pcm, instruction.cuts)
                selected = _select_packets(positions, ranges, pcm.frames)
                replacements = {
                    i: _silent_packet(audio[i][0], audio[i][1], packet_modes[i][1])
                    for i in selected
                }
                edits: dict[int, list[tuple[int, bytes]]] = {}
                for packet_i, replacement in replacements.items():
                    packet_offset = 0
                    for page_i, payload_offset, amount in audio[packet_i][2]:
                        edits.setdefault(page_i, []).append(
                            (
                                payload_offset,
                                replacement[packet_offset : packet_offset + amount],
                            )
                        )
                        packet_offset += amount
                with staged.open("xb") as output:
                    created = True
                    for page_index, (start, header, lacing) in enumerate(pages):
                        _cancel(cancelled)
                        stream.seek(start + len(header) + len(lacing))
                        payload = stream.read(sum(lacing))
                        if len(payload) != sum(lacing):
                            raise MalformedFormat("Truncated Ogg page payload")
                        mutable = bytearray(header + lacing + payload)
                        page_edits = edits.get(page_index)
                        if page_edits:
                            for offset, replacement in page_edits:
                                begin = 27 + len(lacing) + offset
                                mutable[begin : begin + len(replacement)] = replacement
                            mutable[22:26] = bytes(4)
                            struct.pack_into(
                                "<I", mutable, 22, ogg_checksum(bytes(mutable))
                            )
                        output.write(mutable)
                out_hash = SourceHasher()
                with staged.open("rb") as verify:
                    staged_size = staged.stat().st_size
                    staged_reader = OGG_FORMAT.open(
                        verify,
                        staged_size,
                        observe=out_hash.update,
                        cancelled=cancelled,
                    )
                    try:
                        if (
                            staged_size != size
                            or staged_reader.info != pcm
                            or staged_reader.native_encoding != "vorbis"
                        ):
                            raise MalformedFormat(
                                "Staged Vorbis failed format validation"
                            )
                        verify.seek(0)
                        new_pages, new_packets = _parse_pages(
                            verify, staged_size, cancelled
                        )
                        if len(new_pages) != len(pages) or len(new_packets) != len(
                            packets
                        ):
                            raise MalformedFormat("Staged Ogg layout changed")
                        for old, new in zip(pages, new_pages, strict=True):
                            if (
                                old[1][:22] != new[1][:22]
                                or old[1][26:] != new[1][26:]
                                or old[2] != new[2]
                            ):
                                raise MalformedFormat("Staged Ogg page layout changed")
                        for index in range(3):
                            if headers[index] != _packet_data(
                                verify, new_pages, new_packets[index][2]
                            ):
                                raise MalformedFormat("Staged Vorbis header changed")
                        _verify_audio(
                            reader, staged_reader, pcm, ranges, block1, cancelled
                        )
                    finally:
                        staged_reader.close()
                return out_hash.fingerprint()
            finally:
                reader.close()
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(f"Could not remove staged Ogg Vorbis: {cleanup_error}")
        raise


def _verify_audio(
    source_reader: AudioReader,
    staged_reader: AudioReader,
    pcm: PCMFormat,
    ranges: Sequence[tuple[int, int]],
    margin: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    """The long block size bounds all overlap from neighboring Vorbis packets."""
    source_blocks, staged_blocks = (
        iter(source_reader.blocks()),
        iter(staged_reader.blocks()),
    )
    position = 0
    while True:
        _cancel(cancelled)
        try:
            first = next(source_blocks)
        except StopIteration:
            first = b""
        try:
            second = next(staged_blocks)
        except StopIteration:
            second = b""
        if len(first) != len(second):
            raise MalformedFormat("Decoded source and staged frame counts differ")
        if not first:
            break
        a = np.frombuffer(first, dtype="<f4").reshape(-1, pcm.channels)
        b = np.frombuffer(second, dtype="<f4").reshape(-1, pcm.channels)
        inside = np.zeros(len(a), dtype=np.bool_)
        near = np.zeros(len(a), dtype=np.bool_)
        for lo, hi in ranges:
            first_inside = max(0, lo - position)
            last_inside = min(len(a), hi - position)
            if first_inside < last_inside:
                inside[first_inside:last_inside] = True
            first_near = max(0, lo - margin - position)
            last_near = min(len(a), hi + margin - position)
            if first_near < last_near:
                near[first_near:last_near] = True
        if np.any(b[inside] != 0.0):
            raise MalformedFormat("Staged Vorbis did not silence requested frames")
        if not np.array_equal(a[~near], b[~near]):
            raise MalformedFormat("Staged Vorbis changed audio outside edit margin")
        position += len(a)
