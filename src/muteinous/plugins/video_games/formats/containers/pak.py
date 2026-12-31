"""Bounded, read-only reader for standard Unreal pak indexes and entries."""

from __future__ import annotations

import hashlib
import struct
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from typing import BinaryIO, NoReturn

from Crypto.Cipher import AES

from muteinous.core.archive_key import ArchiveKey
from muteinous.plugins.video_games.formats.containers.compression import decode_block
from muteinous.plugins.video_games.formats.containers.zip_archive import unsafe_name
from muteinous.plugins.video_games.formats.errors import (
    IncorrectKey,
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    SkippedContent,
    UnsupportedFormat,
)

MAGIC = 0x5A6F12E1
MAX_INDEX_BYTES = 256 * 1024 * 1024
MAX_ENTRIES = 1_000_000
MAX_NAME_LENGTH = 1024
MAX_BLOCK_OUTPUT = 16 * 1024 * 1024
MAX_BLOCK_STORED = 32 * 1024 * 1024
MAX_TOTAL_BLOCKS = 4_000_000
MAX_TOTAL_PATH_CHARACTERS = 128 * 1024 * 1024
CHUNK_SIZE = 64 * 1024
# Decoder types an Oodle stream header can name.
_OODLE_DECODERS = frozenset({2, 5, 6, 10, 11, 12})
_NUMBER_STRUCTS = {fmt: struct.Struct(fmt) for fmt in ("<i", "<I", "<Q", "<B")}


@dataclass(frozen=True, slots=True)
class PakFooter:
    version: int
    offset: int
    index_offset: int
    index_size: int
    index_hash: bytes
    encrypted_index: bool
    frozen: bool
    methods: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PakEntry:
    path: str
    offset: int
    stored_size: int
    size: int
    selector: int
    blocks: tuple[tuple[int, int], ...]
    encrypted: bool
    flags: int
    block_size: int
    digest: bytes | None
    deleted: bool = False


@dataclass(frozen=True, slots=True)
class PakDirectory:
    footer: PakFooter
    entries: tuple[PakEntry, ...]
    problems: tuple[tuple[str, Exception], ...]
    mount: str = ""
    deleted: tuple[str, ...] = ()


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Pak read cancelled")


def _decrypt(data: bytes, key: ArchiveKey) -> bytes:
    if len(data) % AES.block_size:
        raise MalformedFormat("encrypted pak data is not block aligned")
    return AES.new(key.value, AES.MODE_ECB).decrypt(data)


def _align16(size: int) -> int:
    return (size + AES.block_size - 1) & ~(AES.block_size - 1)


def _exact(
    stream: BinaryIO,
    offset: int,
    size: int,
    bound: int,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    if offset < 0 or size < 0 or offset > bound or size > bound - offset:
        raise MalformedFormat("Pak field lies outside archive bounds")
    stream.seek(offset)
    output = bytearray()
    while len(output) < size:
        _check(cancelled)
        part = stream.read(min(CHUNK_SIZE, size - len(output)))
        if not part:
            raise MalformedFormat("truncated pak archive")
        output.extend(part)
    return bytes(output)


def matches_tail(tail: bytes) -> bool:
    """Recognize standard footer magic positions, including unknown versions."""
    for offset in (44, 172, 204, 205):
        if (
            len(tail) >= offset
            and struct.unpack_from("<I", tail, len(tail) - offset)[0] == MAGIC
        ):
            return True
    return False


def read_footer(stream: BinaryIO, size: int) -> PakFooter:
    if size < 44:
        _unsupported_or_skipped(stream, size)
    found: list[PakFooter] = []
    for footer_size in (44, 172, 204, 205):
        if size < footer_size:
            continue
        data = _exact(stream, size - footer_size, footer_size, size)
        magic, version = struct.unpack_from("<II", data)
        if magic != MAGIC:
            continue
        # The 44-byte footer starts with the marker. Older versions include
        # encryption flags and an optional key GUID before the marker.
        expected_position = {
            44: (1, 2, 3, 4, 5, 6, 7),
            172: (8,),
            204: (8, 10, 11),
            205: (9,),
        }[footer_size]
        if version not in expected_position:
            continue
        # Key GUID and encrypted-index flag precede the magic; method names
        # and frozen flag follow the primary-index digest.
        prefix = (16 if version >= 7 else 0) + (1 if version >= 4 else 0)
        prefix_data = (
            _exact(stream, size - footer_size - prefix, prefix, size) if prefix else b""
        )
        encrypted = bool(prefix_data[-1]) if version >= 4 else False
        at = 8
        index_offset, index_size = struct.unpack_from("<QQ", data, at)
        at += 16
        digest = data[at : at + 20]
        at += 20
        frozen = bool(data[at]) if version == 9 else False
        at += 1 if version == 9 else 0
        methods: tuple[str, ...] = ()
        if version >= 8:
            count = 4 if footer_size == 172 else 5
            slots = []
            for _ in range(count):
                slot = data[at : at + 32]
                at += 32
                raw = slot.split(b"\0", 1)[0]
                if b"\0" in slot and any(slot[slot.index(0) :]):
                    raise MalformedFormat("invalid pak compression method padding")
                try:
                    slots.append(raw.decode("utf-8"))
                except UnicodeDecodeError as error:
                    raise MalformedFormat(
                        "invalid pak compression method name"
                    ) from error
            methods = tuple(slots)
        if (
            index_size > MAX_INDEX_BYTES
            or index_offset > size - footer_size - prefix
            or index_size > size - footer_size - prefix - index_offset
        ):
            raise MalformedFormat("pak index lies outside archive bounds")
        found.append(
            PakFooter(
                version,
                size - footer_size,
                index_offset,
                index_size,
                digest,
                encrypted,
                frozen,
                methods,
            )
        )
    if not found:
        if matches_tail(_exact(stream, max(0, size - 205), min(size, 205), size)):
            raise UnsupportedFormat("unknown Unreal pak version")
        _unsupported_or_skipped(stream, size)
    if len(found) != 1:
        raise MalformedFormat("ambiguous pak footer")
    footer = found[0]
    if footer.version == 9 and footer.frozen:
        raise UnsupportedFormat("frozen V9 pak index is unsupported")
    return footer


def _unsupported_or_skipped(stream: BinaryIO, size: int) -> NoReturn:
    start = _exact(stream, 0, min(size, 8), size)
    # Every entry local header starts with a zero offset, so a pak with files
    # begins with eight zero bytes. A pak without files begins with its
    # length-prefixed mount point; anything else is taken to be another
    # program's .pak. A truncated, fileless pak with an encrypted index cannot
    # be distinguished and is noted as skipped.
    length = int.from_bytes(start[:4], "little", signed=True)
    entry_header = not any(start)
    empty_index = 2 <= length <= MAX_NAME_LENGTH + 1 and start[4:].startswith(
        (b"/", b"../")
    )
    if entry_header or empty_index:
        raise UnsupportedFormat("not a supported Unreal pak or is truncated")
    raise SkippedContent("not an Unreal pak archive")


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, count: int) -> bytes:
        if count < 0 or count > len(self.data) - self.pos:
            raise MalformedFormat("truncated pak index")
        result = self.data[self.pos : self.pos + count]
        self.pos += count
        return result

    def number(self, fmt: str) -> int:
        parser = _NUMBER_STRUCTS[fmt]
        raw = self.take(parser.size)
        return int(parser.unpack_from(raw)[0])

    def string(self) -> str:
        length = self.number("<i")
        if length == -(1 << 31):
            raise MalformedFormat("invalid pak string length")
        if not length:
            return ""
        width = 2 if length < 0 else 1
        count = abs(length) * width
        if count > MAX_NAME_LENGTH * 4 + 2:
            raise MalformedFormat("pak name exceeds size limit")
        raw = self.take(count)
        if width == 1:
            if not raw.endswith(b"\0") or b"\0" in raw[:-1]:
                raise MalformedFormat("invalid pak string terminator")
            try:
                text = raw[:-1].decode("utf-8", "strict")
            except UnicodeDecodeError as error:
                raise MalformedFormat("invalid UTF-8 pak string") from error
        else:
            if not raw.endswith(b"\0\0"):
                raise MalformedFormat("invalid pak string terminator")
            try:
                text = raw[:-2].decode("utf-16-le", "strict")
            except UnicodeDecodeError as error:
                raise MalformedFormat("invalid UTF-16 pak string") from error
        if len(text) > MAX_NAME_LENGTH:
            raise MalformedFormat("pak name exceeds size limit")
        return text


def _entry(reader: _Reader, footer: PakFooter, path: str) -> PakEntry:
    offset, stored, size = reader.number("<Q"), reader.number("<Q"), reader.number("<Q")
    selector = reader.number(
        "<B" if footer.version == 8 and len(footer.methods) == 4 else "<I"
    )
    if footer.version == 1:
        reader.take(8)
    digest = reader.take(20)
    blocks: tuple[tuple[int, int], ...] = ()
    if footer.version >= 3 and selector:
        count = reader.number("<I")
        if (
            count == 0
            or count > MAX_ENTRIES
            or count > (len(reader.data) - reader.pos) // 16
        ):
            raise MalformedFormat("invalid pak block count")
        blocks = tuple((reader.number("<Q"), reader.number("<Q")) for _ in range(count))
    flags = reader.number("<B") if footer.version >= 3 else 0
    block_size = reader.number("<I") if footer.version >= 3 else 0
    if flags & ~3:
        raise MalformedFormat("invalid pak entry flags")
    if selector and footer.version >= 8 and selector > len(footer.methods):
        raise MalformedFormat("invalid pak compression selector")
    if selector == 0 and stored != size and not flags & 2:
        raise MalformedFormat("uncompressed pak entry sizes disagree")
    return PakEntry(
        path,
        offset,
        stored,
        size,
        selector,
        blocks,
        bool(flags & 1),
        flags,
        block_size,
        digest,
        bool(flags & 2),
    )


def read_directory(
    stream: BinaryIO,
    size: int,
    *,
    archive_key: ArchiveKey | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> PakDirectory:
    footer = read_footer(stream, size)
    raw = _exact(
        stream, footer.index_offset, footer.index_size, footer.offset, cancelled
    )
    if footer.encrypted_index:
        if archive_key is None:
            raise KeyRequired("Encrypted pak index requires a key")
        raw = _decrypt(raw, archive_key)
    if hashlib.sha1(raw).digest() != footer.index_hash:
        if footer.encrypted_index:
            raise IncorrectKey("Pak key is incorrect or encryption is unverifiable")
        raise MalformedFormat("pak index SHA-1 mismatch")
    reader = _Reader(raw)
    mount = reader.string()
    if footer.version < 10:
        count = reader.number("<I")
        if count > MAX_ENTRIES or count > (len(raw) - reader.pos) // 4:
            raise MalformedFormat("invalid pak entry count")
        entries = []
        deleted: list[str] = []
        total_blocks = 0
        total_path_characters = 0
        for _ in range(count):
            _check(cancelled)
            path = reader.string()
            total_path_characters += len(path)
            entry = _entry(reader, footer, path)
            total_blocks += len(entry.blocks)
            if total_blocks > MAX_TOTAL_BLOCKS:
                raise UnsupportedFormat("pak block count exceeds supported limit")
            if total_path_characters > MAX_TOTAL_PATH_CHARACTERS:
                raise UnsupportedFormat("pak path data exceeds supported limit")
            entries.append(entry)
        if reader.pos != len(raw) and not (
            footer.encrypted_index and len(raw) - reader.pos <= 15
        ):
            raise MalformedFormat("unexpected trailing pak index bytes")
    else:
        top_count = reader.number("<I")
        if top_count > MAX_ENTRIES:
            raise MalformedFormat("pak entry count exceeds limit")
        reader.take(8)
        has_hash = reader.number("<I")
        if has_hash not in (0, 1):
            raise MalformedFormat("invalid path-hash index flag")
        if has_hash:
            reader.take(36)
        has_directory = reader.number("<I")
        if has_directory not in (0, 1):
            raise MalformedFormat("invalid full-directory index flag")
        if not has_directory:
            raise UnsupportedFormat("archive has no file names")
        secondary_offset, secondary_size, secondary_hash = (
            reader.number("<Q"),
            reader.number("<Q"),
            reader.take(20),
        )
        if (
            secondary_size > MAX_INDEX_BYTES
            or secondary_offset > footer.offset
            or secondary_size > footer.offset - secondary_offset
            or secondary_offset < footer.index_offset + footer.index_size
        ):
            raise MalformedFormat("full-directory index lies outside archive bounds")
        blob_size = reader.number("<I")
        blob = reader.take(blob_size)
        non_count = reader.number("<I")
        if non_count > top_count or non_count > MAX_ENTRIES:
            raise MalformedFormat("invalid non-encoded entry count")
        nonencoded = []
        total_blocks = 0
        total_path_characters = 0
        for _ in range(non_count):
            _check(cancelled)
            entry = _entry(reader, footer, "")
            total_blocks += len(entry.blocks)
            if total_blocks > MAX_TOTAL_BLOCKS:
                raise UnsupportedFormat("pak block count exceeds supported limit")
            nonencoded.append(entry)
        secondary_stored = _exact(
            stream, secondary_offset, secondary_size, footer.offset, cancelled
        )
        if footer.encrypted_index:
            if archive_key is None:
                raise KeyRequired("Encrypted pak index requires a key")
            secondary = _decrypt(secondary_stored, archive_key)
        else:
            secondary = secondary_stored
        if hashlib.sha1(secondary).digest() != secondary_hash:
            if footer.encrypted_index:
                raise IncorrectKey("Pak key is incorrect or encryption is unverifiable")
            raise MalformedFormat("full-directory index SHA-1 mismatch")
        dr = _Reader(secondary)
        dirs = dr.number("<I")
        if dirs > MAX_ENTRIES:
            raise MalformedFormat("directory count exceeds limit")
        entries = []
        deleted = []
        directory_entries = 0
        decoded_records: dict[int, PakEntry] = {}
        for _ in range(dirs):
            _check(cancelled)
            directory = dr.string()
            if directory != "/" and not directory.endswith("/"):
                raise MalformedFormat("full-directory path does not end with '/'")
            count = dr.number("<I")
            if count > top_count - directory_entries or count > MAX_ENTRIES:
                raise MalformedFormat("directory entry count exceeds limit")
            for _ in range(count):
                _check(cancelled)
                name, reference = dr.string(), dr.number("<i")
                directory_entries += 1
                path = (directory.lstrip("/") + name) if directory != "/" else name
                if reference == -(1 << 31):
                    deleted.append(path)
                    continue
                total_path_characters += len(directory) + len(name)
                if total_path_characters > MAX_TOTAL_PATH_CHARACTERS:
                    raise UnsupportedFormat("pak path data exceeds supported limit")
                if reference < 0:
                    index = -reference - 1
                    if index >= len(nonencoded):
                        raise MalformedFormat("invalid non-encoded entry reference")
                    item = nonencoded[index]
                    entries.append(replace(item, path=path))
                else:
                    cached_record = decoded_records.get(reference)
                    if cached_record is None:
                        cached_record = _compact_entry(
                            blob, reference, path, footer, cancelled=cancelled
                        )
                        total_blocks += len(cached_record.blocks)
                        if total_blocks > MAX_TOTAL_BLOCKS:
                            raise UnsupportedFormat(
                                "pak block count exceeds supported limit"
                            )
                        decoded_records[reference] = cached_record
                    entries.append(replace(cached_record, path=path))
        if (
            dr.pos != len(secondary)
            and not (footer.encrypted_index and len(secondary) - dr.pos <= 15)
        ) or directory_entries != top_count:
            raise MalformedFormat("full-directory index count mismatch")
    problems: list[tuple[str, Exception]] = []
    counts = Counter(entry.path for entry in entries if not entry.deleted)
    duplicate = {path for path, count in counts.items() if count > 1}
    valid: list[PakEntry] = []
    previous_end = -1
    for entry in sorted(entries, key=lambda item: item.offset):
        _check(cancelled)
        name = entry.path[:MAX_NAME_LENGTH]
        if entry.deleted:
            continue
        if entry.path in duplicate:
            problems.append((name, MalformedFormat("duplicate pak path")))
        elif unsafe_name(entry.path):
            problems.append((name, MalformedFormat("unsafe pak path")))
        elif entry.offset >= footer.index_offset:
            problems.append(
                (name, MalformedFormat("pak entry lies outside archive bounds"))
            )
        else:
            payload_extent = (
                _align16(entry.stored_size) if entry.encrypted else entry.stored_size
            )
            end = entry.offset + _entry_header_size(footer, entry) + payload_extent
            if end > footer.index_offset:
                problems.append(
                    (name, MalformedFormat("pak entry lies outside archive bounds"))
                )
            elif entry.offset < previous_end:
                problems.append((name, MalformedFormat("overlapping pak entry data")))
            else:
                valid.append(entry)
                previous_end = end
    return PakDirectory(
        footer,
        tuple(sorted(valid, key=lambda item: item.offset)),
        tuple(problems),
        mount,
        tuple(deleted) + tuple(entry.path for entry in entries if entry.deleted),
    )


def _compact_entry(
    blob: bytes,
    offset: int,
    path: str,
    footer: PakFooter,
    *,
    cancelled: Callable[[], bool] | None,
) -> PakEntry:
    reader = _Reader(blob)
    if offset < 0 or offset + 4 > len(blob):
        raise MalformedFormat("invalid compact pak entry offset")
    reader.pos = offset
    bits = reader.number("<I")
    block_code = bits & 0x3F
    block_count = (bits >> 6) & 0xFFFF
    encrypted = bool(bits & (1 << 22))
    selector = (bits >> 23) & 0x3F
    if selector and selector > len(footer.methods):
        raise MalformedFormat("invalid pak compression selector")
    block_size = reader.number("<I") if block_code == 0x3F else block_code << 11

    def integer(flag: int) -> int:
        return reader.number("<I" if bits & (1 << flag) else "<Q")

    entry_offset = integer(31)
    size = integer(30)
    stored = integer(29) if selector else size
    if selector and not block_count:
        raise MalformedFormat("compressed compact pak entry has no blocks")
    if not selector and block_count:
        raise MalformedFormat("uncompressed compact pak entry has blocks")
    if size > MAX_BLOCK_OUTPUT * MAX_ENTRIES:
        raise MalformedFormat("compact pak entry exceeds size limit")
    header_size = (
        24
        + (1 if footer.version == 8 and len(footer.methods) == 4 else 4)
        + (8 if footer.version == 1 else 0)
        + 20
        + (4 + block_count * 16 if footer.version >= 3 and selector else 0)
        + (5 if footer.version >= 3 else 0)
    )
    ranges: list[tuple[int, int]] = []
    if block_count == 1 and not encrypted:
        ranges.append((header_size, header_size + stored))
    elif block_count:
        if block_count > (len(blob) - reader.pos) // 4:
            raise MalformedFormat("truncated compact pak block sizes")
        position = header_size
        for _ in range(block_count):
            _check(cancelled)
            stored_block = reader.number("<I")
            if not stored_block or stored_block > MAX_BLOCK_STORED:
                raise MalformedFormat("invalid compact pak block size")
            ranges.append((position, position + stored_block))
            position += ((stored_block + 15) & ~15) if encrypted else stored_block
    return PakEntry(
        path,
        entry_offset,
        stored,
        size,
        selector,
        tuple(ranges),
        encrypted,
        int(encrypted),
        block_size,
        None,
    )


class _NotOodle(UnsupportedFormat):
    """A custom-flagged block that does not start like an Oodle stream."""


class _ForeignBlock(MalformedFormat):
    """Intactness must be checked before classifying this block as unsupported."""


def _has_method_header(method: str, data: bytes) -> bool:
    if method == "Zlib":
        return len(data) >= 2 and (
            data[0] & 0x0F == 8
            and data[0] >> 4 <= 7
            and int.from_bytes(data[:2], "big") % 31 == 0
        )
    if method == "Gzip":
        return len(data) >= 2 and data[:2] == b"\x1f\x8b"
    if method == "Zstd":
        if len(data) >= 4 and data[:4] == b"\x28\xb5\x2f\xfd":
            return True
        return (
            len(data) >= 8 and 0x50 <= data[0] <= 0x5F and data[1:4] == b"\x2a\x4d\x18"
        )
    return True


def _method(footer: PakFooter, entry: PakEntry) -> str:
    if footer.version < 8:
        # These versions store a flag, not a name: 4 means "custom".
        return {1: "Zlib", 2: "Gzip", 4: "Custom"}.get(entry.selector, "Unsupported")
    return next(
        (
            method
            for method in ("Zlib", "Gzip", "Zstd", "LZ4", "Oodle")
            if method.casefold() == footer.methods[entry.selector - 1].casefold()
        ),
        "Unsupported",
    )


def _decode(
    method: str, data: bytes, expected: int, prefix: int | None = None
) -> bytes:
    """Decode one block, confirming from its header that a custom one is Oodle."""
    if method == "Custom":
        # Marker nibble 0xC with two clear bits, then the decoder type.
        if not (
            len(data) >= 2
            and data[0] & 0x3F == 0x0C
            and data[1] & 0x7F in _OODLE_DECODERS
        ):
            raise _NotOodle("unsupported custom pak compression (not Oodle)")
        method = "Oodle"
    try:
        return decode_block(method, data, expected, prefix)
    except MalformedFormat as error:
        if method in {"Zlib", "Gzip", "Zstd"} and not _has_method_header(method, data):
            raise _ForeignBlock(str(error)) from error
        raise


def explain_block_error(
    stream: BinaryIO,
    directory: PakDirectory,
    entry: PakEntry,
    error: Exception,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Exception:
    """Return unsupported only for intact, unencrypted data in another format.

    Otherwise return the given error unchanged.
    """
    if not isinstance(error, _ForeignBlock) or entry.encrypted:
        return error
    method = _method(directory.footer, entry)
    if method not in {"Zlib", "Gzip", "Zstd"}:
        return error
    try:
        header_size, local = _local_header(stream, directory, entry, cancelled)
        digest = hashlib.sha1()
        for offset, stored_size, _decoded_size in _block_ranges(
            entry, header_size, directory.footer.version
        ):
            data = _exact(
                stream, offset, stored_size, directory.footer.index_offset, cancelled
            )
            if _has_method_header(method, data):
                return error
            digest.update(data)
        if digest.digest() == local.digest:
            return UnsupportedFormat(
                f"intact pak entry data is not {method}, the compression it is flagged with"
            )
    except MalformedFormat:
        return error
    return error


def _local_header(
    stream: BinaryIO,
    directory: PakDirectory,
    entry: PakEntry,
    cancelled: Callable[[], bool] | None,
) -> tuple[int, PakEntry]:
    footer = directory.footer
    length = _entry_header_size(footer, entry)
    head = _exact(stream, entry.offset, length, footer.index_offset, cancelled)
    local_entry = _entry(_Reader(head), footer, entry.path)
    if local_entry.offset != 0:
        raise MalformedFormat("pak local header offset is not zero")
    if (
        local_entry.stored_size,
        local_entry.size,
        local_entry.selector,
        local_entry.blocks,
        local_entry.flags,
    ) != (
        entry.stored_size,
        entry.size,
        entry.selector,
        entry.blocks,
        entry.flags,
    ):
        raise MalformedFormat("pak local header disagrees with index")
    if len(entry.blocks) > 1 and entry.block_size != local_entry.block_size:
        raise MalformedFormat("pak local block size disagrees with index")
    if entry.digest is not None and local_entry.digest != entry.digest:
        raise MalformedFormat("pak local SHA-1 disagrees with index")
    return length, local_entry


def _entry_header_size(footer: PakFooter, entry: PakEntry) -> int:
    width = 1 if footer.version == 8 and len(footer.methods) == 4 else 4
    return (
        8
        + 8
        + 8
        + width
        + (8 if footer.version == 1 else 0)
        + 20
        + (4 + 16 * len(entry.blocks) if footer.version >= 3 and entry.selector else 0)
        + (5 if footer.version >= 3 else 0)
    )


def _block_ranges(
    entry: PakEntry, header_size: int, version: int
) -> tuple[tuple[int, int, int], ...]:
    if not entry.selector:
        return ((header_size, entry.stored_size, entry.size),) if entry.size else ()
    if not entry.blocks:
        raise MalformedFormat("compressed pak entry has no blocks")
    result = []
    count = len(entry.blocks)
    if count == 1:
        decoded_sizes: tuple[int, ...] = (entry.size,)
    else:
        if (
            not entry.block_size
            or not (count - 1) * entry.block_size
            < entry.size
            <= count * entry.block_size
        ):
            raise MalformedFormat("invalid pak block output sizes")
        decoded_sizes = (entry.block_size,) * (count - 1) + (
            entry.size - (count - 1) * entry.block_size,
        )
    if max(decoded_sizes, default=0) > MAX_BLOCK_OUTPUT:
        raise MalformedFormat("pak decoded block exceeds limit")
    previous_end = -1
    stored_total = 0
    entry_end = (
        entry.offset
        + header_size
        + (_align16(entry.stored_size) if entry.encrypted else entry.stored_size)
    )
    for (start, end), decoded in zip(entry.blocks, decoded_sizes):
        if start < 0 or end <= start or end - start > MAX_BLOCK_STORED:
            raise MalformedFormat("invalid pak stored block range")
        absolute = start if version <= 4 else entry.offset + start
        if absolute < entry.offset + header_size:
            raise MalformedFormat("pak block overlaps local header")
        stored_extent = _align16(end - start) if entry.encrypted else end - start
        if absolute + stored_extent > entry_end:
            raise MalformedFormat("pak block exceeds entry data bounds")
        if absolute < previous_end:
            raise MalformedFormat("overlapping or unordered pak blocks")
        previous_end = absolute + stored_extent
        stored_total += ((end - start + 15) & ~15) if entry.encrypted else end - start
        result.append((absolute, end - start, decoded))
    if stored_total != entry.stored_size:
        raise MalformedFormat("pak block sizes disagree with entry")
    return tuple(result)


def _decode_entry_blocks(
    stream: BinaryIO,
    footer: PakFooter,
    entry: PakEntry,
    header_size: int,
    *,
    archive_key: ArchiveKey | None,
    cancelled: Callable[[], bool] | None,
) -> Iterator[tuple[bytes, bytes, bytes]]:
    if not entry.selector:
        position = entry.offset + header_size
        if entry.encrypted:
            if archive_key is None:
                raise KeyRequired("Encrypted pak entry requires a key")
            if entry.stored_size != entry.size:
                raise MalformedFormat("encrypted uncompressed pak entry sizes disagree")
            clear_size = 0
            while clear_size < entry.size:
                _check(cancelled)
                amount = min(CHUNK_SIZE, _align16(entry.size - clear_size))
                amount = _align16(amount)
                ciphertext = _exact(
                    stream,
                    position + clear_size,
                    amount,
                    footer.index_offset,
                    cancelled,
                )
                clear = _decrypt(ciphertext, archive_key)
                useful = min(entry.size - clear_size, len(clear))
                yield clear[:useful], ciphertext, clear[:useful]
                clear_size += useful
            return
        remaining = entry.stored_size
        while remaining:
            _check(cancelled)
            block = _exact(
                stream,
                position,
                min(CHUNK_SIZE, remaining),
                footer.index_offset,
                cancelled,
            )
            position += len(block)
            remaining -= len(block)
            yield block, block, block
        return
    method = _method(footer, entry)
    if method == "Unsupported":
        raise UnsupportedFormat("unsupported pak compression method")
    for offset, stored_size, decoded_size in _block_ranges(
        entry, header_size, footer.version
    ):
        _check(cancelled)
        padded_size = ((stored_size + 15) & ~15) if entry.encrypted else stored_size
        stored_data = _exact(
            stream, offset, padded_size, footer.index_offset, cancelled
        )
        data = stored_data
        if entry.encrypted:
            if archive_key is None:
                raise KeyRequired("Encrypted pak entry requires a key")
            data = _decrypt(stored_data, archive_key)[:stored_size]
        try:
            decoded = _decode(method, data, decoded_size)
        except MalformedFormat as error:
            if entry.encrypted and not footer.encrypted_index:
                raise IncorrectKey(
                    "Pak key is incorrect or encryption is unverifiable"
                ) from error
            raise
        if len(decoded) != decoded_size:
            raise MalformedFormat("decoded pak block length mismatch")
        yield decoded, stored_data, data[:stored_size]


def verify_first_encrypted_block(
    stream: BinaryIO,
    directory: PakDirectory,
    entry: PakEntry,
    archive_key: ArchiveKey,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    """Prove a key by strictly decoding one complete encrypted compressed block."""
    if not entry.encrypted or not entry.selector:
        return False
    header_size, _local = _local_header(stream, directory, entry, cancelled)
    blocks = _decode_entry_blocks(
        stream,
        directory.footer,
        entry,
        header_size,
        archive_key=archive_key,
        cancelled=cancelled,
    )
    try:
        decoded, _stored, _clear = next(blocks)
    except StopIteration, _NotOodle:
        # A wrong key also hides the header, so this counts as a failed candidate.
        return False
    expected = _block_ranges(entry, header_size, directory.footer.version)[0][2]
    return len(decoded) == expected


def copy_entry(
    stream: BinaryIO,
    directory: PakDirectory,
    entry: PakEntry,
    write: Callable[[bytes], object],
    *,
    archive_key: ArchiveKey | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    if entry.encrypted and archive_key is None:
        raise KeyRequired("Encrypted pak entry requires a key")
    header_size, local = _local_header(stream, directory, entry, cancelled)
    digest = hashlib.sha1()
    clear_digest = hashlib.sha1()
    hashed = 0
    total = 0
    try:
        for decoded in _decode_entry_blocks(
            stream,
            directory.footer,
            entry,
            header_size,
            archive_key=archive_key,
            cancelled=cancelled,
        ):
            _check(cancelled)
            output, stored, decrypted = decoded
            write(output)
            hashed_bytes = min(len(stored), max(0, entry.stored_size - hashed))
            digest.update(stored[:hashed_bytes])
            clear_digest.update(decrypted[:hashed_bytes])
            hashed += hashed_bytes
            total += len(output)
    except _ForeignBlock as error:
        explained = explain_block_error(
            stream, directory, entry, error, cancelled=cancelled
        )
        if explained is error:
            raise
        raise explained from error
    if total != entry.size:
        raise MalformedFormat("decoded pak entry size mismatch")
    if digest.digest() != local.digest and (
        not entry.encrypted or clear_digest.digest() != local.digest
    ):
        raise MalformedFormat("pak entry SHA-1 mismatch")


def read_head(
    stream: BinaryIO,
    directory: PakDirectory,
    entry: PakEntry,
    count: int,
    *,
    archive_key: ArchiveKey | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    if entry.encrypted:
        if archive_key is None:
            raise KeyRequired("Encrypted pak entry requires a key")
        if count <= 0 or not entry.size:
            return b""
        header_size, _local = _local_header(stream, directory, entry, cancelled)
        if not entry.selector:
            want = min(count, entry.size)
            stored = _align16(want)
            ciphertext = _exact(
                stream,
                entry.offset + header_size,
                stored,
                directory.footer.index_offset,
                cancelled,
            )
            return _decrypt(ciphertext, archive_key)[:want]
        method = _method(directory.footer, entry)
        if method == "Unsupported":
            raise UnsupportedFormat("unsupported pak compression method")
        result = bytearray()
        for offset, stored_size, decoded_size in _block_ranges(
            entry, header_size, directory.footer.version
        ):
            _check(cancelled)
            want = min(count - len(result), decoded_size)
            if not want:
                break
            data = _exact(
                stream,
                offset,
                _align16(stored_size),
                directory.footer.index_offset,
                cancelled,
            )
            clear = _decrypt(data, archive_key)[:stored_size]
            try:
                decoded = _decode(method, clear, decoded_size, want)
            except MalformedFormat as error:
                if not directory.footer.encrypted_index:
                    raise IncorrectKey(
                        "Pak key is incorrect or encryption is unverifiable"
                    ) from error
                raise
            if len(decoded) < want:
                raise MalformedFormat("decoded pak block shorter than requested")
            result.extend(decoded[:want])
            if len(result) >= count:
                break
        return bytes(result)
    if count <= 0:
        return b""
    header_size, _local = _local_header(stream, directory, entry, cancelled)
    if not entry.selector:
        if not count or not entry.size:
            return b""
        return _exact(
            stream,
            entry.offset + header_size,
            min(count, entry.size),
            directory.footer.index_offset,
            cancelled,
        )
    result = bytearray()
    method = _method(directory.footer, entry)
    if method == "Unsupported":
        raise UnsupportedFormat("unsupported pak compression method")
    for offset, stored_size, decoded_size in _block_ranges(
        entry, header_size, directory.footer.version
    ):
        _check(cancelled)
        want = min(count - len(result), decoded_size)
        if not want:
            break
        block_data = _exact(
            stream, offset, stored_size, directory.footer.index_offset, cancelled
        )
        decoded = _decode(method, block_data, decoded_size, want)
        if len(decoded) < want:
            raise MalformedFormat("decoded pak block shorter than requested")
        result.extend(decoded[:want])
        if len(result) >= count:
            break
    return bytes(result)
