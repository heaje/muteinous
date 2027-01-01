"""SEAD (.sab/.mab) bank handling."""

from __future__ import annotations

import struct
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    OpenVolume,
    Sound,
    SoundListing,
    StageBank,
)
from muteinous.plugins.video_games.formats.audio.reading import read_within
from muteinous.plugins.video_games.formats.audio.staged import (
    StagedVgmstreamBank,
    decoder_instance,
    refuse_whole_bank_reader,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    SkippedContent,
    UnsupportedFormat,
)

_ENCRYPTED = "encrypted SEAD audio is not supported"
HEADER_SIZE = 0x10
SECTION_ENTRY_SIZE = 0x10
DEFAULT_FILENAME_SIZE = 0x0F
TABLE_ALIGNMENT = 16
MATERIAL_HEADER_SIZE = 0x20
MATERIAL_READ_BUFFER_SIZE = 4096
HCA_CODEC_ID = 7
HCA_EXTRADATA_HEADER_SIZE = 0x10
HCA_ENCRYPTION_FLAG_OFFSET = 0x0D
MINIMUM_HCA_HEADER_LENGTH = 8
COOKED_PACKAGE_TAG_SIZE = 4
YS7_SAI_MAGIC = b"YS7_SAI\0"
YS7_SAI_RECORD_SIZES = {1: 1024, 5: 1216}
YS7_SAI_HEADER_SIZES = (36, 40, 72)
YS7_SAI_RECORD_COUNTS = (0, 1, 8, 9)


def find_embedded_bank(
    head: bytes, total: int, *, cooked_tag: bool = True
) -> tuple[int, int] | None:
    """Find a little-endian SEAD bank, optionally before a cooked package tag."""
    start = 1
    while True:
        tag = head.find(b"abf", start)
        if tag < 0:
            return None
        offset = tag - 1
        start = tag + 1
        if head[offset] not in (ord("s"), ord("m")):
            continue
        if offset + HEADER_SIZE > len(head):
            continue
        little_probe = struct.unpack_from("<H", head, offset + 0x06)[0]
        big_probe = struct.unpack_from(">H", head, offset + 0x06)[0]
        if little_probe > big_probe:
            continue
        declared = struct.unpack_from("<I", head, offset + 0x0C)[0]
        size = declared
        end = offset + size
        if (
            size >= HEADER_SIZE
            and end <= total
            and (not cooked_tag or end == total - COOKED_PACKAGE_TAG_SIZE)
        ):
            return offset, size


def _read(stream: BinaryIO, offset: int, count: int, size: int) -> bytes:
    return read_within(
        stream,
        offset,
        count,
        size,
        outside="SEAD structure exceeds file",
        truncated="truncated SEAD structure",
    )


def _is_ys7_sai_table(stream: BinaryIO, size: int) -> bool:
    if size < 36:
        return False
    header = _read(stream, 0, 12, size)
    if header[:8] != YS7_SAI_MAGIC:
        return False
    version = struct.unpack_from(">I", header, 8)[0]
    record_size = YS7_SAI_RECORD_SIZES.get(version)
    return record_size is not None and any(
        size == header_size + count * record_size
        for header_size in YS7_SAI_HEADER_SIZES
        for count in YS7_SAI_RECORD_COUNTS
    )


def _check_header(stream: BinaryIO, size: int, max_bytes: int) -> bytes:
    if size > max_bytes:
        raise UnsupportedFormat(f"bank exceeds the {describe_limit(max_bytes)} limit")
    magic = _read(stream, 0, 4, size)
    if magic not in (b"sabf", b"mabf"):
        if _is_ys7_sai_table(stream, size):
            raise SkippedContent("YS7_SAI table, not a SEAD bank")
        raise UnsupportedFormat("not a SEAD bank")
    endian_probe = _read(stream, 0x06, 2, size)
    little_probe = struct.unpack("<H", endian_probe)[0]
    big_probe = struct.unpack(">H", endian_probe)[0]
    if little_probe > big_probe:
        raise UnsupportedFormat("big-endian SEAD is unsupported")
    declared = struct.unpack("<I", _read(stream, 0x0C, 4, size))[0]
    if declared != size:
        raise MalformedFormat("invalid SEAD file size")
    return magic


def _section_layout(stream: BinaryIO, size: int, magic: bytes) -> int:
    filename_size = _read(stream, 9, 1, size)[0] or DEFAULT_FILENAME_SIZE
    table = (HEADER_SIZE + filename_size + 1 + TABLE_ALIGNMENT - 1) & ~(
        TABLE_ALIGNMENT - 1
    )
    tags = (
        (b"snd ", b"seq ", b"trk ", b"mtrl")
        if magic == b"sabf"
        else (b"musc", b"inst", b"mtrl")
    )
    material_offset: int | None = None
    for expected in tags:
        raw = _read(stream, table, SECTION_ENTRY_SIZE, size)
        if raw[:4] != expected:
            raise MalformedFormat("invalid SEAD section table order")
        offset = struct.unpack_from("<I", raw, 8)[0]
        if expected == b"mtrl":
            material_offset = offset
        table += SECTION_ENTRY_SIZE
    if material_offset is None or material_offset >= size:
        raise MalformedFormat("invalid SEAD material section offset")
    return material_offset


def _check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("SEAD read cancelled")


def _empty_placeholder(stream: BinaryIO, material: int, size: int) -> bool:
    codec = _read(stream, material + 5, 1, size)[0]
    if codec != 0:
        return False
    extra_size = struct.unpack("<I", _read(stream, material + 0x14, 4, size))[0]
    stream_size = struct.unpack("<I", _read(stream, material + 0x18, 4, size))[0]
    return bool(extra_size == 0 and stream_size == 0)


def _material_offsets(
    stream: BinaryIO,
    size: int,
    section: int,
    cancelled: Callable[[], bool] | None = None,
) -> list[int]:
    count = struct.unpack("<H", _read(stream, section + 4, 2, size))[0]
    offsets: list[int] = []
    table = _read(stream, section + 0x10, count * 4, size) if count else b""
    for index, (stored,) in enumerate(struct.iter_unpack("<I", table)):
        _check_cancelled(cancelled)
        if stored < size:
            material = section + stored
            if material + MATERIAL_HEADER_SIZE > size:
                raise MalformedFormat("SEAD structure exceeds file")
            offsets.append(material)
    return offsets


def _listing(
    stream: BinaryIO,
    size: int,
    *,
    max_bytes: int,
    cancelled: Callable[[], bool] | None = None,
) -> SoundListing:
    magic = _check_header(stream, size, max_bytes)
    section = _section_layout(stream, size, magic)
    if not _material_offsets(stream, size, section, cancelled):
        return SoundListing(())
    return SoundListing((Sound("0", 0, size),))


def _check_material(
    path: Path, index: int, cancelled: Callable[[], bool] | None, max_bytes: int
) -> None:
    size = path.stat().st_size
    # Checked once per sound; its material reads are scattered.
    with path.open("rb", buffering=MATERIAL_READ_BUFFER_SIZE) as stream:
        magic = _check_header(stream, size, max_bytes)
        section = _section_layout(stream, size, magic)
        offsets = _material_offsets(stream, size, section, cancelled)
        if not 1 <= index <= len(offsets):
            raise MalformedFormat("SEAD subsong index is out of range")
        material = offsets[index - 1]
        if _empty_placeholder(stream, material, size):
            raise SkippedContent("SEAD codec 0 sound is empty")
        codec = _read(stream, material + 5, 1, size)[0]
        if codec == 0:
            raise UnsupportedFormat("SEAD codec 0 sound with data is not supported")
        if codec != HCA_CODEC_ID:
            return
        extra_size = struct.unpack("<I", _read(stream, material + 0x14, 4, size))[0]
        extra = material + MATERIAL_HEADER_SIZE
        extra_end = extra + extra_size
        if extra_end > size:
            raise MalformedFormat("invalid SEAD material extradata")
        if extra_size < HCA_EXTRADATA_HEADER_SIZE:
            raise MalformedFormat("truncated SEAD HCA extradata")
        if _read(stream, extra + HCA_ENCRYPTION_FLAG_OFFSET, 1, size)[0]:
            raise UnsupportedFormat(_ENCRYPTED)
        hca = extra + HCA_EXTRADATA_HEADER_SIZE
        header_length = struct.unpack(">H", _read(stream, hca + 6, 2, size))[0]
        if header_length < MINIMUM_HCA_HEADER_LENGTH or hca + header_length > extra_end:
            raise MalformedFormat("truncated or invalid SEAD HCA header")
        hca_end = hca + header_length
        position = hca + 8
        while position + 6 <= hca_end:
            _check_cancelled(cancelled)
            chunk = _read(stream, position, 4, size)
            if bytes(byte & 0x7F for byte in chunk) == b"ciph":
                value = struct.unpack(">H", _read(stream, position + 4, 2, size))[0]
                if value:
                    raise UnsupportedFormat(_ENCRYPTED)
            position += 1


def _known_empty_count(
    path: Path, cancelled: Callable[[], bool] | None, max_bytes: int
) -> int | None:
    _check_cancelled(cancelled)
    size = path.stat().st_size
    with path.open("rb", buffering=MATERIAL_READ_BUFFER_SIZE) as stream:
        magic = _check_header(stream, size, max_bytes)
        section = _section_layout(stream, size, magic)
        offsets = _material_offsets(stream, size, section, cancelled)
        for material in offsets:
            _check_cancelled(cancelled)
            if not _empty_placeholder(stream, material, size):
                return None
        return len(offsets)


def sead_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> int:
        if size > limits.max_bank_bytes:
            return 0
        _listing(stream, size, max_bytes=limits.max_bank_bytes, cancelled=cancelled)
        decoder_instance(decoder)
        return size

    def stage(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> StagedVgmstreamBank:
        magic = _check_header(stream, size, limits.max_bank_bytes)
        return StagedVgmstreamBank(
            stream,
            size,
            ".sab" if magic == b"sabf" else ".mab",
            "sead",
            decoder,
            None,
            cancelled,
            max_bytes=limits.max_bank_bytes,
            before_open=lambda path, index, check_cancelled: _check_material(
                path, index, check_cancelled, limits.max_bank_bytes
            ),
            known_count=lambda path, check_cancelled: _known_empty_count(
                path, check_cancelled, limits.max_bank_bytes
            ),
        )

    stage_bank: StageBank = stage
    return AudioFormat(
        "sead",
        frozenset({".sab", ".mab"}),
        4,
        lambda head: head.startswith((b"sabf", b"mabf")),
        refuse_whole_bank_reader,
        "vgmstream-r2168",
        lambda stream, size, **kwargs: _listing(
            stream, size, max_bytes=limits.max_bank_bytes, **kwargs
        ),
        stage=stage_bank,
        minimum_temporary=minimum_temporary,
    )
