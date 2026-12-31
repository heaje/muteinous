"""Strict, bounded-memory ZIP rewriting with staged-output verification."""

from __future__ import annotations

import struct
import zipfile
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import BinaryIO

from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers.zip_archive import (
    MAX_DIRECTORY_BYTES,
    MAX_ENTRIES,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_CHUNK = 128 * 1024
_EOCD = struct.Struct("<4s4H2IH")
_CENTRAL = struct.Struct("<4s6H3I5H2I")
_LOCAL = struct.Struct("<4s5H3I2H")


@dataclass(frozen=True, slots=True)
class _Entry:
    name: str
    raw_name: bytes
    flags: int
    method: int
    crc: int
    compressed: int
    size: int
    offset: int
    central: bytes
    local: bytes
    start: int
    data: int
    end: int
    descriptor: bytes
    central_extra: bytes
    local_extra: bytes
    central_name_length: int


@dataclass(frozen=True, slots=True)
class ZipLayout:
    entries: tuple[_Entry, ...]
    central_order: tuple[int, ...]
    comment: bytes
    cd_offset: int
    cd_size: int
    eocd: bytes
    zip64: bytes
    locator: bytes
    file_size: int
    entries_by_name: Mapping[str, _Entry] = field(
        default_factory=dict, compare=False, repr=False
    )
    normalized_name_counts: Mapping[str, int] = field(
        default_factory=dict, compare=False, repr=False
    )


def _cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("ZIP operation cancelled")


def _read_at(f: BinaryIO, pos: int, size: int) -> bytes:
    f.seek(pos)
    data = f.read(size)
    if len(data) != size:
        raise MalformedFormat("truncated ZIP structure")
    return data


def _decode(raw: bytes, flags: int) -> str:
    try:
        return raw.decode("utf-8" if flags & 0x800 else "cp437")
    except UnicodeDecodeError as error:
        raise MalformedFormat("invalid ZIP entry name") from error


def _extra(extra: bytes) -> list[tuple[int, bytes]]:
    result: list[tuple[int, bytes]] = []
    pos = 0
    while len(extra) - pos >= 4:
        kind, length = struct.unpack_from("<HH", extra, pos)
        pos += 4
        if pos + length > len(extra):
            raise MalformedFormat("invalid ZIP extra field")
        result.append((kind, extra[pos : pos + length]))
        pos += length
    return result


def _zip64_slots(extra: bytes, sentinels: Sequence[bool]) -> list[int | None]:
    """Return ZIP64 value offsets within an extra field."""
    slots: list[int | None] = [None] * len(sentinels)
    if not any(sentinels):
        return slots
    pos = 0
    while len(extra) - pos >= 4:
        kind, length = struct.unpack_from("<HH", extra, pos)
        if pos + 4 + length > len(extra):
            raise MalformedFormat("invalid ZIP extra field")
        if kind == 1:
            cursor = pos + 4
            for index, needed in enumerate(sentinels):
                if needed:
                    if cursor + 8 > min(len(extra), pos + 4 + length):
                        break
                    slots[index] = cursor
                    cursor += 8
            break
        pos += 4 + length
    if any(needed and slot is None for needed, slot in zip(sentinels, slots)):
        raise MalformedFormat("ZIP64 entry values are missing")
    return slots


def _put_value(
    record: bytearray,
    position: int,
    value: int,
    slot: int | None,
    extra_start: int,
) -> None:
    if slot is None:
        if value >= 0xFFFFFFFF:
            raise UnsupportedFormat(
                "the rewritten archive would need ZIP64 records the original lacks"
            )
        struct.pack_into("<I", record, position, value)
    else:
        struct.pack_into("<Q", record, extra_start + slot, value)


def read_layout(
    path: Path, *, cancelled: Callable[[], bool] | None = None
) -> ZipLayout:
    with open_stable_source(path) as (f, size):
        _cancel(cancelled)
        tail_start = max(0, size - 65557)
        tail = _read_at(f, tail_start, size - tail_start)
        candidates = []
        for i in range(max(0, len(tail) - 21)):
            if tail[i : i + 4] == b"PK\x05\x06" and i + 22 <= len(tail):
                fields = _EOCD.unpack_from(tail, i)
                if tail_start + i + 22 + fields[-1] == size:
                    candidates.append((tail_start + i, fields))
        if len(candidates) != 1:
            raise UnsupportedFormat("ZIP end record is missing or ambiguous")
        epos, e = candidates[0]
        _, disk, cddisk, diskcount, totalcount, cdsize32, cdoff32, clen = e
        if disk or cddisk or diskcount != totalcount:
            raise UnsupportedFormat("spanned ZIP archives cannot be rewritten")
        locator = b""
        zrecord = b""
        cdpos = epos
        count, cdsize, cdoff = totalcount, cdsize32, cdoff32
        if epos >= 20 and _read_at(f, epos - 20, 4) == b"PK\x06\x07":
            locator = _read_at(f, epos - 20, 20)
            _, ldisk, zoff, disks = struct.unpack("<4sIQI", locator)
            if ldisk or disks != 1 or zoff + 56 > epos - 20:
                raise UnsupportedFormat("unsupported ZIP64 layout")
            sig, record_size = struct.unpack("<4sQ", _read_at(f, zoff, 12))
            if record_size > MAX_DIRECTORY_BYTES:
                raise UnsupportedFormat("ZIP64 end record exceeds supported size")
            if sig != b"PK\x06\x06" or zoff + 12 + record_size != epos - 20:
                raise MalformedFormat("invalid ZIP64 end record")
            zrecord = _read_at(f, zoff, 12 + record_size)
            z = struct.unpack_from("<4sQ2H2I4Q", zrecord)
            _, _, _, _, zdisk, zcd, zdiskcount, zcount, zcdsize, zcdoff = z
            if zdisk or zcd or zdiskcount != zcount:
                raise UnsupportedFormat("spanned ZIP64 archives cannot be rewritten")
            for old, actual, sentinel in (
                (diskcount, zdiskcount, 0xFFFF),
                (totalcount, zcount, 0xFFFF),
                (cdsize32, zcdsize, 0xFFFFFFFF),
                (cdoff32, zcdoff, 0xFFFFFFFF),
            ):
                if old != sentinel and old != actual:
                    raise MalformedFormat("inconsistent ZIP64 end record")
            count, cdsize, cdoff, cdpos = zcount, zcdsize, zcdoff, zoff
        elif totalcount == 0xFFFF or cdsize32 == 0xFFFFFFFF or cdoff32 == 0xFFFFFFFF:
            raise UnsupportedFormat("ZIP64 end record is missing")
        if count > MAX_ENTRIES or cdsize > MAX_DIRECTORY_BYTES:
            raise UnsupportedFormat("ZIP directory exceeds supported limits")
        if cdoff + cdsize != cdpos:
            raise UnsupportedFormat("ZIP directory layout cannot be reproduced")
        rawdir = _read_at(f, cdoff, cdsize)
        entries: list[_Entry] = []
        central_order: list[int] = []
        pos = 0
        names: set[bytes] = set()
        decoded: set[str] = set()
        while pos < len(rawdir):
            if pos + 46 > len(rawdir) or rawdir[pos : pos + 4] != b"PK\x01\x02":
                raise MalformedFormat("invalid ZIP central directory")
            h = _CENTRAL.unpack_from(rawdir, pos)
            (
                _,
                made,
                need,
                flags,
                method,
                mt,
                md,
                crc,
                cs,
                us,
                nl,
                xl,
                cl,
                ds,
                ia,
                ea,
                off,
            ) = h
            end = pos + 46 + nl + xl + cl
            if end > len(rawdir):
                raise MalformedFormat("truncated ZIP central record")
            rawname = rawdir[pos + 46 : pos + 46 + nl]
            extra = rawdir[pos + 46 + nl : pos + 46 + nl + xl]
            name = _decode(rawname, flags)
            if rawname in names or name in decoded:
                raise UnsupportedFormat("duplicate ZIP entry names cannot be rewritten")
            names.add(rawname)
            decoded.add(name)
            if flags & (1 | 0x40 | 0x2000):
                raise UnsupportedFormat("encrypted ZIP entries cannot be rewritten")
            if flags & 0x20:
                raise UnsupportedFormat("patched ZIP data cannot be rewritten")
            if method not in (0, 8):
                raise UnsupportedFormat("unsupported ZIP compression method")
            extras = _extra(extra)
            if any(k in (0x17, 0x9901) for k, _ in extras):
                raise UnsupportedFormat("unsupported ZIP extra field")
            if ds:
                raise UnsupportedFormat("split ZIP entries cannot be rewritten")
            central_slots = _zip64_slots(
                extra,
                [us == 0xFFFFFFFF, cs == 0xFFFFFFFF, off == 0xFFFFFFFF],
            )
            raw_values = [us, cs, off]
            for field_index, slot in enumerate(central_slots):
                if slot is not None:
                    raw_values[field_index] = struct.unpack_from("<Q", extra, slot)[0]
            us, cs, off = raw_values
            if not rawname:
                raise MalformedFormat("empty ZIP entry name")
            if name.upper().startswith("META-INF/") and name.upper().endswith(".SF"):
                raise UnsupportedFormat("signed ZIP archives cannot be rewritten")
            entries.append(
                _Entry(
                    name,
                    rawname,
                    flags,
                    method,
                    crc,
                    cs,
                    us,
                    off,
                    rawdir[pos:end],
                    b"",
                    0,
                    0,
                    0,
                    b"",
                    extra,
                    b"",
                    nl,
                )
            )
            central_order.append(len(entries) - 1)
            pos = end
        if len(entries) != count:
            raise MalformedFormat("ZIP entry count does not match directory")
        physical = sorted(entries, key=lambda x: x.offset)
        if (physical and physical[0].offset != 0) or (not physical and cdoff != 0):
            raise UnsupportedFormat("ZIP has a prefix or missing first entry")
        updated: list[_Entry] = []
        for index, entry in enumerate(physical):
            _cancel(cancelled)
            lh = _read_at(f, entry.offset, 30)
            local_fields = _LOCAL.unpack(lh)
            if local_fields[0] != b"PK\x03\x04":
                raise MalformedFormat("invalid ZIP local header")
            _, ver, flags, method, mt, md, crc, cs, us, nl, xl = local_fields
            local_name = _read_at(f, entry.offset + 30, nl)
            local_extra = _read_at(f, entry.offset + 30 + nl, xl)
            if (
                local_name != entry.raw_name
                or method != entry.method
                or (flags & 0x2869) != (entry.flags & 0x2869)
            ):
                raise MalformedFormat("ZIP local and central headers disagree")
            local_slots = _zip64_slots(
                local_extra, [us == 0xFFFFFFFF, cs == 0xFFFFFFFF]
            )
            local_values = [us, cs]
            for field_index, slot in enumerate(local_slots):
                if slot is not None:
                    local_values[field_index] = struct.unpack_from(
                        "<Q", local_extra, slot
                    )[0]
            local_us, local_cs = local_values
            if flags & 8:
                if (
                    crc not in (0, entry.crc)
                    or local_cs not in (0, entry.compressed)
                    or local_us not in (0, entry.size)
                ):
                    raise MalformedFormat("ZIP local sizes disagree")
            elif (
                crc != entry.crc
                or local_cs != entry.compressed
                or local_us != entry.size
            ):
                raise MalformedFormat("ZIP local sizes disagree")
            data = entry.offset + 30 + nl + xl
            dataend = data + entry.compressed
            nextpos = physical[index + 1].offset if index + 1 < len(physical) else cdoff
            if dataend > nextpos:
                raise UnsupportedFormat("overlapping ZIP entries cannot be rewritten")
            descriptor = b""
            if flags & 8:
                gap = nextpos - dataend
                if gap not in (12, 16, 20, 24):
                    raise UnsupportedFormat("invalid ZIP data descriptor")
                desc = _read_at(f, dataend, gap)
                sig = gap in (16, 24)
                if sig and not desc.startswith(b"PK\x07\x08"):
                    raise MalformedFormat("invalid ZIP data descriptor signature")
                body = desc[4:] if sig else desc
                width = 8 if gap in (20, 24) else 4
                descriptor_values = struct.unpack(
                    "<IQQ" if width == 8 else "<III", body
                )
                if descriptor_values != (entry.crc, entry.compressed, entry.size):
                    raise MalformedFormat("ZIP data descriptor disagrees")
                descriptor = desc
            end = dataend + len(descriptor)
            if end != nextpos:
                raise UnsupportedFormat("ZIP entries contain a gap or overlap")
            updated.append(
                replace(
                    entry,
                    local=lh + local_name + local_extra,
                    start=entry.offset,
                    data=data,
                    end=end,
                    descriptor=descriptor,
                    local_extra=local_extra,
                )
            )
        byoffset = {e.offset: i for i, e in enumerate(updated)}
        ordered = tuple(byoffset[e.offset] for e in entries)
        entries_by_name = {entry.name: entry for entry in updated}
        normalized_name_counts: dict[str, int] = {}
        for entry in updated:
            key = entry.name.replace("\\", "/").casefold()
            normalized_name_counts[key] = normalized_name_counts.get(key, 0) + 1
        return ZipLayout(
            tuple(updated),
            ordered,
            tail[candidates[0][0] - tail_start + 22 :],
            cdoff,
            cdsize,
            _read_at(f, epos, 22),
            zrecord,
            locator,
            size,
            MappingProxyType(entries_by_name),
            MappingProxyType(normalized_name_counts),
        )


def _target(layout: ZipLayout, name: str) -> _Entry:
    entry = layout.entries_by_name.get(name)
    if entry is None:
        raise UnsupportedFormat("ZIP entry does not exist")
    if entry.name.endswith("/"):
        raise UnsupportedFormat("directory ZIP entries cannot be replaced")
    key = name.replace("\\", "/").casefold()
    if layout.normalized_name_counts.get(key, 0) > 1:
        raise UnsupportedFormat("ambiguous ZIP entry name")
    for extra in (entry.central_extra, entry.local_extra):
        for kind, body in _extra(extra):
            if (
                kind == 0x7075
                and len(body) >= 5
                and body[0] == 1
                and zlib.crc32(entry.raw_name) & 0xFFFFFFFF
                == struct.unpack_from("<I", body, 1)[0]
            ):
                try:
                    if body[5:].decode("utf-8") != entry.name:
                        raise UnsupportedFormat(
                            "Unicode ZIP path disagrees with entry name"
                        )
                except UnicodeDecodeError as error:
                    raise MalformedFormat("invalid Unicode ZIP path") from error
    local_flags = struct.unpack_from("<H", entry.local, 6)[0]
    if entry.flags & ~0x080E or local_flags & ~0x080E:
        raise UnsupportedFormat("ZIP entry uses features that cannot be reproduced")
    return entry


def extract_entry(
    path: Path,
    layout: ZipLayout,
    name: str,
    destination: Path,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    entry = _target(layout, name)
    created = False
    try:
        with open_stable_source(path) as (source, _), destination.open("xb") as output:
            created = True
            source.seek(entry.data)
            dec = zlib.decompressobj(-15) if entry.method == 8 else None
            remaining, total, crc = entry.compressed, 0, 0
            hasher = SourceHasher()
            while remaining:
                _cancel(cancelled)
                block = source.read(min(_CHUNK, remaining))
                if not block:
                    raise MalformedFormat("truncated ZIP entry")
                remaining -= len(block)
                raw = (
                    dec.decompress(block, max(0, entry.size - total) + 1)
                    if dec
                    else block
                )
                total += len(raw)
                crc = zlib.crc32(raw, crc)
                hasher.update(raw)
                output.write(raw)
                if total > entry.size:
                    raise MalformedFormat("ZIP entry exceeds declared size")
            if dec and (not dec.eof or dec.unused_data or dec.unconsumed_tail):
                raise MalformedFormat("invalid deflate stream")
            if total != entry.size or crc & 0xFFFFFFFF != entry.crc:
                raise MalformedFormat("ZIP entry checksum or size mismatch")
            return hasher.fingerprint()
    except BaseException as error:
        if created:
            try:
                destination.unlink()
            except OSError as cleanup:
                error.add_note(f"Could not remove destination: {cleanup}")
        if isinstance(error, zlib.error):
            raise MalformedFormat("invalid ZIP deflate stream") from error
        raise


def _file_fingerprint(
    path: Path, cancelled: Callable[[], bool] | None
) -> SourceFingerprint:
    h = SourceHasher()
    with open_stable_source(path) as (f, size):
        while True:
            _cancel(cancelled)
            block = f.read(_CHUNK)
            if not block:
                break
            h.update(block)
        if h.bytes_read != size:
            raise MalformedFormat("file changed while reading")
    return h.fingerprint()


def _patch_central(
    record: bytearray, name_length: int, values: tuple[int, int, int]
) -> None:
    extra_start = 46 + name_length
    extra_length = struct.unpack_from("<H", record, 30)[0]
    extra = bytes(record[extra_start : extra_start + extra_length])
    sentinels = [
        struct.unpack_from("<I", record, 24)[0] == 0xFFFFFFFF,
        struct.unpack_from("<I", record, 20)[0] == 0xFFFFFFFF,
        struct.unpack_from("<I", record, 42)[0] == 0xFFFFFFFF,
    ]
    slots = _zip64_slots(extra, sentinels)
    for position, value, slot in zip((24, 20, 42), values, slots):
        _put_value(record, position, value, slot, extra_start)


def _patch_local(
    record: bytearray, name_length: int, values: tuple[int, int, int]
) -> None:
    extra_start = 30 + name_length
    extra_length = struct.unpack_from("<H", record, 28)[0]
    extra = bytes(record[extra_start : extra_start + extra_length])
    usize_sentinel = struct.unpack_from("<I", record, 22)[0] == 0xFFFFFFFF
    csize_sentinel = struct.unpack_from("<I", record, 18)[0] == 0xFFFFFFFF
    slots = _zip64_slots(extra, [usize_sentinel, csize_sentinel])
    _put_value(record, 14, values[0], None, extra_start)
    _put_value(record, 18, values[1], slots[1], extra_start)
    _put_value(record, 22, values[2], slots[0], extra_start)


def _compress_into(
    replacement: BinaryIO,
    output: BinaryIO,
    method: int,
    flags: int,
    cancelled: Callable[[], bool] | None,
) -> tuple[int, int, int]:
    compressor = None
    if method == 8:
        level = {0: 6, 2: 9, 4: 3, 6: 1}[flags & 6]
        compressor = zlib.compressobj(level, zlib.DEFLATED, -15)
    crc = rawsize = compsize = 0
    while True:
        _cancel(cancelled)
        block = replacement.read(_CHUNK)
        if not block:
            break
        rawsize += len(block)
        crc = zlib.crc32(block, crc)
        compressed = compressor.compress(block) if compressor else block
        if compressed:
            output.write(compressed)
            compsize += len(compressed)
    if compressor:
        compressed = compressor.flush()
        output.write(compressed)
        compsize += len(compressed)
    return crc & 0xFFFFFFFF, compsize, rawsize


def _verify(
    source: Path,
    staged: Path,
    original: ZipLayout,
    replacement_fingerprints: Mapping[str, SourceFingerprint],
    cancelled: Callable[[], bool] | None,
) -> None:
    try:
        layout = read_layout(staged, cancelled=cancelled)
    except UnsupportedFormat as error:
        raise MalformedFormat("staged ZIP layout is unsupported") from error
    if (
        len(layout.entries) != len(original.entries)
        or layout.comment != original.comment
    ):
        raise MalformedFormat("staged ZIP metadata differs")
    if tuple(e.name for e in original.entries) != tuple(e.name for e in layout.entries):
        raise MalformedFormat("staged ZIP physical order differs")
    old_eocd, new_eocd = bytearray(original.eocd), bytearray(layout.eocd)
    old_eocd[16:20] = new_eocd[16:20] = b"\0" * 4
    if old_eocd != new_eocd:
        raise MalformedFormat("staged ZIP end record differs")
    if original.zip64:
        old_zip64, new_zip64 = bytearray(original.zip64), bytearray(layout.zip64)
        old_zip64[48:56] = new_zip64[48:56] = b"\0" * 8
        if old_zip64 != new_zip64:
            raise MalformedFormat("staged ZIP64 end record differs")
    if original.locator:
        old_locator, new_locator = (
            bytearray(original.locator),
            bytearray(layout.locator),
        )
        old_locator[8:16] = new_locator[8:16] = b"\0" * 8
        if old_locator != new_locator:
            raise MalformedFormat("staged ZIP64 locator differs")
    for old, new in zip(
        (original.entries[i] for i in original.central_order),
        (layout.entries[i] for i in layout.central_order),
        strict=True,
    ):
        if old.name != new.name or old.method != new.method:
            raise MalformedFormat("staged ZIP entries differ")
        left, right = bytearray(old.central), bytearray(new.central)
        old_extra_start = 46 + old.central_name_length
        new_extra_start = 46 + new.central_name_length
        old_extra_len = struct.unpack_from("<H", left, 30)[0]
        new_extra_len = struct.unpack_from("<H", right, 30)[0]
        old_slots = _zip64_slots(
            bytes(left[old_extra_start : old_extra_start + old_extra_len]),
            [
                struct.unpack_from("<I", left, 24)[0] == 0xFFFFFFFF,
                struct.unpack_from("<I", left, 20)[0] == 0xFFFFFFFF,
                struct.unpack_from("<I", left, 42)[0] == 0xFFFFFFFF,
            ],
        )
        new_slots = _zip64_slots(
            bytes(right[new_extra_start : new_extra_start + new_extra_len]),
            [
                struct.unpack_from("<I", right, 24)[0] == 0xFFFFFFFF,
                struct.unpack_from("<I", right, 20)[0] == 0xFFFFFFFF,
                struct.unpack_from("<I", right, 42)[0] == 0xFFFFFFFF,
            ],
        )
        left[42:46] = right[42:46] = b"\0" * 4
        for slot in old_slots[2:]:
            if slot is not None:
                left[old_extra_start + slot : old_extra_start + slot + 8] = b"\0" * 8
        for slot in new_slots[2:]:
            if slot is not None:
                right[new_extra_start + slot : new_extra_start + slot + 8] = b"\0" * 8
        if old.name in replacement_fingerprints:
            left[16:28] = right[16:28] = b"\0" * 12
            for slot in old_slots[:2]:
                if slot is not None:
                    left[old_extra_start + slot : old_extra_start + slot + 8] = (
                        b"\0" * 8
                    )
            for slot in new_slots[:2]:
                if slot is not None:
                    right[new_extra_start + slot : new_extra_start + slot + 8] = (
                        b"\0" * 8
                    )
        if left != right:
            raise MalformedFormat("staged ZIP central record differs")
        if old.name in replacement_fingerprints:
            left, right = bytearray(old.local), bytearray(new.local)
            old_nl = struct.unpack_from("<H", left, 26)[0]
            new_nl = struct.unpack_from("<H", right, 26)[0]
            old_xl = struct.unpack_from("<H", left, 28)[0]
            new_xl = struct.unpack_from("<H", right, 28)[0]
            old_start, new_start = 30 + old_nl, 30 + new_nl
            old_slots = _zip64_slots(
                bytes(left[old_start : old_start + old_xl]),
                [
                    struct.unpack_from("<I", left, 22)[0] == 0xFFFFFFFF,
                    struct.unpack_from("<I", left, 18)[0] == 0xFFFFFFFF,
                ],
            )
            new_slots = _zip64_slots(
                bytes(right[new_start : new_start + new_xl]),
                [
                    struct.unpack_from("<I", right, 22)[0] == 0xFFFFFFFF,
                    struct.unpack_from("<I", right, 18)[0] == 0xFFFFFFFF,
                ],
            )
            left[14:26] = right[14:26] = b"\0" * 12
            for slot in old_slots:
                if slot is not None:
                    left[old_start + slot : old_start + slot + 8] = b"\0" * 8
            for slot in new_slots:
                if slot is not None:
                    right[new_start + slot : new_start + slot + 8] = b"\0" * 8
            if left != right:
                raise MalformedFormat("staged ZIP local header differs")
        elif old.local != new.local:
            raise MalformedFormat("staged ZIP local header differs")
    try:
        with zipfile.ZipFile(staged) as archive:
            infos = {info.orig_filename: info for info in archive.infolist()}
            for name, expected in replacement_fingerprints.items():
                info = infos.get(name)
                if info is None:
                    raise MalformedFormat("staged ZIP replacement is missing")
                h = SourceHasher()
                with archive.open(info) as entry:
                    while True:
                        _cancel(cancelled)
                        block = entry.read(_CHUNK)
                        if not block:
                            break
                        h.update(block)
                if h.fingerprint() != expected:
                    raise MalformedFormat("staged ZIP replacement differs")
    except (zipfile.BadZipFile, EOFError, zlib.error, OSError) as error:
        raise MalformedFormat("staged ZIP verification failed") from error
    with (
        open_stable_source(source) as (before, _),
        open_stable_source(staged) as (after, _),
    ):
        old_by_name = {e.name: e for e in original.entries}
        new_by_name = {e.name: e for e in layout.entries}
        for name, old in old_by_name.items():
            if name in replacement_fingerprints:
                continue
            new = new_by_name[name]
            if old.end - old.start != new.end - new.start:
                raise MalformedFormat("unchanged ZIP entry length differs")
            amount = old.end - old.start
            pos = 0
            while pos < amount:
                _cancel(cancelled)
                count = min(_CHUNK, amount - pos)
                if _read_at(before, old.start + pos, count) != _read_at(
                    after, new.start + pos, count
                ):
                    raise MalformedFormat("unchanged ZIP entry bytes differ")
                pos += count


def write_zip(
    source: Path,
    staged: Path,
    replacements: Mapping[str, Path],
    *,
    fingerprint: SourceFingerprint,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    if not replacements:
        raise UnsupportedFormat("at least one ZIP entry replacement is required")
    created = False
    try:
        with open_stable_source(source) as (src, size):
            h = SourceHasher()
            while True:
                _cancel(cancelled)
                block = src.read(_CHUNK)
                if not block:
                    break
                h.update(block)
            if h.bytes_read != size or h.fingerprint() != fingerprint:
                raise StaleSourceEvidenceError("ZIP source fingerprint changed")
            layout = read_layout(source, cancelled=cancelled)
            for name in replacements:
                _target(layout, name)
            repl_fps = {
                name: _file_fingerprint(path, cancelled)
                for name, path in replacements.items()
            }
            with staged.open("xb") as out:
                created = True
                offsets: dict[str, int] = {}
                updated: dict[str, tuple[int, int, int]] = {}
                for entry in layout.entries:
                    _cancel(cancelled)
                    offsets[entry.name] = out.tell()
                    if entry.name not in replacements:
                        _copy(src, out, entry.start, entry.end, cancelled)
                        continue
                    local = bytearray(entry.local)
                    _, _, _, _, _, _, oldcrc, oldcs, oldus, nl, xl = _LOCAL.unpack_from(
                        local
                    )
                    local_extra = bytes(local[30 + nl : 30 + nl + xl])
                    local_slots = _zip64_slots(
                        local_extra,
                        [oldus == 0xFFFFFFFF, oldcs == 0xFFFFFFFF],
                    )
                    if local_slots[0] is not None:
                        oldus = struct.unpack_from("<Q", local_extra, local_slots[0])[0]
                    if local_slots[1] is not None:
                        oldcs = struct.unpack_from("<Q", local_extra, local_slots[1])[0]
                    local_pos = out.tell()
                    out.write(local)
                    with replacements[entry.name].open("rb") as replacement:
                        crc, compsize, rawsize = _compress_into(
                            replacement, out, entry.method, entry.flags, cancelled
                        )
                    local_end = out.tell()
                    _patch_local(
                        local,
                        nl,
                        (
                            0 if entry.flags & 8 and oldcrc == 0 else crc,
                            0 if entry.flags & 8 and oldcs == 0 else compsize,
                            0 if entry.flags & 8 and oldus == 0 else rawsize,
                        ),
                    )
                    out.seek(local_pos)
                    out.write(local)
                    out.seek(local_end)
                    if entry.flags & 8:
                        out.write(
                            entry.descriptor[:4]
                            if entry.descriptor.startswith(b"PK\x07\x08")
                            else b""
                        )
                        width = 8 if len(entry.descriptor) in (20, 24) else 4
                        if width == 4 and (
                            compsize >= 0xFFFFFFFF or rawsize >= 0xFFFFFFFF
                        ):
                            raise UnsupportedFormat(
                                "the rewritten archive would need ZIP64 records the original lacks"
                            )
                        out.write(struct.pack("<I", crc))
                        out.write(
                            struct.pack(
                                "<QQ" if width == 8 else "<II", compsize, rawsize
                            )
                        )
                    updated[entry.name] = (crc, compsize, rawsize)
                cd_offset = out.tell()
                for idx in layout.central_order:
                    entry = layout.entries[idx]
                    record = bytearray(entry.central)
                    crc, cs, us = updated.get(
                        entry.name, (entry.crc, entry.compressed, entry.size)
                    )
                    struct.pack_into("<I", record, 16, crc)
                    _patch_central(
                        record, entry.central_name_length, (us, cs, offsets[entry.name])
                    )
                    out.write(record)
                cd_size = out.tell() - cd_offset
                if layout.zip64:
                    z = bytearray(layout.zip64)
                    struct.pack_into("<Q", z, 40, cd_size)
                    struct.pack_into("<Q", z, 48, cd_offset)
                    zoff = out.tell()
                    out.write(z)
                    loc = bytearray(layout.locator)
                    struct.pack_into("<Q", loc, 8, zoff)
                    out.write(loc)
                eocd = bytearray(layout.eocd)
                if struct.unpack_from("<I", eocd, 16)[0] != 0xFFFFFFFF:
                    if cd_offset >= 0xFFFFFFFF:
                        raise UnsupportedFormat(
                            "the rewritten archive would need ZIP64 records the original lacks"
                        )
                    struct.pack_into("<I", eocd, 16, cd_offset)
                out.write(eocd)
                out.write(layout.comment)
        _verify(source, staged, layout, repl_fps, cancelled)
        return _file_fingerprint(staged, cancelled)
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup:
                error.add_note(f"Could not remove staged ZIP: {cleanup}")
        raise


def _copy(
    source: BinaryIO,
    output: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    source.seek(start)
    while start < end:
        _cancel(cancelled)
        block = source.read(min(_CHUNK, end - start))
        if not block:
            raise MalformedFormat("source ended during ZIP copy")
        output.write(block)
        start += len(block)
