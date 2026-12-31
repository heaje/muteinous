"""Writer for small, uncompressed legacy Unreal pak mods."""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Callable, Sequence
from pathlib import Path

from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers.pak import (
    MAGIC,
    read_directory,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    copy_entry as copy_pak_entry,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_CHUNK = 1024 * 1024
_ENTRY = struct.Struct("<QQQI20sBI")


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Pak write cancelled")


def _string(value: str) -> bytes:
    try:
        encoded = value.encode("ascii") + b"\0"
        return struct.pack("<i", len(encoded)) + encoded
    except UnicodeEncodeError:
        encoded = value.encode("utf-16-le") + b"\0\0"
        return struct.pack("<i", -(len(encoded) // 2)) + encoded


def _content_info(
    path: Path, cancelled: Callable[[], bool] | None
) -> tuple[int, bytes]:
    size = 0
    digest = hashlib.sha1()
    with path.open("rb") as source:
        while True:
            _check(cancelled)
            piece = source.read(_CHUNK)
            if not piece:
                break
            size += len(piece)
            digest.update(piece)
    return size, digest.digest()


def write_mod_pak(
    staged: Path,
    *,
    source_version: int,
    mount: str,
    files: Sequence[tuple[str, Path]],
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    """Write and verify a no-compression legacy pak containing replacement files."""
    if source_version < 3:
        raise UnsupportedFormat("Unreal pak versions below 3 are unsupported")
    version = min(source_version, 7)
    names = [name for name, _path in files]
    if len(names) != len(set(names)):
        raise ValueError("duplicate pak entry path")
    info = [(path, *_content_info(path, cancelled)) for _name, path in files]
    created = False
    try:
        with staged.open("xb") as output:
            created = True
            offsets = []
            for (name, _path), (_source, size, digest) in zip(files, info):
                _check(cancelled)
                offset = output.tell()
                offsets.append(offset)
                output.write(_ENTRY.pack(0, size, size, 0, digest, 0, 0))
                with _source.open("rb") as source:
                    while True:
                        _check(cancelled)
                        piece = source.read(_CHUNK)
                        if not piece:
                            break
                        output.write(piece)
            index_offset = output.tell()
            index = bytearray(_string(mount))
            index.extend(struct.pack("<I", len(files)))
            for (name, _path), (_source, size, digest), offset in zip(
                files, info, offsets
            ):
                index.extend(_string(name))
                index.extend(_ENTRY.pack(offset, size, size, 0, digest, 0, 0))
            output.write(index)
            footer = bytearray()
            if version >= 7:
                footer.extend(bytes(16))
            if version >= 4:
                footer.extend(b"\0")
            footer.extend(
                struct.pack("<IIQQ", MAGIC, version, index_offset, len(index))
            )
            footer.extend(hashlib.sha1(index).digest())
            output.write(footer)

        with staged.open("rb") as archive:
            directory = read_directory(archive, staged.stat().st_size)
            if directory.footer.version != version or directory.mount != mount:
                raise MalformedFormat("staged pak metadata mismatch")
            if {entry.path for entry in directory.entries} != set(names) or len(
                directory.entries
            ) != len(files):
                raise MalformedFormat("staged pak paths mismatch")
            entries = {entry.path: entry for entry in directory.entries}
            for name, path in files:
                expected = hashlib.sha1()
                with path.open("rb") as source:
                    while True:
                        _check(cancelled)
                        piece = source.read(_CHUNK)
                        if not piece:
                            break
                        expected.update(piece)
                actual = hashlib.sha1()
                copy_pak_entry(
                    archive,
                    directory,
                    entries[name],
                    actual.update,
                    cancelled=cancelled,
                )
                if actual.digest() != expected.digest():
                    raise MalformedFormat("staged pak content mismatch")
        return fingerprint_file(staged, cancelled=cancelled)
    except BaseException:
        if created:
            staged.unlink(missing_ok=True)
        raise
