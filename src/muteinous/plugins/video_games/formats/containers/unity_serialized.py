"""Bounded Unity serialized-file object table reader."""

from __future__ import annotations

import struct
from collections.abc import Callable
from typing import BinaryIO

from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_MAX_AUDIO_CLIPS = 200_000


class UnityAudioClipLimitExceeded(UnsupportedFormat):
    """A serialized file contains more retained AudioClip records than allowed."""


def objects(
    stream: BinaryIO, size: int, cancelled: Callable[[], bool] | None = None
) -> tuple[str, list[tuple[int, int, int]]]:
    """Return endian and AudioClip (path, data offset, size) records only."""

    def read(count: int) -> bytes:
        data = stream.read(count)
        if len(data) != count:
            raise MalformedFormat("truncated Unity serialized file")
        return data

    stream.seek(0)
    head = read(20)
    metadata_size, file_size, version, data_offset = struct.unpack(">4I", head[:16])
    endian_value = head[16]
    if version not in range(17, 23):
        raise UnsupportedFormat(f"Unity serialized version {version} is unsupported")
    endian = "<" if endian_value == 0 else ">" if endian_value == 1 else ""
    if not endian:
        raise MalformedFormat("invalid Unity serialized endianness")
    if version >= 22:
        extended = read(28)
        metadata_size, file_size = (
            struct.unpack(">I", extended[:4])[0],
            struct.unpack(">q", extended[4:12])[0],
        )
        data_offset = struct.unpack(">q", extended[12:20])[0]
        metadata_start = 48
    else:
        metadata_start = 20
    if (
        file_size != size
        or metadata_size > 128 * 1024 * 1024
        or metadata_start + metadata_size > size
        or data_offset < metadata_start + metadata_size
    ):
        raise MalformedFormat("invalid Unity serialized sizes")
    stream.seek(metadata_start)
    metadata = read(metadata_size)
    cursor = _Metadata(metadata, endian, version, cancelled)
    cursor.string()
    cursor.i32()
    has_tree = cursor.u8()
    types = cursor.i32()
    if types < 0 or types > 100_000:
        raise UnsupportedFormat("Unity type count exceeds limit")
    class_ids: list[int] = []
    for _ in range(types):
        cursor.check()
        class_id = cursor.i32()
        cursor.u8()
        cursor.i16()
        if class_id == 114:
            cursor.take(16)
        cursor.take(16)
        class_ids.append(class_id)
        if has_tree:
            node_count, string_size = cursor.i32(), cursor.i32()
            if (
                node_count < 0
                or node_count > 1_000_000
                or string_size < 0
                or string_size > 128 * 1024 * 1024
            ):
                raise UnsupportedFormat("Unity type tree exceeds limit")
            cursor.take(node_count * (32 if version >= 19 else 24))
            cursor.take(string_size)
            if version >= 21:
                dep_count = cursor.i32()
                if dep_count < 0 or dep_count > 1_000_000:
                    raise MalformedFormat("invalid Unity type dependencies")
                cursor.take(dep_count * 4)
    count = cursor.i32()
    if count < 0 or count > 4_000_000:
        raise UnsupportedFormat("Unity object count exceeds limit")
    records: list[tuple[int, int, int]] = []
    clip_paths: set[int] = set()
    for _ in range(count):
        cursor.check()
        relative = metadata_start + cursor.pos
        padding = (-relative) & 3
        cursor.take(padding)
        path_id = cursor.get("q")
        byte_start = cursor.get("q" if version >= 22 else "I")
        byte_size = cursor.get("I")
        type_index = cursor.i32()
        if not 0 <= type_index < len(class_ids):
            raise MalformedFormat("invalid Unity object type index")
        if (
            byte_start < 0
            or byte_size < 0
            or data_offset + byte_start + byte_size > size
        ):
            raise MalformedFormat("Unity object exceeds serialized file")
        if class_ids[type_index] == 83:
            if path_id in clip_paths:
                raise MalformedFormat("duplicate Unity AudioClip path id")
            if len(records) >= _MAX_AUDIO_CLIPS:
                raise UnityAudioClipLimitExceeded("Unity AudioClip count exceeds limit")
            clip_paths.add(path_id)
            records.append((path_id, data_offset + byte_start, byte_size))
    return endian, records


class _Metadata:
    def __init__(
        self,
        data: bytes,
        endian: str,
        version: int,
        cancelled: Callable[[], bool] | None,
    ) -> None:
        self.data, self.endian, self.version, self.cancelled, self.pos = (
            data,
            endian,
            version,
            cancelled,
            0,
        )

    def take(self, count: int) -> bytes:
        if count < 0 or count > len(self.data) - self.pos:
            raise MalformedFormat("truncated Unity serialized metadata")
        value = self.data[self.pos : self.pos + count]
        self.pos += count
        return value

    def get(self, fmt: str) -> int:
        try:
            return int(
                struct.unpack(self.endian + fmt, self.take(struct.calcsize(fmt)))[0]
            )
        except struct.error as error:
            raise MalformedFormat("invalid Unity serialized metadata") from error

    def i32(self) -> int:
        return self.get("i")

    def i16(self) -> int:
        return self.get("h")

    def u8(self) -> int:
        return self.get("B")

    def string(self) -> str:
        end = self.data.find(b"\0", self.pos)
        if end < 0:
            raise MalformedFormat("invalid Unity serialized string")
        try:
            value = self.data[self.pos : end].decode("utf-8")
        except UnicodeDecodeError as error:
            raise MalformedFormat("invalid Unity serialized UTF-8") from error
        self.pos = end + 1
        return value

    def check(self) -> None:
        if self.cancelled is not None and self.cancelled():
            raise ReadCancelled("Unity serialized reading cancelled")
