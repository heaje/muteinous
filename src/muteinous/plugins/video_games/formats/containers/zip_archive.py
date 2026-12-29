"""Bounded, read-only indexing and access for ZIP archive entries."""

from __future__ import annotations

import re
import threading
import zipfile
import zlib
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import IO, BinaryIO, cast

from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

MAX_DIRECTORY_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 200_000
MAX_NAME_LENGTH = 1024
CHUNK_SIZE = 64 * 1024
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def _check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("ZIP read cancelled")


class _StreamAdapter:
    """Seekable ZIP file object whose every read uses the verified source."""

    def __init__(self, cancelled: Callable[[], bool] | None) -> None:
        self.source: BinaryIO | None = None
        self.cancelled = cancelled

    def seek(self, offset: int, whence: int = 0) -> int:
        source = self._source()
        _check_cancelled(self.cancelled)
        try:
            return source.seek(offset, whence)
        except ValueError as error:
            raise OSError("invalid ZIP seek") from error

    def tell(self) -> int:
        return self._source().tell()

    def read(self, count: int) -> bytes:
        source = self._source()
        _check_cancelled(self.cancelled)
        if count > MAX_DIRECTORY_BYTES:
            raise UnsupportedFormat("ZIP directory read exceeds supported size limit")
        data = source.read(count)
        _check_cancelled(self.cancelled)
        return data

    def seekable(self) -> bool:
        return True

    def _source(self) -> BinaryIO:
        if self.source is None:
            raise OSError("ZIP source is detached")
        return self.source


@dataclass(slots=True)
class ZipArchive:
    adapter: _StreamAdapter
    file: zipfile.ZipFile
    lock: threading.Lock

    @contextmanager
    def open_entry(
        self,
        info: zipfile.ZipInfo,
        source: BinaryIO,
        cancelled: Callable[[], bool] | None,
    ) -> Iterator[IO[bytes]]:
        with self.lock:
            self.adapter.source = source
            self.adapter.cancelled = cancelled
            try:
                try:
                    with self.file.open(info) as entry:
                        yield entry
                except NotImplementedError as error:
                    raise UnsupportedFormat("unsupported ZIP feature") from error
                except (
                    zipfile.BadZipFile,
                    EOFError,
                    zlib.error,
                    UnicodeDecodeError,
                ) as error:
                    raise MalformedFormat("invalid ZIP entry") from error
            finally:
                self.adapter.source = None


@dataclass(frozen=True, slots=True)
class ZipEntry:
    name: str
    info: zipfile.ZipInfo
    archive: ZipArchive


@dataclass(frozen=True, slots=True)
class ZipProblem:
    name: str
    error: Exception


@dataclass(frozen=True, slots=True)
class ZipDirectory:
    entries: tuple[ZipEntry, ...]
    problems: tuple[ZipProblem, ...]


def unsafe_name(name: str) -> bool:
    return (
        not name
        or len(name) > MAX_NAME_LENGTH
        or name.startswith(("/", "\\"))
        or (len(name) >= 2 and name[1] == ":")
        or (".." in name and ".." in name.replace("\\", "/").split("/"))
        or _CONTROL_CHARACTERS.search(name) is not None
    )


_unsafe_name = unsafe_name


def read_directory(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> ZipDirectory:
    """Read one central directory through the supplied verified view."""
    if size < 0:
        raise MalformedFormat("negative ZIP size")
    _check_cancelled(cancelled)
    adapter = _StreamAdapter(cancelled)
    adapter.source = stream
    try:
        archive_file = zipfile.ZipFile(cast(BinaryIO, adapter))
        infos = archive_file.infolist()
        if len(infos) > MAX_ENTRIES:
            archive_file.close()
            raise UnsupportedFormat("ZIP entry count exceeds supported size limit")
        archive = ZipArchive(adapter, archive_file, threading.Lock())
        adapter.source = None
        counts = Counter(
            info.orig_filename for info in infos if not info.orig_filename.endswith("/")
        )
        duplicates = {name for name, count in counts.items() if count > 1}
        problems = [
            ZipProblem(name[:MAX_NAME_LENGTH], MalformedFormat("duplicate ZIP name"))
            for name in duplicates
        ]
        entries: list[ZipEntry] = []
        for info in sorted(infos, key=lambda item: item.header_offset):
            _check_cancelled(cancelled)
            name = info.orig_filename
            if name.endswith("/") or name in duplicates:
                continue
            if _unsafe_name(name):
                problems.append(
                    ZipProblem(
                        name[:MAX_NAME_LENGTH], MalformedFormat("unsafe ZIP name")
                    )
                )
                continue
            if info.header_offset < 0:
                problems.append(
                    ZipProblem(
                        name[:MAX_NAME_LENGTH],
                        MalformedFormat("negative ZIP header offset"),
                    )
                )
                continue
            flags = info.flag_bits
            if flags & (1 | 0x40):
                problems.append(
                    ZipProblem(
                        name, UnsupportedFormat("encrypted ZIP entries are unsupported")
                    )
                )
                continue
            if flags & 0x20:
                problems.append(
                    ZipProblem(
                        name, UnsupportedFormat("patched ZIP data is unsupported")
                    )
                )
                continue
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                problems.append(
                    ZipProblem(
                        name,
                        UnsupportedFormat(
                            f"unsupported ZIP compression method {info.compress_type}"
                        ),
                    )
                )
                continue
            entries.append(ZipEntry(name, info, archive))
        return ZipDirectory(tuple(entries), tuple(problems))
    except MalformedFormat, UnsupportedFormat, ReadCancelled, OSError:
        raise
    except NotImplementedError as error:
        raise UnsupportedFormat("unsupported ZIP feature") from error
    except (
        zipfile.BadZipFile,
        EOFError,
        zlib.error,
        UnicodeDecodeError,
        ValueError,
    ) as error:
        raise MalformedFormat("invalid ZIP archive") from error
