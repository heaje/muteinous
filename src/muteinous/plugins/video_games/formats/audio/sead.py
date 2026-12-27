"""SEAD (.sab/.mab) bank handling."""

from __future__ import annotations

import struct
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    StageBank,
)
from muteinous.plugins.video_games.formats.audio.staged import (
    MAX_BANK_BYTES,
    StagedVgmstreamBank,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_ENCRYPTED = "encrypted SEAD audio is not supported"
HEADER_SIZE = 0x10
SECTION_ENTRY_SIZE = 0x10
DEFAULT_FILENAME_SIZE = 0x0F
TABLE_ALIGNMENT = 16
MATERIAL_HEADER_SIZE = 0x20
HCA_CODEC_ID = 7
HCA_EXTRADATA_HEADER_SIZE = 0x10
HCA_ENCRYPTION_FLAG_OFFSET = 0x0D
MINIMUM_HCA_HEADER_LENGTH = 8


def _read(stream: BinaryIO, offset: int, count: int, size: int) -> bytes:
    if offset < 0 or count < 0 or offset + count > size:
        raise MalformedFormat("SEAD structure exceeds file")
    stream.seek(offset)
    value = stream.read(count)
    if len(value) != count:
        raise MalformedFormat("truncated SEAD structure")
    return value


def _check_header(stream: BinaryIO, size: int) -> bytes:
    if size > MAX_BANK_BYTES:
        raise UnsupportedFormat("bank exceeds the 2 GiB limit")
    magic = _read(stream, 0, 4, size)
    if magic not in (b"sabf", b"mabf"):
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


def _material_offsets(
    stream: BinaryIO,
    size: int,
    section: int,
    cancelled: Callable[[], bool] | None = None,
) -> list[int]:
    count = struct.unpack("<H", _read(stream, section + 4, 2, size))[0]
    offsets: list[int] = []
    for index in range(count):
        _check_cancelled(cancelled)
        stored = struct.unpack(
            "<I", _read(stream, section + 0x10 + 4 * index, 4, size)
        )[0]
        if stored < size:
            material = section + stored
            _read(stream, material, MATERIAL_HEADER_SIZE, size)
            offsets.append(material)
    return offsets


def _listing(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> SoundListing:
    magic = _check_header(stream, size)
    section = _section_layout(stream, size, magic)
    _material_offsets(stream, size, section, cancelled)
    return SoundListing((Sound("0", 0, size),))


def _check_unencrypted(
    path: Path, index: int, cancelled: Callable[[], bool] | None
) -> None:
    size = path.stat().st_size
    with path.open("rb") as stream:
        magic = _check_header(stream, size)
        section = _section_layout(stream, size, magic)
        offsets = _material_offsets(stream, size, section, cancelled)
        if not 1 <= index <= len(offsets):
            raise MalformedFormat("SEAD subsong index is out of range")
        material = offsets[index - 1]
        codec = _read(stream, material + 5, 1, size)[0]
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


def _no_plain_reader(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> AudioReader:
    raise UnsupportedFormat("bank formats do not have a whole-file reader")


def sead_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
) -> AudioFormat:
    def stage(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> StagedVgmstreamBank:
        magic = _check_header(stream, size)
        return StagedVgmstreamBank(
            stream,
            size,
            ".sab" if magic == b"sabf" else ".mab",
            "sead",
            decoder,
            None,
            cancelled,
            _check_unencrypted,
        )

    stage_bank: StageBank = stage
    return AudioFormat(
        "sead",
        frozenset({".sab", ".mab"}),
        4,
        lambda head: head.startswith((b"sabf", b"mabf")),
        _no_plain_reader,
        "vgmstream-r2168",
        _listing,
        stage=stage_bank,
    )
