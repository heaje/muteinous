"""Bounded-memory Valve VPK extraction and rewriting."""

from __future__ import annotations

import bisect
import contextlib
import hashlib
import struct
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers.vpk import (
    EMBEDDED_ARCHIVE_INDEX,
    ENTRY_RECORD_SIZE,
    ENTRY_TERMINATOR,
    V1_HEADER_SIZE,
    V2_HEADER_SIZE,
    VPKEntry,
    read_directory,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_BLOCK = 128 * 1024
_RECORD = struct.Struct("<IHHIIH")
_MD5 = struct.Struct("<III16s")


@dataclass(frozen=True, slots=True)
class _Record:
    name: str
    position: int
    crc: int
    preload_len: int
    archive_index: int
    offset: int
    data_size: int
    preload: bytes


@dataclass(frozen=True, slots=True)
class _Checksum:
    key: int
    offset: int
    count: int
    digest: bytes
    raw: bytes


@dataclass(frozen=True, slots=True)
class VPKLayout:
    version: int
    header: bytes
    tree: bytes
    embedded: int
    checksums: tuple[_Checksum, ...]
    other_hashes: bytes
    file_size: int
    records: tuple[_Record, ...]
    entries: tuple[VPKEntry, ...]
    records_by_name: Mapping[str, tuple[_Record, ...]]
    folded_name_counts: Mapping[str, int]
    overlapping_positions: frozenset[int]


@dataclass(frozen=True, slots=True)
class VPKStagedFile:
    volume: int | None
    path: Path
    original_fingerprint: SourceFingerprint
    fingerprint: SourceFingerprint


def _cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("VPK operation cancelled")


def _at(stream: BinaryIO, offset: int, count: int) -> bytes:
    stream.seek(offset)
    data = stream.read(count)
    if len(data) != count:
        raise MalformedFormat("truncated VPK section")
    return data


def _walk(tree: bytes) -> tuple[_Record, ...]:
    records = []
    pos = 0

    def string() -> bytes:
        nonlocal pos
        end = tree.find(b"\0", pos)
        if end < 0:
            raise MalformedFormat("truncated VPK tree string")
        result = tree[pos:end]
        pos = end + 1
        return result

    while True:
        ext = string()
        if not ext:
            break
        while True:
            directory = string()
            if not directory:
                break
            while True:
                stem = string()
                if not stem:
                    break
                at = pos
                if pos + ENTRY_RECORD_SIZE > len(tree):
                    raise MalformedFormat("truncated VPK entry record")
                crc, plen, key, offset, size, marker = _RECORD.unpack_from(tree, pos)
                pos += ENTRY_RECORD_SIZE
                if marker != ENTRY_TERMINATOR or pos + plen > len(tree):
                    raise MalformedFormat("invalid VPK entry record")
                preload = tree[pos : pos + plen]
                pos += plen
                name = stem.decode("utf-8", "backslashreplace")
                if ext != b" ":
                    name += "." + ext.decode("utf-8", "backslashreplace")
                if directory != b" ":
                    name = directory.decode("utf-8", "backslashreplace") + "/" + name
                records.append(_Record(name, at, crc, plen, key, offset, size, preload))
    if pos != len(tree):
        raise MalformedFormat("trailing VPK tree bytes")
    return tuple(records)


def read_layout(
    directory: Path, *, cancelled: Callable[[], bool] | None = None
) -> VPKLayout:
    with open_stable_source(directory) as (f, size):
        parsed = read_directory(f, size, cancelled=cancelled)
        header = _at(f, 0, V1_HEADER_SIZE if parsed.version == 1 else V2_HEADER_SIZE)
        tree = _at(f, len(header), parsed.tree_size)
        if parsed.version == 1:
            embedded = size - len(header) - len(tree)
            checks: tuple[_Checksum, ...] = ()
            other = b""
        else:
            embedded, csize, osize, sigsize = struct.unpack_from("<IIII", header, 12)
            if (
                sigsize
                or osize not in (0, 48)
                or csize > 16 * 1024 * 1024
                or csize % 28
            ):
                raise UnsupportedFormat("unsupported VPK checksum sections")
            if len(header) + len(tree) + embedded + csize + osize != size:
                raise UnsupportedFormat(
                    "VPK v2 file has an unsupported trailing section"
                )
            f.seek(len(header) + len(tree) + embedded)
            raw = f.read(csize)
            checks = tuple(
                _Checksum(key, offset, count, digest, raw[i : i + 28])
                for i in range(0, len(raw), 28)
                for key, offset, count, digest in (_MD5.unpack_from(raw, i),)
            )
            if any(c.key > EMBEDDED_ARCHIVE_INDEX for c in checks):
                raise UnsupportedFormat("unsupported VPK checksum archive index")
            other = _at(f, len(header) + len(tree) + embedded + csize, osize)
        records = _walk(tree)
        by_name: dict[str, list[_Record]] = {}
        folded_counts: dict[str, int] = {}
        by_archive: dict[int, list[_Record]] = {}
        for record in records:
            by_name.setdefault(record.name, []).append(record)
            folded = record.name.replace("\\", "/").casefold()
            folded_counts[folded] = folded_counts.get(folded, 0) + 1
            if record.data_size:
                by_archive.setdefault(record.archive_index, []).append(record)
        overlaps: set[int] = set()
        for archive_records in by_archive.values():
            ordered = sorted(archive_records, key=lambda item: item.offset)
            max_end = -1
            for index, record in enumerate(ordered):
                end = record.offset + record.data_size
                if max_end > record.offset or (
                    index + 1 < len(ordered) and ordered[index + 1].offset < end
                ):
                    overlaps.add(record.position)
                max_end = max(max_end, end)
        return VPKLayout(
            parsed.version,
            header,
            tree,
            embedded,
            checks,
            other,
            size,
            records,
            parsed.entries,
            {name: tuple(items) for name, items in by_name.items()},
            folded_counts,
            frozenset(overlaps),
        )


def _target(layout: VPKLayout, name: str) -> _Record:
    matches = layout.records_by_name.get(name, ())
    if not matches:
        raise UnsupportedFormat("VPK entry does not exist")
    norm = name.replace("\\", "/").casefold()
    if len(matches) != 1 or layout.folded_name_counts.get(norm, 0) != 1:
        raise UnsupportedFormat("ambiguous VPK entry name")
    rec = matches[0]
    if rec.data_size:
        end = rec.offset + rec.data_size
        if rec.offset > 0xFFFFFFFF or end > 0x100000000:
            raise UnsupportedFormat("VPK data region exceeds supported bounds")
        if rec.archive_index == EMBEDDED_ARCHIVE_INDEX and end > layout.embedded:
            raise UnsupportedFormat("VPK data region is outside embedded data")
        if rec.position in layout.overlapping_positions:
            raise UnsupportedFormat("shared VPK data cannot be rewritten")
    return rec


def target_volume(layout: VPKLayout, name: str) -> int | None:
    rec = _target(layout, name)
    return (
        None
        if rec.archive_index == EMBEDDED_ARCHIVE_INDEX or not rec.data_size
        else rec.archive_index
    )


def _region(layout: VPKLayout, rec: _Record, size: int) -> tuple[int, int]:
    base = (
        len(layout.header) + len(layout.tree)
        if rec.archive_index == EMBEDDED_ARCHIVE_INDEX
        else 0
    )
    length = layout.embedded if rec.archive_index == EMBEDDED_ARCHIVE_INDEX else size
    if rec.offset + rec.data_size > length:
        raise UnsupportedFormat("VPK data region exceeds section")
    return base + rec.offset, rec.data_size


def _hash_file(
    path: Path, cancelled: Callable[[], bool] | None = None
) -> SourceFingerprint:
    hasher = SourceHasher()
    with open_stable_source(path) as (f, size):
        while True:
            _cancel(cancelled)
            block = f.read(_BLOCK)
            if not block:
                break
            hasher.update(block)
        if hasher.bytes_read != size:
            raise MalformedFormat("VPK file changed while reading")
    return hasher.fingerprint()


def extract_entry(
    directory: Path,
    layout: VPKLayout,
    name: str,
    destination: Path,
    *,
    volume: Path | None,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    rec = _target(layout, name)
    path = (
        directory
        if rec.archive_index == EMBEDDED_ARCHIVE_INDEX or not rec.data_size
        else volume
    )
    if path is None:
        raise MalformedFormat("VPK entry volume is unavailable")
    created = False
    try:
        with open_stable_source(path) as (src, size), destination.open("xb") as out:
            created = True
            hasher, crc = SourceHasher(), 0
            for data in (rec.preload,):
                out.write(data)
                hasher.update(data)
                crc = zlib.crc32(data, crc)
            if rec.data_size:
                start, length = _region(layout, rec, size)
                src.seek(start)
                remaining = length
                while remaining:
                    _cancel(cancelled)
                    data = src.read(min(_BLOCK, remaining))
                    if not data:
                        raise MalformedFormat("truncated VPK entry")
                    out.write(data)
                    hasher.update(data)
                    crc = zlib.crc32(data, crc)
                    remaining -= len(data)
            if crc & 0xFFFFFFFF != rec.crc:
                raise MalformedFormat("VPK entry CRC mismatch")
            return hasher.fingerprint()
    except BaseException as error:
        if created:
            try:
                destination.unlink()
            except OSError as cleanup:
                error.add_note(f"Could not remove destination: {cleanup}")
        raise


def _copy(
    source: BinaryIO,
    out: BinaryIO,
    start: int,
    length: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    source.seek(start)
    while length:
        _cancel(cancelled)
        block = source.read(min(_BLOCK, length))
        if not block:
            raise MalformedFormat("truncated VPK source")
        out.write(block)
        length -= len(block)


def _write_section(
    source: BinaryIO,
    base: int,
    length: int,
    splices: list[tuple[int, int, Path, int, int]],
    out: BinaryIO,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    position = 0
    for start, old, path, skip, new in sorted(splices):
        if start < position or start + old > length:
            raise UnsupportedFormat("overlapping VPK splices")
        _copy(source, out, base + position, start - position, cancelled)
        with path.open("rb") as replacement:
            replacement.seek(skip)
            remaining = new
            while remaining:
                _cancel(cancelled)
                data = replacement.read(min(_BLOCK, remaining))
                if not data:
                    raise MalformedFormat("replacement changed while writing")
                out.write(data)
                remaining -= len(data)
        position = start + old
    _copy(source, out, base + position, length - position, cancelled)


def _verify(
    directory: Path,
    original: VPKLayout,
    targets: Mapping[str, _Record],
    replacement_info: Mapping[str, tuple[int, int, SourceFingerprint]],
    source_handles: Mapping[int | None, tuple[BinaryIO, int]],
    staged_paths: Mapping[int | None, Path],
    cancel: Callable[[], bool] | None,
) -> None:
    try:
        staged = read_layout(staged_paths[None], cancelled=cancel)
    except UnsupportedFormat as error:
        raise MalformedFormat("staged VPK layout is unsupported") from error
    if (
        staged.version != original.version
        or len(staged.tree) != len(original.tree)
        or len(staged.records) != len(original.records)
    ):
        raise MalformedFormat("staged VPK layout differs")
    if tuple(
        (r.name, r.position, r.archive_index, r.preload_len) for r in staged.records
    ) != tuple(
        (r.name, r.position, r.archive_index, r.preload_len) for r in original.records
    ):
        raise MalformedFormat("staged VPK records differ")
    staged_by_position = {record.position: record for record in staged.records}
    old_header, new_header = bytearray(original.header), bytearray(staged.header)
    if original.version == 2:
        old_header[12:20] = new_header[12:20]
    if old_header != new_header:
        raise MalformedFormat("staged VPK header differs")
    changed_sections = {
        record.archive_index for record in targets.values() if record.data_size
    }
    expected_sizes: dict[int, int] = {}
    for name, record in targets.items():
        if record.data_size:
            expected_sizes[record.archive_index] = (
                expected_sizes.get(record.archive_index, 0)
                + replacement_info[name][0]
                - record.preload_len
                - record.data_size
            )
    for section, difference in expected_sizes.items():
        if section == EMBEDDED_ARCHIVE_INDEX:
            if staged.embedded != original.embedded + difference:
                raise MalformedFormat("staged VPK embedded section size differs")
        else:
            path = staged_paths.get(section)
            if (
                path is None
                or path.stat().st_size != source_handles[section][1] + difference
            ):
                raise MalformedFormat("staged VPK chunk size differs")
    if original.version == 2:
        staged_checks_by_key: dict[int, list[bytes]] = {}
        for item in staged.checksums:
            staged_checks_by_key.setdefault(item.key, []).append(item.raw)
        original_checks_by_key: dict[int, list[bytes]] = {}
        for check in original.checksums:
            original_checks_by_key.setdefault(check.key, []).append(check.raw)
        changed_checksum_keys = {
            EMBEDDED_ARCHIVE_INDEX if section is None else section
            for section in changed_sections
        }
        if any(
            staged_checks_by_key.get(key, []) != records
            for key, records in original_checks_by_key.items()
            if key not in changed_checksum_keys
        ):
            raise MalformedFormat("staged VPK unchanged checksum differs")
    old_tree, new_tree = bytearray(original.tree), bytearray(staged.tree)
    target_positions = {r.position for r in targets.values()}
    for rec in original.records:
        new_record = staged_by_position[rec.position]
        for tree, record in ((old_tree, rec), (new_tree, new_record)):
            struct.pack_into("<I", tree, record.position, 0)
            struct.pack_into("<I", tree, record.position + 8, 0)
            struct.pack_into("<I", tree, record.position + 12, 0)
        if rec.position in target_positions:
            new_rec = new_record
            new_tree[
                new_rec.position + ENTRY_RECORD_SIZE : new_rec.position
                + ENTRY_RECORD_SIZE
                + new_rec.preload_len
            ] = b"\0" * new_rec.preload_len
            old_tree[
                rec.position + ENTRY_RECORD_SIZE : rec.position
                + ENTRY_RECORD_SIZE
                + rec.preload_len
            ] = b"\0" * rec.preload_len
    if old_tree != new_tree:
        raise MalformedFormat("staged VPK tree differs")
    for name, rec in targets.items():
        new = staged_by_position[rec.position]
        fp = _hash_region(staged_paths, staged, new)
        size, crc, expected = replacement_info[name]
        if new.crc != crc or new.preload_len + new.data_size != size or fp != expected:
            raise MalformedFormat("staged VPK replacement differs")
    changes_by_section: dict[int, list[tuple[int, int]]] = {}
    for name, record in targets.items():
        if record.data_size:
            changes_by_section.setdefault(record.archive_index, []).append(
                (
                    record.offset,
                    replacement_info[name][0] - record.preload_len - record.data_size,
                )
            )
    prefixes: dict[int, tuple[list[int], list[int]]] = {}
    for section, changes in changes_by_section.items():
        changes.sort()
        starts: list[int] = []
        sums: list[int] = []
        total = 0
        for start, delta in changes:
            starts.append(start)
            total += delta
            sums.append(total)
        prefixes[section] = (starts, sums)
    for old, new in zip(original.records, staged.records, strict=True):
        if old.data_size:
            starts, sums = prefixes.get(old.archive_index, ([], []))
            index = bisect.bisect_left(starts, old.offset) - 1
            shift = sums[index] if index >= 0 else 0
            if new.offset != old.offset + shift:
                raise MalformedFormat("staged VPK offset differs")
        elif new.offset != old.offset:
            raise MalformedFormat("staged VPK empty-entry offset differs")
        if old.position not in target_positions and (
            new.crc != old.crc or new.data_size != old.data_size
        ):
            raise MalformedFormat("staged VPK unchanged record differs")
    # Compare every original gap and tail independently of the splice writer.
    grouped: dict[int, list[_Record]] = {}
    for rec in targets.values():
        if rec.data_size:
            grouped.setdefault(rec.archive_index, []).append(rec)
    for key, (source, old_size) in source_handles.items():
        staged_path = staged_paths.get(None if key is None else key)
        if staged_path is None:
            continue
        old_base = len(original.header) + len(original.tree) if key is None else 0
        new_base = len(staged.header) + len(staged.tree) if key is None else 0
        old_len = original.embedded if key is None else old_size
        archive_index = EMBEDDED_ARCHIVE_INDEX if key is None else key
        if archive_index in changed_sections:
            old_records = sorted(
                (
                    r
                    for r in original.records
                    if r.archive_index == archive_index and r.data_size
                ),
                key=lambda record: record.offset,
            )
            new_records = sorted(
                (
                    r
                    for r in staged.records
                    if r.archive_index == archive_index and r.data_size
                ),
                key=lambda record: record.offset,
            )
            old_cursor = 0
            old_is_contiguous = bool(old_records) and old_records[0].offset == 0
            for old_record in old_records:
                if old_record.offset != old_cursor:
                    old_is_contiguous = False
                    break
                old_cursor += old_record.data_size
            if old_is_contiguous and old_cursor == old_len:
                old_cursor = new_cursor = 0
                for old_record, new_record in zip(
                    old_records, new_records, strict=True
                ):
                    if (
                        old_record.offset != old_cursor
                        or new_record.offset != new_cursor
                    ):
                        raise MalformedFormat("staged VPK section coverage differs")
                    old_cursor += old_record.data_size
                    new_cursor += new_record.data_size
                new_len = (
                    staged.embedded if key is None else staged_paths[key].stat().st_size
                )
                if old_cursor != old_len or new_cursor != new_len:
                    raise MalformedFormat("staged VPK section coverage differs")
        oldpos = newpos = 0
        changed_targets = sorted(
            grouped.get(EMBEDDED_ARCHIVE_INDEX if key is None else key, []),
            key=lambda r: r.offset,
        )
        with open_stable_source(staged_path) as (after, _):
            for rec in changed_targets:
                newrec = staged_by_position[rec.position]
                if not _read_equal(
                    source,
                    after,
                    old_base + oldpos,
                    new_base + newpos,
                    rec.offset - oldpos,
                    cancel,
                ):
                    raise MalformedFormat("staged VPK unchanged bytes differ")
                oldpos = rec.offset + rec.data_size
                newpos = newrec.offset + newrec.data_size
            if not _read_equal(
                source,
                after,
                old_base + oldpos,
                new_base + newpos,
                old_len - oldpos,
                cancel,
            ):
                raise MalformedFormat("staged VPK unchanged bytes differ")
    if original.version == 2:
        if staged.other_hashes:
            with open_stable_source(staged_paths[None]) as (f, size):
                f.seek(0)
                raw = f.read(size - 16)
            checkbytes = b"".join(c.raw for c in staged.checksums)
            if (
                staged.other_hashes
                != hashlib.md5(staged.tree).digest()
                + hashlib.md5(checkbytes).digest()
                + hashlib.md5(raw).digest()
            ):
                raise MalformedFormat("staged VPK hashes differ")
        for check in staged.checksums:
            key = None if check.key == EMBEDDED_ARCHIVE_INDEX else check.key
            path = staged_paths.get(key)
            if path is None:
                continue
            base = len(staged.header) + len(staged.tree) if key is None else 0
            if (
                _md5_region(path, base + check.offset, check.count, cancel)
                != check.digest
            ):
                raise MalformedFormat("staged VPK checksum differs")


def _read_equal(
    left: BinaryIO,
    right: BinaryIO,
    leftpos: int,
    rightpos: int,
    count: int,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    while count:
        _cancel(cancelled)
        amount = min(_BLOCK, count)
        if _at(left, leftpos, amount) != _at(right, rightpos, amount):
            return False
        leftpos += amount
        rightpos += amount
        count -= amount
    return True


def _hash_region(
    paths: Mapping[int | None, Path], layout: VPKLayout, rec: _Record
) -> SourceFingerprint:
    if not rec.data_size:
        hasher = SourceHasher()
        hasher.update(rec.preload)
        return hasher.fingerprint()
    path = (
        paths[None]
        if rec.archive_index == EMBEDDED_ARCHIVE_INDEX
        else paths[rec.archive_index]
    )
    h = SourceHasher()
    with open_stable_source(path) as (f, size):
        h.update(rec.preload)
        if rec.data_size:
            start, length = _region(layout, rec, size)
            f.seek(start)
            while length:
                data = f.read(min(_BLOCK, length))
                if not data:
                    raise MalformedFormat("truncated VPK data")
                h.update(data)
                length -= len(data)
    return h.fingerprint()


def _md5_stream(
    stream: BinaryIO,
    start: int,
    count: int,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    digest = hashlib.md5()
    stream.seek(start)
    while count:
        _cancel(cancelled)
        data = stream.read(min(_BLOCK, count))
        if not data:
            raise MalformedFormat("truncated VPK checksum region")
        digest.update(data)
        count -= len(data)
    return digest.digest()


def _md5_region(
    path: Path, start: int, count: int, cancelled: Callable[[], bool] | None = None
) -> bytes:
    with path.open("rb") as f:
        return _md5_stream(f, start, count, cancelled)


def _checksum_ranges(
    records: list[_Checksum], old_len: int, new_len: int
) -> list[tuple[int, int]]:
    if new_len == old_len:
        return [(r.offset, r.count) for r in records]
    if len(records) == 1:
        record = records[0]
        if (
            record.offset == 0
            and record.count == old_len
            and new_len <= max(record.count, 1 << 20)
        ):
            return [(0, new_len)]
        raise UnsupportedFormat("VPK checksum layout cannot be reproduced")
    if len(records) > 1:
        piece = records[0].count
        position = 0
        for index, record in enumerate(records):
            if record.offset != position or (
                record.count != piece
                and not (index == len(records) - 1 and record.count <= piece)
            ):
                raise UnsupportedFormat("VPK checksum layout cannot be reproduced")
            position += record.count
        if position != old_len or piece == 0:
            raise UnsupportedFormat("VPK checksum layout cannot be reproduced")
        return [
            (offset, min(piece, new_len - offset))
            for offset in range(0, new_len, piece)
        ]
    raise UnsupportedFormat("VPK checksum layout cannot be reproduced")


def write_vpk(
    directory: Path,
    volumes: Mapping[int, Path],
    replacements: Mapping[str, Path],
    staging: Path,
    *,
    fingerprints: Mapping[int | None, SourceFingerprint],
    cancelled: Callable[[], bool] | None = None,
) -> tuple[VPKStagedFile, ...]:
    if not replacements:
        raise UnsupportedFormat("at least one VPK replacement is required")
    created: list[Path] = []
    try:
        layout = read_layout(directory, cancelled=cancelled)
        targets = {name: _target(layout, name) for name in replacements}
        keys = {
            None if r.archive_index == EMBEDDED_ARCHIVE_INDEX else r.archive_index
            for r in targets.values()
            if r.archive_index == EMBEDDED_ARCHIVE_INDEX or r.data_size
        }
        keys.add(None)
        handles: dict[int | None, tuple[BinaryIO, int]] = {}
        with contextlib.ExitStack() as stack:
            paths: dict[int | None, Path] = {None: directory}
            for key in keys:
                if key is not None:
                    if key not in volumes:
                        raise MalformedFormat("VPK entry volume is unavailable")
                    paths[key] = volumes[key]
            for key, path in paths.items():
                if key not in keys:
                    continue
                f, size = stack.enter_context(open_stable_source(path))
                h = SourceHasher()
                while True:
                    _cancel(cancelled)
                    block = f.read(_BLOCK)
                    if not block:
                        break
                    h.update(block)
                if (
                    fingerprints.get(key) is None
                    or h.bytes_read != size
                    or h.fingerprint() != fingerprints.get(key)
                ):
                    raise StaleSourceEvidenceError("VPK source fingerprint changed")
                handles[key] = (f, size)
            info: dict[str, tuple[int, int, SourceFingerprint, bytes]] = {}
            for name, path in replacements.items():
                rec = targets[name]
                h, crc, preload = SourceHasher(), 0, b""
                with open_stable_source(path) as (f, size):
                    if size > 0xFFFFFFFF:
                        raise UnsupportedFormat("VPK replacement exceeds u32 length")
                    first = f.read(rec.preload_len)
                    preload = first
                    if len(preload) != rec.preload_len:
                        raise UnsupportedFormat(
                            "replacement cannot preserve VPK preload layout"
                        )
                    h.update(preload)
                    crc = zlib.crc32(preload, crc)
                    while True:
                        _cancel(cancelled)
                        block = f.read(_BLOCK)
                        if not block:
                            break
                        h.update(block)
                        crc = zlib.crc32(block, crc)
                    if (not rec.data_size and size != rec.preload_len) or (
                        rec.data_size and size <= rec.preload_len
                    ):
                        raise UnsupportedFormat(
                            "replacement cannot preserve VPK preload layout"
                        )
                info[name] = (size, crc & 0xFFFFFFFF, h.fingerprint(), preload)
            splices: dict[int | None, list[tuple[int, int, Path, int, int]]] = {}
            for name, rec in targets.items():
                if rec.data_size:
                    key = (
                        None
                        if rec.archive_index == EMBEDDED_ARCHIVE_INDEX
                        else rec.archive_index
                    )
                    size = info[name][0] - rec.preload_len
                    splices.setdefault(key, []).append(
                        (
                            rec.offset,
                            rec.data_size,
                            replacements[name],
                            rec.preload_len,
                            size,
                        )
                    )
            changed = set(splices)
            for key, section_splices in splices.items():
                old_length = layout.embedded if key is None else handles[key][1]
                new_length = old_length + sum(
                    new - old for _, old, _, _, new in section_splices
                )
                if new_length > 0xFFFFFFFF:
                    raise UnsupportedFormat("VPK section exceeds u32 length")
            if layout.version == 2 and layout.other_hashes:
                with open_stable_source(directory) as (f, _):
                    data_digest = _md5_stream(f, 0, layout.file_size - 16, cancelled)
                if (
                    layout.other_hashes
                    != hashlib.md5(layout.tree).digest()
                    + hashlib.md5(b"".join(c.raw for c in layout.checksums)).digest()
                    + data_digest
                ):
                    raise UnsupportedFormat("VPK checksums do not match the file")
            if layout.version == 2:
                for c in layout.checksums:
                    key = None if c.key == EMBEDDED_ARCHIVE_INDEX else c.key
                    if key in handles:
                        checksum_file, size = handles[key]
                        if c.offset + c.count > (
                            layout.embedded if key is None else size
                        ):
                            raise UnsupportedFormat(
                                "VPK checksums do not match the file"
                            )
                        base = (
                            len(layout.header) + len(layout.tree) if key is None else 0
                        )
                        if (
                            _md5_stream(
                                checksum_file, base + c.offset, c.count, cancelled
                            )
                            != c.digest
                        ):
                            raise UnsupportedFormat(
                                "VPK checksums do not match the file"
                            )
            tree = bytearray(layout.tree)
            delta_before: dict[int | None, Callable[[int], int]] = {}
            changes_by_key: dict[int | None, list[tuple[int, int]]] = {}
            for name, rec in targets.items():
                if rec.data_size:
                    key = (
                        None
                        if rec.archive_index == EMBEDDED_ARCHIVE_INDEX
                        else rec.archive_index
                    )
                    changes_by_key.setdefault(key, []).append(
                        (
                            rec.offset,
                            info[name][0] - rec.preload_len - rec.data_size,
                        )
                    )
            for key in splices:
                changes = changes_by_key[key]

                changes.sort()
                starts = [start for start, _ in changes]
                sums: list[int] = []
                total = 0
                for _, delta in changes:
                    total += delta
                    sums.append(total)

                def before(
                    offset: int,
                    starts: list[int] = starts,
                    sums: list[int] = sums,
                ) -> int:
                    index = bisect.bisect_left(starts, offset) - 1
                    return sums[index] if index >= 0 else 0

                delta_before[key] = before
            for rec in layout.records:
                if rec.data_size:
                    key = (
                        None
                        if rec.archive_index == EMBEDDED_ARCHIVE_INDEX
                        else rec.archive_index
                    )
                    if key in changed:
                        off = rec.offset + delta_before[key](rec.offset)
                        if off > 0xFFFFFFFF:
                            raise UnsupportedFormat("VPK offset exceeds u32")
                        struct.pack_into("<I", tree, rec.position + 8, off)
                if rec.name in targets:
                    size, crc, _, preload = info[rec.name]
                    struct.pack_into("<I", tree, rec.position, crc)
                    if rec.data_size:
                        struct.pack_into(
                            "<I", tree, rec.position + 12, size - rec.preload_len
                        )
                    tree[
                        rec.position + ENTRY_RECORD_SIZE : rec.position
                        + ENTRY_RECORD_SIZE
                        + rec.preload_len
                    ] = preload
            staged_paths: dict[int | None, Path] = {}
            for key in changed:
                if key is None:
                    continue
                path = staging / ("dir.vpk" if key is None else f"{key:03d}.vpk")
                with path.open("xb") as out:
                    created.append(path)
                    src, size = handles[key]
                    base = len(layout.header) + len(layout.tree) if key is None else 0
                    length = layout.embedded if key is None else size
                    _write_section(src, base, length, splices[key], out, cancelled)
                staged_paths[key] = path
            outpath = staging / "dir.vpk"
            with outpath.open("x+b") as directory_out:
                if outpath not in created:
                    created.append(outpath)
                header = bytearray(layout.header)
                if layout.version == 2:
                    struct.pack_into(
                        "<I",
                        header,
                        12,
                        layout.embedded
                        + sum(i[4] - i[1] for i in splices.get(None, [])),
                    )
                directory_out.write(header)
                directory_out.write(tree)
                # Embedded bytes are copied from the original directory, regardless of targets.
                if None in splices:
                    with open_stable_source(directory) as (src, _):
                        _write_section(
                            src,
                            len(layout.header) + len(layout.tree),
                            layout.embedded,
                            splices[None],
                            directory_out,
                            cancelled,
                        )
                else:
                    with open_stable_source(directory) as (src, _):
                        _copy(
                            src,
                            directory_out,
                            len(layout.header) + len(layout.tree),
                            layout.embedded,
                            cancelled,
                        )
                if layout.version == 2:
                    # Recreate changed checksum ranges; preserve unchanged records verbatim.
                    grouped: dict[int, list[_Checksum]] = {}
                    for c in layout.checksums:
                        grouped.setdefault(c.key, []).append(c)
                    replacements_by_key: dict[int, list[bytes]] = {}
                    for key, records in grouped.items():
                        section_key = None if key == EMBEDDED_ARCHIVE_INDEX else key
                        if section_key not in changed:
                            continue
                        srcpath = (
                            outpath
                            if section_key is None
                            else staged_paths[section_key]
                        )
                        old_size = (
                            layout.embedded
                            if section_key is None
                            else handles[section_key][1]
                        )
                        new_size = old_size + sum(
                            new - old for _, old, _, _, new in splices[section_key]
                        )
                        ranges = _checksum_ranges(records, old_size, new_size)
                        generated: list[bytes] = []
                        for off, count in ranges:
                            directory_out.flush()
                            digest = _md5_region(
                                srcpath,
                                (len(header) + len(tree) if section_key is None else 0)
                                + off,
                                count,
                            )
                            generated.append(_MD5.pack(key, off, count, digest))
                        replacements_by_key[key] = generated
                    checksum_records: list[bytes] = []
                    emitted_keys: set[int] = set()
                    for checksum in layout.checksums:
                        if checksum.key in replacements_by_key:
                            if checksum.key not in emitted_keys:
                                checksum_records.extend(
                                    replacements_by_key[checksum.key]
                                )
                                emitted_keys.add(checksum.key)
                        else:
                            checksum_records.append(checksum.raw)
                    checksum_blob = b"".join(checksum_records)
                    struct.pack_into("<I", header, 16, len(checksum_blob))
                    directory_out.seek(0)
                    directory_out.write(header)
                    directory_out.seek(0, 2)
                    directory_out.write(checksum_blob)
                    if layout.other_hashes:
                        directory_out.flush()
                        tree_hash = hashlib.md5(tree).digest()
                        checks_hash = hashlib.md5(checksum_blob).digest()
                        directory_out.write(tree_hash + checks_hash)
                        directory_out.flush()
                        directory_out.seek(0)
                        md = hashlib.md5()
                        while True:
                            block = directory_out.read(_BLOCK)
                            if not block:
                                break
                            md.update(block)
                        directory_out.seek(0, 2)
                        directory_out.write(md.digest())
            staged_paths[None] = outpath
            verify_paths: dict[int | None, Path] = {None: outpath}
            verify_paths.update(
                {k: v for k, v in staged_paths.items() if k is not None}
            )
            with contextlib.ExitStack() as verify_stack:
                verify_handles = {
                    key: verify_stack.enter_context(open_stable_source(paths[key]))
                    for key in handles
                }
                _verify(
                    directory,
                    layout,
                    targets,
                    {n: (v[0], v[1], v[2]) for n, v in info.items()},
                    verify_handles,
                    verify_paths,
                    cancelled,
                )
            result = []
            for key, path in staged_paths.items():
                original = fingerprints[key]
                fp = _hash_file(path, cancelled)
                if fp != original:
                    result.append(VPKStagedFile(key, path, original, fp))
                else:
                    path.unlink()
                    created.remove(path)
            return tuple(
                sorted(result, key=lambda x: -1 if x.volume is None else x.volume)
            )
    except BaseException:
        for path in created:
            try:
                path.unlink()
            except OSError:
                pass
        raise
