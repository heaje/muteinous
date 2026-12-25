"""Read-only Unreal archive index readers.

Layout references: trumank/repak (MIT OR Apache-2.0), commit
355b5f62f51959c7cc6dd5a51708646ef483065d, and trumank/retoc (MIT),
commit 885a8dae740cb1ce1e41ff2e74f67f9f0c118237. No archive payloads are
decompressed or decrypted.
"""

from __future__ import annotations

import dataclasses
import mmap
import os
import struct

MAX_INDEX_SIZE = 512 * 1024**2
MAX_ITEMS = 10_000_000
MAX_DIRECTORY_DEPTH = 256
PAK_MAGIC = 0x5A6F12E1
UTOC_MAGIC = b"-==--==--==--==-"


class ArchiveError(ValueError):
    """An archive is truncated, malformed, encrypted, or over configured bounds."""

    def __init__(
        self, reason: str, *, footer_evidence: tuple[tuple[int, int], ...] = ()
    ):
        super().__init__(reason)
        self.footer_evidence = footer_evidence


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, size: int) -> bytes:
        if size < 0 or size > MAX_INDEX_SIZE or self.pos + size > len(self.data):
            raise ArchiveError("truncated_or_oversized")
        result = self.data[self.pos : self.pos + size]
        self.pos += size
        return result

    def unpack(self, fmt: str):
        size = struct.calcsize(fmt)
        return struct.unpack(fmt, self.take(size))

    def u8(self) -> int:
        return self.unpack("<B")[0]

    def u16(self) -> int:
        return self.unpack("<H")[0]

    def u32(self) -> int:
        return self.unpack("<I")[0]

    def i32(self) -> int:
        return self.unpack("<i")[0]

    def u64(self) -> int:
        return self.unpack("<Q")[0]

    def count(self, count: int, minimum_item_size: int = 1) -> int:
        if count > MAX_ITEMS or count * minimum_item_size > len(self.data) - self.pos:
            raise ArchiveError("invalid_count")
        return count

    def ue_string(self) -> str:
        length = self.i32()
        if length < 0:
            n = -length
            if n > MAX_INDEX_SIZE // 2:
                raise ArchiveError("invalid_string_length")
            raw = self.take(n * 2)
            try:
                return raw.decode("utf-16-le").rstrip("\x00")
            except UnicodeDecodeError as exc:
                raise ArchiveError("invalid_string") from exc
        if length > MAX_INDEX_SIZE:
            raise ArchiveError("invalid_string_length")
        try:
            return self.take(length).decode("utf-8", errors="strict").rstrip("\x00")
        except UnicodeDecodeError as exc:
            raise ArchiveError("invalid_string") from exc


@dataclasses.dataclass(frozen=True)
class Block:
    """Archive block; IoStore offset is container-addressed, not file-local.

    For partitioned IoStore data, use ``file_index = offset // partition_size``
    (the ``_sN`` suffix) and ``file_offset = offset % partition_size``.
    """

    offset: int
    compressed_size: int
    uncompressed_size: int
    method: str
    file_index: int | None = None
    file_offset: int | None = None


@dataclasses.dataclass(frozen=True)
class Entry:
    path: str
    offset: int
    compressed_size: int
    uncompressed_size: int
    method: str
    blocks: tuple[Block, ...] = ()
    compression_block_size: int = 0
    sha1: bytes | None = None
    encrypted: bool = False


@dataclasses.dataclass(frozen=True)
class Pak:
    version: int
    entries: tuple[Entry, ...]
    encrypted_index: bool
    encrypted: bool
    methods: tuple[str, ...]


@dataclasses.dataclass(frozen=True)
class Chunk:
    offset: int
    length: int
    compression_blocks: tuple[Block, ...]
    chunk_meta_hash: bytes
    chunk_id: bytes
    chunk_type: int


@dataclasses.dataclass(frozen=True)
class Utoc:
    version: int
    chunks: tuple[Chunk, ...]
    compression_block_size: int
    partition_count: int
    partition_size: int
    encrypted: bool
    signed: bool
    indexed: bool
    compressed: bool
    directory_paths: tuple[str | None, ...]
    methods: tuple[str, ...]


def _pak_footer(data: bytes, version: int, name_count: int | None = None):
    major = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9, 10: 10, 11: 11}[
        version
    ]
    footer_size = 44
    if major >= 7:
        footer_size += 16
    if major >= 4:
        footer_size += 1
    if major == 9:
        footer_size += 1
    if version >= 8:
        footer_size += 32 * (
            name_count if name_count is not None else (5 if version >= 9 else 4)
        )
    if len(data) < footer_size:
        raise ArchiveError("truncated_footer")
    r = Reader(data[-footer_size:])
    guid = r.take(16) if major >= 7 else b""
    encrypted = bool(r.u8()) if major >= 4 else False
    magic, stored_version = r.u32(), r.u32()
    index_offset, index_size = r.u64(), r.u64()
    r.take(20)
    if major == 9:
        r.u8()
    if magic != PAK_MAGIC:
        raise ArchiveError("invalid_footer_magic")
    if stored_version != major:
        raise ArchiveError("invalid_footer_version")
    methods: list[str] = []
    if version >= 8:
        for _ in range(
            name_count if name_count is not None else (5 if version >= 9 else 4)
        ):
            raw = r.take(32).split(b"\x00", 1)[0]
            methods.append(raw.decode("ascii", errors="strict").lower() if raw else "")
    else:
        methods = ["zlib", "gzip", "oodle"]
    if (
        index_offset > len(data)
        or index_size > MAX_INDEX_SIZE
        or index_offset + index_size > len(data)
    ):
        raise ArchiveError("invalid_index_range")
    return index_offset, index_size, encrypted, methods, guid


def _read_entry(r: Reader, version: int, methods: list[str], path: str) -> Entry:
    offset, compressed, uncompressed = r.u64(), r.u64(), r.u64()
    comp_index = r.u8() if version == 8 and len(methods) == 4 else r.u32()
    timestamp = version == 1
    if timestamp:
        r.u64()
    entry_sha1 = r.take(20)
    blocks: list[Block] = []
    block_size = 0
    if version >= 3 and comp_index:
        count = r.count(r.u32(), 16)
        for _ in range(count):
            start, end = r.u64(), r.u64()
            if end < start:
                raise ArchiveError("invalid_block_range")
            blocks.append(Block(start, end - start, 0, ""))
    encrypted = False
    if version >= 3:
        encrypted = bool(r.u8() & 1)
        block_size = r.u32()
    idx = comp_index - 1
    if comp_index and (idx >= len(methods) or not methods[idx]):
        method = "other"
    else:
        method = methods[idx] if comp_index else "none"
    remaining = uncompressed
    sized_blocks = []
    for block in blocks:
        size = min(block_size, remaining) if block_size else 0
        sized_blocks.append(
            dataclasses.replace(block, uncompressed_size=size, method=method)
        )
        remaining -= size
    blocks = sized_blocks
    return Entry(
        path,
        offset,
        compressed,
        uncompressed,
        method,
        tuple(blocks),
        block_size,
        entry_sha1,
        encrypted,
    )


def parse_pak(data: bytes) -> Pak:
    tail_start = max(0, len(data) - 1024)
    footer_evidence = tuple(
        (
            int.from_bytes(data[pos + 4 : pos + 8], "little")
            if pos + 8 <= len(data)
            else -1,
            pos - len(data),
        )
        for pos in range(tail_start, max(tail_start, len(data) - 3))
        if data[pos : pos + 4] == struct.pack("<I", PAK_MAGIC)
    )
    if not footer_evidence:
        raise ArchiveError("no_pak_magic_in_last_1k")
    last_error: ArchiveError | None = None
    for version in range(11, 0, -1):
        footer_valid = False
        try:
            if version == 8:
                try:
                    footer = _pak_footer(data, version, 5)
                except ArchiveError:
                    footer = _pak_footer(data, version, 4)
            else:
                footer = _pak_footer(data, version)
            footer_valid = True
            offset, size, encrypted, methods, _guid = footer
            if encrypted:
                return Pak(version, (), True, False, tuple(m for m in methods if m))
            r = Reader(data[offset : offset + size])
            mount = r.ue_string()
            del mount
            count = r.count(r.u32(), 1)
            entries: list[Entry] = []
            if version < 10:
                for _ in range(count):
                    entries.append(_read_entry(r, version, methods, r.ue_string()))
            else:
                r.u64()  # path hash seed
                phi = r.u32()
                if phi:
                    p_off, p_size = r.u64(), r.u64()
                    r.take(20)
                    if p_off + p_size > len(data):
                        raise ArchiveError("invalid_secondary_index_range")
                fdi = r.u32()
                directory_files: list[tuple[str, str, int]] = []
                if fdi:
                    f_off, f_size = r.u64(), r.u64()
                    r.take(20)
                    if f_off + f_size > len(data) or f_size > MAX_INDEX_SIZE:
                        raise ArchiveError("invalid_secondary_index_range")
                    fr = Reader(data[f_off : f_off + f_size])
                    for _ in range(fr.count(fr.u32(), 4)):
                        directory = fr.ue_string()
                        for _ in range(fr.count(fr.u32(), 8)):
                            name, entry_offset = fr.ue_string(), fr.i32()
                            directory_files.append((directory, name, entry_offset))
                encoded_size = r.count(r.u32(), 1)
                encoded = r.take(encoded_size)
                nonencoded = [
                    _read_entry(r, version, methods, "")
                    for _ in range(r.count(r.u32(), 1))
                ]
                er = Reader(encoded)
                for directory, name, entry_offset in directory_files:
                    if entry_offset == -0x80000000:
                        continue
                    path = f"{directory.lstrip('/')}{name}"
                    if entry_offset < 0:
                        idx = -entry_offset - 1
                        if idx >= len(nonencoded):
                            raise ArchiveError("invalid_encoded_entry")
                        item = dataclasses.replace(nonencoded[idx], path=path)
                    else:
                        if entry_offset >= len(encoded):
                            raise ArchiveError("invalid_encoded_entry")
                        er.pos = entry_offset
                        bits = er.u32()
                        method_i = ((bits >> 23) & 0x3F) - 1
                        encrypted_entry = bool(bits & (1 << 22))
                        nblocks = (bits >> 6) & 0xFFFF
                        cbits = bits & 0x3F
                        block_size = er.u32() if cbits == 0x3F else cbits << 11
                        er.u32() if bits >> 31 else er.u64()
                        unc = er.u32() if bits & (1 << 30) else er.u64()
                        comp = (
                            unc
                            if method_i < 0
                            else (er.u32() if bits & (1 << 29) else er.u64())
                        )
                        method = (
                            methods[method_i]
                            if 0 <= method_i < len(methods) and methods[method_i]
                            else ("other" if method_i >= 0 else "none")
                        )
                        if method_i >= len(methods):
                            raise ArchiveError("invalid_compression_method_index")
                        block_list = []
                        block_offset = 57 + 16 * nblocks
                        if nblocks == 1 and not encrypted_entry:
                            block_list.append(Block(block_offset, comp, unc, method))
                        else:
                            for _ in range(nblocks):
                                bsize = er.u32()
                                block_list.append(
                                    Block(
                                        block_offset,
                                        bsize,
                                        min(
                                            block_size,
                                            max(0, unc - len(block_list) * block_size),
                                        ),
                                        method,
                                    )
                                )
                                block_offset += (
                                    (bsize + 15) & ~15 if encrypted_entry else bsize
                                )
                        item = Entry(
                            path,
                            _entry_offset_for_encoded(
                                encoded,
                                entry_offset,
                                bits,
                                block_size,
                                nblocks,
                                encrypted_entry,
                                method_i,
                                comp,
                                unc,
                            ),
                            comp,
                            unc,
                            method,
                            tuple(block_list),
                            block_size,
                            None,
                            encrypted_entry,
                        )
                    entries.append(item)
            return Pak(
                version, tuple(entries), False, False, tuple(m for m in methods if m)
            )
        except (ArchiveError, UnicodeError, struct.error, OverflowError) as exc:
            last_error = (
                exc if isinstance(exc, ArchiveError) else ArchiveError("malformed")
            )
            if footer_valid:
                raise last_error
    raise ArchiveError("pak_magic_present_not_parsed", footer_evidence=footer_evidence)


def _entry_offset_for_encoded(
    encoded, pos, bits, block_size, nblocks, encrypted, method, comp, unc
):
    reader = Reader(encoded)
    reader.pos = pos + 4
    if bits & 0x3F == 0x3F:
        reader.u32()
    return reader.u32() if bits >> 31 else reader.u64()


def _read_utoc_string_array(
    r: Reader, entries: int, string_count: int
) -> tuple[str | None, ...]:
    mount = r.ue_string()
    dirs = []
    for _ in range(r.count(r.u32(), 16)):
        dirs.append((r.u32(), r.u32(), r.u32(), r.u32()))
    files = []
    for _ in range(r.count(r.u32(), 12)):
        files.append((r.u32(), r.u32(), r.u32()))
    strings = [r.ue_string() for _ in range(r.count(r.u32(), 1))]
    names = [x[0] for x in dirs if x[0] != 0xFFFFFFFF] + [x[0] for x in files]
    if any(i >= len(strings) for i in names):
        raise ArchiveError("invalid_directory_index")
    paths: list[str | None] = [None] * entries
    visited_directories: set[int] = set()
    visited_files: set[int] = set()

    def visit(di: int, prefix: tuple[str, ...], depth: int):
        if depth > MAX_DIRECTORY_DEPTH:
            raise ArchiveError("directory_depth_exceeded")
        if di >= len(dirs) or di in visited_directories:
            raise ArchiveError("directory_cycle")
        visited_directories.add(di)
        _name, child, _sibling, file_idx = dirs[di]
        while file_idx != 0xFFFFFFFF:
            if file_idx >= len(files) or file_idx in visited_files:
                raise ArchiveError("invalid_directory_index")
            visited_files.add(file_idx)
            name, nxt, user = files[file_idx]
            if name >= len(strings) or user >= entries:
                raise ArchiveError("invalid_directory_index")
            paths[user] = "/".join((mount.rstrip("/"), *prefix, strings[name])).lstrip(
                "/"
            )
            file_idx = nxt
        while child != 0xFFFFFFFF:
            if child >= len(dirs):
                raise ArchiveError("invalid_directory_index")
            name, _, next_sibling, _ = dirs[child]
            if name >= len(strings):
                raise ArchiveError("invalid_directory_index")
            visit(child, (*prefix, strings[name]), depth + 1)
            child = next_sibling

    if dirs:
        visit(0, (), 0)
    return tuple(paths)


def parse_utoc(data: bytes) -> Utoc:
    r = Reader(data)
    if r.take(16) != UTOC_MAGIC:
        raise ArchiveError("invalid_utoc_magic")
    version = r.u8()
    r.u8()
    r.u16()
    header_size = r.u32()
    entry_count, block_count, block_entry_size = r.u32(), r.u32(), r.u32()
    method_count, method_len = r.u32(), r.u32()
    block_size, directory_size, partitions = r.u32(), r.u32(), r.u32()
    r.u64()  # container id
    r.take(16)  # encryption key guid
    flags = r.u8()
    r.u8()
    r.u16()
    seed_count, partition_size = r.u32(), r.u64()
    overflow_count, _reserved, _reserved8 = r.u32(), r.u32(), r.take(40)
    if (
        header_size != 0x90
        or version < 1
        or version > 8
        or block_entry_size != 12
        or method_len > 256
    ):
        raise ArchiveError("invalid_utoc_header")
    r.count(entry_count, 12)
    ids = [r.take(12) for _ in range(entry_count)]
    offsets = []
    for _ in range(entry_count):
        raw = r.take(10)
        offsets.append((int.from_bytes(raw[:5], "big"), int.from_bytes(raw[5:], "big")))
    if version >= 5:
        r.take(seed_count * 4 + overflow_count * 4)
    elif version == 4:
        r.take(seed_count * 4)
    blocks_raw = [r.take(12) for _ in range(r.count(block_count, 12))]
    methods = [
        r.take(method_len).split(b"\0", 1)[0].decode("utf-8")
        for _ in range(r.count(method_count, method_len))
    ]
    signed = bool(flags & 4)
    if signed:
        sig_size = r.u32()
        r.take(sig_size * 2 + block_count * 20)
    encrypted, indexed, compressed = bool(flags & 2), bool(flags & 8), bool(flags & 1)
    directory_paths: tuple[str | None, ...] = ()
    if directory_size:
        directory_data = r.take(directory_size)
        if indexed and not encrypted:
            directory_paths = _read_utoc_string_array(
                Reader(directory_data), entry_count, method_count
            )
    meta = []
    for _ in range(r.count(entry_count, 33 if version < 8 else 24)):
        h = r.take(20 if version >= 8 else 32)
        r.u8()
        r.take(3 if version >= 8 else 0)
        meta.append(h)
    all_blocks = []
    for raw in blocks_raw:
        off = int.from_bytes(raw[:5], "little")
        csize = int.from_bytes(raw[5:8], "little")
        usize = int.from_bytes(raw[8:11], "little")
        method_i = raw[11]
        if method_i > len(methods):
            raise ArchiveError("invalid_compression_method_index")
        if method_i == 0:
            method = "none"
        elif method_i > 0:
            method = methods[method_i - 1].lower()
        else:
            method = "other"
        partition_index = off // partition_size if partition_size else 0
        partition_offset = off % partition_size if partition_size else off
        all_blocks.append(
            Block(off, csize, usize, method, partition_index, partition_offset)
        )
    chunks = []
    for i, ((offset, length), chunk_id) in enumerate(zip(offsets, ids, strict=True)):
        chunk_blocks = ()
        if length:
            if not block_size:
                raise ArchiveError("missing_compression_block_size")
            first = offset // block_size
            last = (offset + length - 1) // block_size
            if first >= len(all_blocks) or last >= len(all_blocks):
                raise ArchiveError("chunk_block_range_out_of_bounds")
            chunk_blocks = tuple(all_blocks[first : last + 1])
        chunk_type = chunk_id[11] & 0x3F
        chunks.append(
            Chunk(offset, length, chunk_blocks, meta[i], chunk_id, chunk_type)
        )
    return Utoc(
        version,
        tuple(chunks),
        block_size,
        partitions,
        partition_size,
        encrypted,
        signed,
        indexed,
        compressed,
        directory_paths,
        tuple(methods),
    )


def parse_file(path: str | os.PathLike[str]) -> Pak | Utoc:
    size = os.path.getsize(path)
    if size <= 0:
        raise ArchiveError("empty_file")
    with open(path, "rb") as file:
        data = mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            if data[:16] == UTOC_MAGIC:
                return parse_utoc(data)
            return parse_pak(data)
        finally:
            data.close()
