"""Bounded read-only parser for Source VPK directory trees."""

from __future__ import annotations

import struct
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

from muteinous.plugins.video_games.formats.containers.zip_archive import unsafe_name
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

SIGNATURE = 0x55AA1234
SIGNATURE_BYTES = struct.pack("<I", SIGNATURE)
EMBEDDED_ARCHIVE_INDEX = 0x7FFF
V1_HEADER_SIZE = 12
V2_HEADER_SIZE = 28
V2_EXTRA_HEADER_SIZE = V2_HEADER_SIZE - V1_HEADER_SIZE
ENTRY_RECORD_SIZE = 18
ENTRY_TERMINATOR = 0xFFFF
ABSENT_PATH_COMPONENT_BYTES = b" "
ABSENT_PATH_COMPONENT = " "
MAX_TREE_BYTES = 64 * 1024 * 1024
MAX_ENTRIES = 200_000
MAX_NAME_LENGTH = 1024
CHUNK_SIZE = 64 * 1024
DIRECTORY_FILE_SUFFIX = "_dir.vpk"
VOLUME_NUMBER_WIDTH = 3


def volume_name(filename: str, index: int) -> str:
    stem = (
        filename[: -len(DIRECTORY_FILE_SUFFIX)]
        if filename.casefold().endswith(DIRECTORY_FILE_SUFFIX)
        else None
    )
    if stem is None:
        raise MalformedFormat("VPK container name cannot have numbered volumes")
    return f"{stem}_{index:0{VOLUME_NUMBER_WIDTH}d}.vpk"


@dataclass(frozen=True, slots=True)
class VPKEntry:
    name: str
    crc32: int
    archive_index: int
    offset: int
    data_size: int
    preload: bytes
    preload_offset: int


@dataclass(frozen=True, slots=True)
class VPKDirectory:
    version: int
    header_size: int
    tree_size: int
    embedded_data_size: int
    entries: tuple[VPKEntry, ...]
    problems: tuple[tuple[str, Exception], ...]


def _cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("VPK read cancelled")


def _string(data: bytes, position: int) -> tuple[bytes, int]:
    end = data.find(b"\0", position)
    if end < 0:
        raise MalformedFormat("truncated VPK tree string")
    return data[position:end], end + 1


def read_directory(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> VPKDirectory:
    if size < V1_HEADER_SIZE:
        raise MalformedFormat("truncated VPK header")
    _cancel(cancelled)
    stream.seek(0)
    header = stream.read(V1_HEADER_SIZE)
    if len(header) != V1_HEADER_SIZE:
        raise MalformedFormat("truncated VPK header")
    signature, version, tree_size = struct.unpack("<III", header)
    if signature != SIGNATURE:
        raise MalformedFormat("invalid VPK signature")
    if version not in (1, 2):
        raise UnsupportedFormat(f"unsupported VPK version {version}")
    header_size = V1_HEADER_SIZE if version == 1 else V2_HEADER_SIZE
    if size < header_size:
        raise MalformedFormat("truncated VPK header")
    embedded = 0
    if version == 2:
        rest = stream.read(V2_EXTRA_HEADER_SIZE)
        if len(rest) != V2_EXTRA_HEADER_SIZE:
            raise MalformedFormat("truncated VPK header")
        embedded, archive_md5, other_md5, signature_size = struct.unpack("<IIII", rest)
        if (
            header_size
            + tree_size
            + embedded
            + archive_md5
            + other_md5
            + signature_size
            > size
        ):
            raise MalformedFormat("VPK sections exceed file size")
    if tree_size > MAX_TREE_BYTES:
        raise UnsupportedFormat("VPK tree exceeds supported size limit")
    if header_size + tree_size > size:
        raise MalformedFormat("VPK tree exceeds file size")
    stream.seek(header_size)
    pieces: list[bytes] = []
    remaining = tree_size
    while remaining:
        _cancel(cancelled)
        piece = stream.read(min(CHUNK_SIZE, remaining))
        if not piece:
            raise MalformedFormat("truncated VPK tree")
        pieces.append(piece)
        remaining -= len(piece)
    tree = b"".join(pieces)
    if len(tree) != tree_size:
        raise MalformedFormat("truncated VPK tree")

    pos = 0
    entries: list[VPKEntry] = []
    problems: list[tuple[str, Exception]] = []
    names: list[str] = []
    problem_index = 0
    terminated = False
    while pos < len(tree):
        _cancel(cancelled)
        extension, pos = _string(tree, pos)
        if not extension:
            terminated = True
            break
        while True:
            directory, pos = _string(tree, pos)
            if not directory:
                break
            while True:
                stem, pos = _string(tree, pos)
                if not stem:
                    break
                problem_index += 1
                if len(entries) + len(problems) >= MAX_ENTRIES:
                    raise UnsupportedFormat(
                        "VPK entry count exceeds supported size limit"
                    )
                if pos + ENTRY_RECORD_SIZE > len(tree):
                    raise MalformedFormat("truncated VPK entry record")
                crc, preload_len, archive_index, offset, data_size, terminator = (
                    struct.unpack_from("<IHHIIH", tree, pos)
                )
                pos += ENTRY_RECORD_SIZE
                if terminator != ENTRY_TERMINATOR:
                    raise MalformedFormat("invalid VPK entry terminator")
                if pos + preload_len > len(tree):
                    raise MalformedFormat("truncated VPK preload data")
                preload = tree[pos : pos + preload_len]
                preload_offset = header_size + pos
                pos += preload_len
                display_name = stem.decode("utf-8", errors="backslashreplace") + (
                    ""
                    if extension == ABSENT_PATH_COMPONENT_BYTES
                    else "." + extension.decode("utf-8", errors="backslashreplace")
                )
                if directory != ABSENT_PATH_COMPONENT_BYTES:
                    display_name = (
                        directory.decode("utf-8", errors="backslashreplace")
                        + "/"
                        + display_name
                    )
                display_name = display_name[:MAX_NAME_LENGTH]
                try:
                    parts = [stem.decode("utf-8"), extension.decode("utf-8")]
                    directory_text = directory.decode("utf-8")
                    extension_text = parts[1]
                    name = parts[0] + (
                        ""
                        if extension_text == ABSENT_PATH_COMPONENT
                        else "." + extension_text
                    )
                    if directory_text != ABSENT_PATH_COMPONENT:
                        name = directory_text + "/" + name
                    name.encode("utf-8")
                    if unsafe_name(name):
                        raise MalformedFormat("unsafe VPK name")
                    names.append(name)
                    entries.append(
                        VPKEntry(
                            display_name,
                            crc,
                            archive_index,
                            offset,
                            data_size,
                            preload,
                            preload_offset,
                        )
                    )
                except (UnicodeDecodeError, MalformedFormat) as error:
                    problems.append(
                        (
                            display_name,
                            MalformedFormat(str(error)),
                        )
                    )
    if not terminated or pos != len(tree):
        raise MalformedFormat("truncated VPK tree")
    counts = Counter(names)
    duplicates = {name for name, count in counts.items() if count > 1}
    if duplicates:
        retained: list[VPKEntry] = []
        for entry in entries:
            if entry.name in duplicates:
                problems.append((entry.name, MalformedFormat("duplicate VPK name")))
            else:
                retained.append(entry)
        entries = retained
    return VPKDirectory(
        version, header_size, tree_size, embedded, tuple(entries), tuple(problems)
    )
