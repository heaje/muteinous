"""Audio entries in generic Source VPK containers."""

from __future__ import annotations

import zlib
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import BinaryIO

from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
from muteinous.plugins.video_games.formats.audio.archive_claims import (
    claim,
    nested_archive,
    suffix,
)
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Extent,
    OpenVolume,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.containers.vpk import (
    CHUNK_SIZE,
    VPKDirectory,
    VPKEntry,
    read_directory,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

MAX_VPK_SOUND_BYTES = 512 * 1024 * 1024
MAX_VPK_AUDIO_BYTES = 32 * 1024 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class VPKSound(Sound):
    entry: VPKEntry = field(kw_only=True)


def _volume_name(filename: str, index: int) -> str:
    stem = filename[:-8] if filename.casefold().endswith("_dir.vpk") else None
    if stem is None:
        raise MalformedFormat("VPK container name cannot have numbered volumes")
    return f"{stem}_{index:03d}.vpk"


def _volume_owner(filename: str) -> str | None:
    path = PurePosixPath(filename)
    stem = path.name
    if stem.casefold().endswith(".vpk"):
        marker = stem[:-4].rfind("_")
        suffix_text = stem[marker + 1 : -4] if marker >= 0 else ""
        if len(suffix_text) >= 3 and suffix_text.isdecimal():
            return f"{stem[:marker]}_dir.vpk"
    return None


def _entry_extents(
    directory: VPKDirectory, entry: VPKEntry, file_size: int
) -> tuple[Extent, ...]:
    result: list[Extent] = []
    if entry.preload:
        result.append(Extent(None, entry.preload_offset, len(entry.preload)))
    if entry.data_size:
        if entry.archive_index == 0x7FFF:
            offset = directory.header_size + directory.tree_size + entry.offset
            boundary = (
                directory.header_size
                + directory.tree_size
                + directory.embedded_data_size
                if directory.version == 2
                else file_size
            )
            if offset + entry.data_size > boundary:
                raise MalformedFormat("VPK entry exceeds embedded data section")
            result.append(Extent(None, offset, entry.data_size))
        else:
            result.append(Extent(entry.archive_index, entry.offset, entry.data_size))
    return tuple(result)


def vpk_format(inner: Sequence[AudioFormat]) -> AudioFormat:
    formats = tuple(inner)
    max_head = max((fmt.head_size for fmt in formats), default=0)
    inner_suffixes = frozenset(s for fmt in formats for s in fmt.suffixes)

    def read_head(
        stream: BinaryIO,
        container_size: int,
        extents: tuple[Extent, ...],
        cancelled: Callable[[], bool] | None,
        volume: tuple[BinaryIO, int] | None,
    ) -> tuple[bytes, Exception | None]:
        result = bytearray()
        read_error: Exception | None = None
        for extent in extents:
            if len(result) >= max_head:
                break
            if cancelled is not None and cancelled():
                raise ReadCancelled("VPK read cancelled")
            if extent.volume is None:
                source, size = stream, container_size
            elif volume is None:
                read_error = MalformedFormat("VPK entry requires an unavailable volume")
                break
            else:
                source, size = volume
            if extent.offset < 0 or extent.offset + extent.size > size:
                read_error = MalformedFormat("VPK entry extent exceeds source size")
                break
            try:
                source.seek(extent.offset)
                count = min(max_head - len(result), extent.size)
                block = source.read(count)
                result.extend(block)
                if len(block) != count:
                    read_error = MalformedFormat("truncated VPK entry extent")
                    break
            except UnstableSourceError:
                raise
            except OSError as error:
                read_error = error
                break
        return bytes(result), read_error

    def listing(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> SoundListing:
        directory = read_directory(stream, size, cancelled=cancelled)
        sounds: list[VPKSound] = []
        problems: list[SoundProblem] = []
        summary = 0
        unsupported_summary = False

        def error(name: str, exc: Exception) -> None:
            nonlocal summary, unsupported_summary
            if suffix(name) in inner_suffixes or suffix(name) in {".vpk", ".zip"}:
                problems.append(SoundProblem(name, exc))
            else:
                summary += 1
                unsupported_summary |= isinstance(exc, UnsupportedFormat)

        for name, exc in directory.problems:
            error(name, exc)
        total = 0

        def add_entry(
            entry: VPKEntry,
            opened: tuple[BinaryIO, int] | None,
            open_error: Exception | None,
        ) -> None:
            nonlocal total
            try:
                extents = _entry_extents(directory, entry, size)
            except MalformedFormat as exc:
                error(entry.name, exc)
                return
            head, read_error = read_head(stream, size, extents, cancelled, opened)
            if open_error is not None:
                read_error = open_error
            if nested_archive(entry.name, head):
                error(
                    entry.name,
                    UnsupportedFormat("Nested archives are unsupported in VPK"),
                )
                return
            fmt = claim(formats, entry.name, head)
            if fmt is None:
                if read_error is not None:
                    error(entry.name, read_error)
                return
            if fmt.sounds is not None:
                error(
                    entry.name,
                    UnsupportedFormat(
                        "Nested audio containers are unsupported in VPK archives"
                    ),
                )
                return
            sound_size = sum(extent.size for extent in extents)
            if sound_size > MAX_VPK_SOUND_BYTES:
                error(
                    entry.name,
                    UnsupportedFormat("VPK audio entry exceeds the 512 MiB limit"),
                )
                return
            total += sound_size
            if total > MAX_VPK_AUDIO_BYTES:
                error(
                    entry.name,
                    UnsupportedFormat("VPK audio exceeds the 32 GiB limit"),
                )
                return
            sounds.append(
                VPKSound(entry.name, 0, sound_size, extents=extents, entry=entry)
            )

        grouped: dict[int | None, list[VPKEntry]] = {}
        for entry in directory.entries:
            volume_id = entry.archive_index if entry.archive_index != 0x7FFF else None
            grouped.setdefault(volume_id, []).append(entry)
        for volume_id, entries in grouped.items():
            if cancelled is not None and cancelled():
                raise ReadCancelled("VPK read cancelled")
            needs_volume = volume_id is not None and any(
                len(entry.preload) < max_head and entry.data_size > 0
                for entry in entries
            )
            if not needs_volume:
                for entry in entries:
                    add_entry(entry, None, None)
                continue
            if volumes is None:
                error_value: Exception | None = MalformedFormat(
                    "VPK entry requires an unavailable volume reader"
                )
                for entry in entries:
                    add_entry(entry, None, error_value)
                continue
            assert volume_id is not None
            try:
                with volumes(volume_id) as opened:
                    for entry in entries:
                        add_entry(entry, opened, None)
            except UnstableSourceError:
                raise
            except (OSError, MalformedFormat) as error_value:
                for entry in entries:
                    add_entry(entry, None, error_value)
        if summary:
            kind = UnsupportedFormat if unsupported_summary else MalformedFormat
            problems.append(
                SoundProblem(
                    "",
                    kind(
                        f"{summary} unclaimed VPK entries had directory or read errors"
                    ),
                )
            )
        return SoundListing(tuple(sounds), tuple(problems))

    @contextmanager
    def open_sound(
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Iterator[AudioReader]:
        if not isinstance(sound, VPKSound):
            raise MalformedFormat("VPK sound has no directory entry")
        crc = 0
        source.seek(0)
        remaining = sound.size
        while remaining:
            if cancelled is not None and cancelled():
                raise ReadCancelled("VPK read cancelled")
            block = source.read(min(CHUNK_SIZE, remaining))
            if not block:
                raise MalformedFormat("truncated VPK entry")
            crc = zlib.crc32(block, crc)
            remaining -= len(block)
        if crc & 0xFFFFFFFF != sound.entry.crc32:
            raise MalformedFormat("VPK entry CRC mismatch")
        source.seek(0)
        head = source.read(max_head)
        fmt = claim(formats, sound.key, head)
        if fmt is None or fmt.sounds is not None:
            raise UnsupportedFormat("VPK entry no longer identifies supported audio")
        source.seek(0)
        try:
            reader = fmt.open(source, sound.size, cancelled=cancelled)
        except DecoderUnavailable as exc:
            raise UnsupportedFormat(str(exc)) from exc
        yield reader

    def unsupported_open(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("VPK sounds must be opened individually")

    return AudioFormat(
        "vpk",
        frozenset({".vpk"}),
        4,
        lambda head: head.startswith(b"\x34\x12\xaa\x55"),
        unsupported_open,
        sounds=listing,
        open_sound=open_sound,
        volume_name=_volume_name,
        volume_owner=_volume_owner,
    )
