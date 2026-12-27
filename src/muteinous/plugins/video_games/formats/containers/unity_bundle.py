"""Bounded read-only view of UnityFS block streams."""

from __future__ import annotations

import re
import struct
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import BinaryIO, cast

import lz4.block  # type: ignore[import-untyped]

from muteinous.plugins.video_games.formats.containers.unity_lzma import (
    LZMA_BLOCK_MODE,
    UnityLzmaStore,
    decompress_info,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_MAX_INFO = 64 * 1024 * 1024
_MAX_BLOCK = 16 * 1024 * 1024
_MAX_BLOCKS = 1_000_000
_MAX_LZMA_TOTAL = 4 * 1024 * 1024 * 1024
COMPRESSION_MASK = 0x3F
STORED_COMPRESSION_MODE = 0
SUPPORTED_FORMAT_VERSIONS = (6, 7, 8)
KNOWN_ARCHIVE_FLAGS_MASK = 0x2FF
BLOCK_INFO_AT_END_FLAG = 0x80
PADDING_OR_VENDOR_ENCRYPTION_FLAG = 0x200
KNOWN_BLOCK_FLAGS_MASK = 0x7F
MAX_CSTRING_BYTES = 4096
MAX_NODE_NAME_LENGTH = 1024
MAX_NODE_COUNT = 100_000
LZ4_COMPRESSION_MODES = (2, 3)


@dataclass(frozen=True, slots=True)
class UnityLayout:
    blocks: tuple[tuple[int, int, int, int], ...]
    starts: tuple[int, ...]
    nodes: tuple[tuple[int, int, int, str], ...]
    uncompressed_size: int
    lzma_store: UnityLzmaStore | None = dataclass_field(default=None, compare=False)


def _cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Unity bundle reading cancelled")


class _Reader:
    def __init__(self, data: bytes, endian: str = ">") -> None:
        self.data = data
        self.pos = 0
        self.endian = endian

    def take(self, count: int) -> bytes:
        if count < 0 or count > len(self.data) - self.pos:
            raise MalformedFormat("truncated Unity bundle structure")
        result = self.data[self.pos : self.pos + count]
        self.pos += count
        return result

    def uint(self, fmt: str = "I") -> int:
        return int(struct.unpack(self.endian + fmt, self.take(struct.calcsize(fmt)))[0])

    def cstring(self, maximum: int = MAX_CSTRING_BYTES) -> str:
        end = self.data.find(
            b"\0", self.pos, min(len(self.data), self.pos + maximum + 1)
        )
        if end < 0:
            raise MalformedFormat("invalid Unity string")
        try:
            value = self.data[self.pos : end].decode("utf-8")
        except UnicodeDecodeError as error:
            raise MalformedFormat("invalid Unity UTF-8 string") from error
        self.pos = end + 1
        return value


class UnityBlockView:
    """Independent seekable uncompressed-stream view with a one-block cache."""

    def __init__(
        self,
        source: BinaryIO,
        blocks: tuple[tuple[int, int, int, int], ...],
        starts: tuple[int, ...],
        start: int,
        size: int,
        lzma_store: UnityLzmaStore | None = None,
    ) -> None:
        self.source, self.blocks, self.starts, self.start, self.size = (
            source,
            blocks,
            starts,
            start,
            size,
        )
        self.position = 0
        self.lzma_store = lzma_store
        self.cache_index: int | None = None
        self.cache = b""

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            target = offset
        elif whence == 1:
            target = self.position + offset
        elif whence == 2:
            target = self.size + offset
        else:
            raise MalformedFormat("invalid Unity stream seek")
        if target < 0:
            raise MalformedFormat("negative Unity stream seek")
        self.position = target
        return target

    def tell(self) -> int:
        return self.position

    def _block(self, index: int) -> bytes:
        if index == self.cache_index:
            return self.cache
        offset, compressed, unpacked, mode = self.blocks[index]
        self.source.seek(offset)
        raw = self.source.read(compressed)
        if len(raw) != compressed:
            raise MalformedFormat("truncated Unity data block")
        try:
            data = cast(bytes, lz4.block.decompress(raw, uncompressed_size=unpacked))
        except (lz4.block.LZ4BlockError, ValueError, OverflowError) as error:
            raise MalformedFormat("corrupt Unity LZ4 block") from error
        if len(data) != unpacked:
            raise MalformedFormat("invalid Unity block size")
        self.cache_index, self.cache = index, data
        return data

    def read(self, count: int = -1) -> bytes:
        remaining = self.size - self.position
        wanted = remaining if count < 0 else min(count, remaining)
        parts: list[bytes] = []
        while wanted:
            absolute_position = self.start + self.position
            index = bisect_right(self.starts, absolute_position) - 1
            if index < 0 or index >= len(self.blocks):
                break
            block_start = self.starts[index]
            _, compressed, unpacked, mode = self.blocks[index]
            local = absolute_position - block_start
            amount = min(wanted, unpacked - local)
            if mode == STORED_COMPRESSION_MODE:
                self.source.seek(self.blocks[index][0] + local)
                part = self.source.read(amount)
                if len(part) != amount:
                    raise MalformedFormat("truncated Unity data block")
            elif mode == LZMA_BLOCK_MODE:
                if self.lzma_store is None:
                    raise MalformedFormat("Unity LZMA store is unavailable")
                part = self.lzma_store.read(index, local, amount, self.source)
            else:
                data = self._block(index)
                part = data[local : local + amount]
            parts.append(part)
            self.position += len(part)
            wanted -= len(part)
        return b"".join(parts)

    def seekable(self) -> bool:
        return True


class UnityBundle:
    def __init__(
        self, source: BinaryIO, size: int, cancelled: Callable[[], bool] | None = None
    ) -> None:
        try:
            source.seek(0)
            header_bytes = bytearray()

            def read_header(count: int) -> bytes:
                block = source.read(count)
                if len(block) != count:
                    raise MalformedFormat("truncated UnityFS header")
                header_bytes.extend(block)
                return block

            def read_header_string(maximum: int = MAX_CSTRING_BYTES) -> None:
                for _ in range(maximum + 1):
                    if read_header(1) == b"\0":
                        return
                raise MalformedFormat("invalid Unity string")

            if read_header(8) != b"UnityFS\0":
                raise UnsupportedFormat("Unity bundle signature is not UnityFS")
            read_header(4)
            read_header_string()
            read_header_string()
            read_header(20)
            header = _Reader(bytes(header_bytes))
            source.seek(0)
            signature = header.cstring(32)
            if signature != "UnityFS":
                raise UnsupportedFormat("Unity bundle signature is not UnityFS")
            version = header.uint()
            if version not in SUPPORTED_FORMAT_VERSIONS:
                raise UnsupportedFormat("unsupported UnityFS version")
            header.cstring()
            revision = header.cstring()
            total = header.uint("q")
            info_compressed, info_size, flags = (
                header.uint(),
                header.uint(),
                header.uint(),
            )
            if total != size or info_compressed > _MAX_INFO or info_size > _MAX_INFO:
                raise MalformedFormat("invalid UnityFS sizes")
            compression = flags & COMPRESSION_MASK
            if compression not in (
                STORED_COMPRESSION_MODE,
                LZMA_BLOCK_MODE,
                *LZ4_COMPRESSION_MODES,
            ):
                raise UnsupportedFormat("unsupported UnityFS compression")
            if flags & ~KNOWN_ARCHIVE_FLAGS_MASK:
                raise UnsupportedFormat("encrypted or unknown UnityFS flags")
            align = version >= 7 or (
                version == 6
                and revision.startswith("2019.4.")
                and tuple(map(int, re.findall(r"\d+", revision)[:3])) >= (2019, 4, 15)
            )
            aligned_end = (header.pos + 15) & ~15 if align else header.pos
            release = tuple(map(int, re.findall(r"\d+", revision)[:3]))
            major_minor_patch = (release + (0, 0, 0))[:3]
            major, minor, patch = major_minor_patch
            supported_200 = (
                (major == 2020 and (minor, patch) >= (3, 34))
                or (major == 2021 and (minor, patch) >= (3, 2))
                or (major == 2022 and (minor, patch) >= (1, 1))
                or major >= 2023
            )
            if flags & PADDING_OR_VENDOR_ENCRYPTION_FLAG and not supported_200:
                raise UnsupportedFormat(
                    "legacy UnityFS 0x200 vendor encryption is unsupported"
                )
            if flags & BLOCK_INFO_AT_END_FLAG:
                info_offset = size - info_compressed
                data_start = (
                    (aligned_end + 15) & ~15
                    if flags & PADDING_OR_VENDOR_ENCRYPTION_FLAG
                    else aligned_end
                )
            else:
                info_offset = aligned_end
                data_start = aligned_end + info_compressed
                if flags & PADDING_OR_VENDOR_ENCRYPTION_FLAG:
                    data_start = (data_start + 15) & ~15
            source.seek(info_offset)
            encoded = source.read(info_compressed)
            if len(encoded) != info_compressed:
                raise MalformedFormat("truncated UnityFS block info")
            try:
                info = (
                    encoded
                    if compression == STORED_COMPRESSION_MODE
                    else (
                        decompress_info(encoded, info_size)
                        if compression == LZMA_BLOCK_MODE
                        else lz4.block.decompress(encoded, uncompressed_size=info_size)
                    )
                )
            except MalformedFormat, UnsupportedFormat:
                raise
            except (lz4.block.LZ4BlockError, ValueError, OverflowError) as error:
                raise MalformedFormat("corrupt UnityFS block info") from error
            if len(info) != info_size:
                raise MalformedFormat("invalid UnityFS block info size")
            reader = _Reader(info)
            reader.take(16)
            count = reader.uint()
            if count > _MAX_BLOCKS:
                raise UnsupportedFormat("too many UnityFS blocks")
            blocks: list[tuple[int, int, int, int]] = []
            starts: list[int] = []
            uncompressed_total = 0
            compressed_total = 0
            for _ in range(count):
                _cancel(cancelled)
                unpacked, compressed, block_flags = (
                    reader.uint(),
                    reader.uint(),
                    reader.uint("H"),
                )
                mode = block_flags & COMPRESSION_MASK
                if (
                    mode
                    not in (
                        STORED_COMPRESSION_MODE,
                        LZMA_BLOCK_MODE,
                        *LZ4_COMPRESSION_MODES,
                    )
                    or block_flags & ~KNOWN_BLOCK_FLAGS_MASK
                ):
                    raise UnsupportedFormat("unsupported UnityFS block flags")
                if mode == STORED_COMPRESSION_MODE and compressed != unpacked:
                    raise MalformedFormat("invalid uncompressed UnityFS block")
                if mode in LZ4_COMPRESSION_MODES and (
                    unpacked > _MAX_BLOCK or compressed > _MAX_BLOCK * 2
                ):
                    raise UnsupportedFormat("UnityFS compressed block exceeds limit")
                blocks.append(
                    (data_start + compressed_total, compressed, unpacked, mode)
                )
                starts.append(uncompressed_total)
                compressed_total += compressed
                uncompressed_total += unpacked
            node_count = reader.uint()
            if node_count > MAX_NODE_COUNT:
                raise UnsupportedFormat("too many UnityFS nodes")
            nodes: list[tuple[int, int, int, str]] = []
            names: set[str] = set()
            for _ in range(node_count):
                _cancel(cancelled)
                offset, node_size, node_flags = (
                    reader.uint("q"),
                    reader.uint("q"),
                    reader.uint(),
                )
                name = reader.cstring(MAX_CSTRING_BYTES)
                if (
                    not name
                    or len(name) > MAX_NODE_NAME_LENGTH
                    or name in names
                    or "::" in name
                    or any(
                        ord(character) < 32 or 0x7F <= ord(character) <= 0x9F
                        for character in name
                    )
                ):
                    raise MalformedFormat("invalid UnityFS node name")
                if (
                    offset < 0
                    or node_size < 0
                    or offset + node_size > uncompressed_total
                ):
                    raise MalformedFormat("UnityFS node exceeds stream")
                names.add(name)
                nodes.append((offset, node_size, node_flags, name))
            data_limit = info_offset if flags & BLOCK_INFO_AT_END_FLAG else size
            if (
                sum(block[2] for block in blocks if block[3] == LZMA_BLOCK_MODE)
                > _MAX_LZMA_TOTAL
            ):
                raise UnsupportedFormat("Unity LZMA data exceeds bundle limit")
            if reader.pos != len(info) or data_start + compressed_total > data_limit:
                raise MalformedFormat("invalid UnityFS block table")
            self.source = source
            block_tuple = tuple(blocks)
            self.layout = UnityLayout(
                block_tuple,
                tuple(starts),
                tuple(nodes),
                uncompressed_total,
                UnityLzmaStore(block_tuple, cancelled)
                if any(block[3] == LZMA_BLOCK_MODE for block in block_tuple)
                else None,
            )
        except (struct.error, OverflowError, ValueError) as error:
            if isinstance(error, (MalformedFormat, UnsupportedFormat)):
                raise
            raise MalformedFormat("invalid UnityFS structure") from error

    def view(self, offset: int, size: int) -> UnityBlockView:
        if offset < 0 or size < 0 or offset + size > self.layout.uncompressed_size:
            raise MalformedFormat("UnityFS view exceeds stream")
        return UnityBlockView(
            self.source,
            self.layout.blocks,
            self.layout.starts,
            offset,
            size,
            self.layout.lzma_store,
        )

    def close(self) -> None:
        if self.layout.lzma_store is not None:
            self.layout.lzma_store.close()

    @property
    def nodes(self) -> tuple[tuple[int, int, int, str], ...]:
        return self.layout.nodes
