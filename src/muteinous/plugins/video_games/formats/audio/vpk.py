"""Audio entries in generic Source VPK containers."""

from __future__ import annotations

import zlib
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import PurePosixPath
from typing import BinaryIO, cast

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
from muteinous.plugins.video_games.formats.audio.archive_claims import (
    claim,
    nested_archive,
    suffix,
)
from muteinous.plugins.video_games.formats.audio.base import (
    ARCHIVE_MINIMUM_ENTRY_BYTES,
    AudioFormat,
    AudioReader,
    CopyEntry,
    Extent,
    OpenVolume,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.containers import (
    VerifiedBlockMismatch,
)
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedSound,
    copied_entry,
    reject_identity_conflicts,
)
from muteinous.plugins.video_games.formats.containers.vpk import (
    CHUNK_SIZE,
    EMBEDDED_ARCHIVE_INDEX,
    SIGNATURE_BYTES,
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

DIRECTORY_FILE_SUFFIX = "_dir.vpk"
VOLUME_NUMBER_WIDTH = 3


def _copy_crc_checked(
    entry: VPKEntry,
    blocks: Iterator[bytes],
    write: Callable[[bytes], object],
    cancelled: Callable[[], bool] | None,
) -> None:
    crc = 0
    for block in blocks:
        if cancelled is not None and cancelled():
            raise ReadCancelled("VPK read cancelled")
        write(block)
        crc = zlib.crc32(block, crc)
    if crc & 0xFFFFFFFF != entry.crc32:
        raise MalformedFormat("VPK entry CRC mismatch")


def _extent_blocks(
    extents: tuple[Extent, ...],
    source: BinaryIO,
    source_size: int,
    volume: tuple[BinaryIO, int] | None,
    cancelled: Callable[[], bool] | None,
) -> Iterator[bytes]:
    for extent in extents:
        if extent.volume is None:
            extent_source, extent_size = source, source_size
        elif volume is None:
            raise MalformedFormat("VPK entry volume is unavailable")
        else:
            extent_source, extent_size = volume
        if extent.offset + extent.size > extent_size:
            raise MalformedFormat("VPK entry extent exceeds source size")
        extent_source.seek(extent.offset)
        remaining = extent.size
        while remaining:
            if cancelled is not None and cancelled():
                raise ReadCancelled("VPK read cancelled")
            block = extent_source.read(min(CHUNK_SIZE, remaining))
            if not block:
                raise MalformedFormat("truncated VPK entry")
            remaining -= len(block)
            yield block


@dataclass(frozen=True)
class _ListedVPKEntryCopy:
    entry: VPKEntry
    extents: tuple[Extent, ...]
    source_size: int
    volume: tuple[BinaryIO, int] | None

    def __call__(
        self,
        source: BinaryIO,
        _sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        require_temporary_space(sum(extent.size for extent in self.extents))
        with temporary_writes():
            _copy_crc_checked(
                self.entry,
                _extent_blocks(
                    self.extents, source, self.source_size, self.volume, cancelled
                ),
                write,
                cancelled,
            )


@dataclass(frozen=True, slots=True)
class VPKSound(Sound):
    entry: VPKEntry = field(kw_only=True)


def _volume_name(filename: str, index: int) -> str:
    stem = (
        filename[: -len(DIRECTORY_FILE_SUFFIX)]
        if filename.casefold().endswith(DIRECTORY_FILE_SUFFIX)
        else None
    )
    if stem is None:
        raise MalformedFormat("VPK container name cannot have numbered volumes")
    return f"{stem}_{index:0{VOLUME_NUMBER_WIDTH}d}.vpk"


def _volume_owner(filename: str) -> tuple[str, ...]:
    path = PurePosixPath(filename)
    stem = path.name
    if stem.casefold().endswith(".vpk"):
        marker = stem[:-4].rfind("_")
        suffix_text = stem[marker + 1 : -4] if marker >= 0 else ""
        if len(suffix_text) >= VOLUME_NUMBER_WIDTH and suffix_text.isdecimal():
            return (f"{stem[:marker]}{DIRECTORY_FILE_SUFFIX}",)
    return ()


def _entry_extents(
    directory: VPKDirectory, entry: VPKEntry, file_size: int
) -> tuple[Extent, ...]:
    result: list[Extent] = []
    if entry.preload:
        result.append(Extent(None, entry.preload_offset, len(entry.preload)))
    if entry.data_size:
        if entry.archive_index == EMBEDDED_ARCHIVE_INDEX:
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


def vpk_format(
    inner: Sequence[AudioFormat], limits: AudioLimits = DEFAULT_LIMITS
) -> AudioFormat:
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
        sounds: list[Sound] = []
        soundless: list[Sound] = []
        problems: list[SoundProblem] = []
        summary = 0
        unsupported_summary = False

        def error(name: str, exc: Exception, *, identified: bool = False) -> None:
            nonlocal summary, unsupported_summary
            if (
                identified
                or suffix(name) in inner_suffixes
                or suffix(name) in {".vpk", ".zip"}
            ):
                problems.append(SoundProblem(name, exc))
            else:
                summary += 1
                unsupported_summary |= isinstance(exc, UnsupportedFormat)

        for name, exc in directory.problems:
            error(name, exc)
        total = 0
        claimed_bank_names: set[str] = set()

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
            sound_size = sum(extent.size for extent in extents)
            is_bank = fmt.sounds is not None
            bank_limit = (
                limits.max_bank_bytes
                if fmt.max_entry_bytes is None
                else fmt.max_entry_bytes
            )
            if is_bank:
                claimed_bank_names.add(entry.name)
                if read_error is not None:
                    error(entry.name, read_error, identified=True)
                    return
            if sound_size > (bank_limit if is_bank else limits.max_sound_bytes):
                error(
                    entry.name,
                    UnsupportedFormat(
                        f"VPK {'Unity bundle' if fmt.id == 'unity' else 'bank'} entry exceeds the {describe_limit(bank_limit)} limit"
                        if is_bank
                        else f"VPK audio entry exceeds the {describe_limit(limits.max_sound_bytes)} limit"
                    ),
                    identified=True,
                )
                return
            total += sound_size
            if total > limits.max_archive_audio_bytes:
                error(
                    entry.name,
                    UnsupportedFormat(
                        f"VPK audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                    ),
                    identified=True,
                )
                return
            vpk_sound = VPKSound(
                entry.name, 0, sound_size, extents=extents, entry=entry
            )
            if is_bank:
                try:
                    with copied_entry(
                        cast(
                            CopyEntry,
                            _ListedVPKEntryCopy(entry, extents, size, opened),
                        ),
                        stream,
                        vpk_sound,
                        cancelled=cancelled,
                    ) as staged:
                        staged.seek(0, 2)
                        bank_size = staged.tell()
                        staged.seek(0)
                        bank_lister = fmt.sounds
                        assert bank_lister is not None
                        bank_listing = bank_lister(
                            staged, bank_size, cancelled=cancelled
                        )
                        inner_sounds = bank_listing.sounds
                        inner_problems = bank_listing.problems
                        inner_release = bank_listing.release
                        if inner_release is not None:
                            inner_release()
                except UnstableSourceError, VerifiedBlockMismatch, ReadCancelled:
                    raise
                except (MalformedFormat, UnsupportedFormat, OSError) as exc:
                    error(entry.name, exc, identified=True)
                    return
                for problem in inner_problems:
                    problems.append(
                        SoundProblem(f"{entry.name}::{problem.key}", problem.error)
                    )
                sounds.extend(
                    EmbeddedSound(
                        f"{entry.name}::{item.key}",
                        0,
                        sound_size,
                        item.prefetch,
                        extents,
                        format=fmt,
                        inner=item,
                        entry=vpk_sound,
                        release=inner_release,
                    )
                    for item in inner_sounds
                )
                if not inner_sounds and any(
                    extent.volume is not None for extent in extents
                ):
                    soundless.append(vpk_sound)
            else:
                sounds.append(vpk_sound)

        grouped: dict[int | None, list[VPKEntry]] = {}
        for entry in directory.entries:
            volume_id = (
                entry.archive_index
                if entry.archive_index != EMBEDDED_ARCHIVE_INDEX
                else None
            )
            grouped.setdefault(volume_id, []).append(entry)
        for volume_id, entries in grouped.items():
            if cancelled is not None and cancelled():
                raise ReadCancelled("VPK read cancelled")
            needs_volume = volume_id is not None and any(
                (
                    len(entry.preload) < max_head
                    or (
                        (
                            claimed := claim(
                                formats, entry.name, entry.preload[:max_head]
                            )
                        )
                        is not None
                        and claimed.sounds is not None
                    )
                )
                and entry.data_size > 0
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
        sounds, conflicts = reject_identity_conflicts(sounds, claimed_bank_names)
        problems.extend(conflicts)
        return SoundListing(tuple(sounds), tuple(problems), soundless=tuple(soundless))

    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> int:
        directory = read_directory(stream, size, cancelled=cancelled)
        if (
            sum(len(entry.preload) + entry.data_size for entry in directory.entries)
            > limits.max_archive_audio_bytes
        ):
            return 0
        grouped: dict[int | None, list[VPKEntry]] = {}
        for entry in directory.entries:
            volume_id = (
                entry.archive_index
                if entry.archive_index != EMBEDDED_ARCHIVE_INDEX
                else None
            )
            grouped.setdefault(volume_id, []).append(entry)
        best = 0
        for volume_id, entries in grouped.items():
            entries.sort(
                key=lambda entry: len(entry.preload) + entry.data_size,
                reverse=True,
            )
            threshold = max(best, ARCHIVE_MINIMUM_ENTRY_BYTES)
            if len(entries[0].preload) + entries[0].data_size <= threshold:
                continue
            try:
                volume_context = (
                    volumes(volume_id)
                    if volume_id is not None and volumes is not None
                    else nullcontext(None)
                )
                with volume_context as opened:
                    for entry in entries:
                        entry_size = len(entry.preload) + entry.data_size
                        if entry_size <= max(best, ARCHIVE_MINIMUM_ENTRY_BYTES):
                            break
                        if cancelled is not None and cancelled():
                            raise ReadCancelled("VPK read cancelled")
                        try:
                            extents = _entry_extents(directory, entry, size)
                        except MalformedFormat:
                            continue
                        head, error_value = read_head(
                            stream, size, extents, cancelled, opened
                        )
                        if error_value is not None or nested_archive(entry.name, head):
                            continue
                        fmt = claim(formats, entry.name, head)
                        if fmt is None:
                            continue
                        if fmt.sounds is not None:
                            limit = (
                                limits.max_bank_bytes
                                if fmt.max_entry_bytes is None
                                else fmt.max_entry_bytes
                            )
                            required = entry_size if entry_size <= limit else 0
                        elif fmt.minimum_temporary is not None:
                            required = fmt.minimum_temporary(
                                BytesIO(), entry_size, cancelled=cancelled
                            )
                        else:
                            required = 0
                        best = max(best, required)
            except OSError, MalformedFormat:
                continue
        return best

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
        with closing(reader):
            yield reader

    def unsupported_open(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("VPK sounds must be opened individually")

    def copy_entry(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        if not isinstance(entry_sound, VPKSound):
            raise MalformedFormat("VPK entry has no directory record")

        def blocks() -> Iterator[bytes]:
            source.seek(0)
            remaining = entry_sound.size
            while remaining:
                if cancelled is not None and cancelled():
                    raise ReadCancelled("VPK read cancelled")
                block = source.read(min(CHUNK_SIZE, remaining))
                if not block:
                    raise MalformedFormat("truncated VPK entry")
                remaining -= len(block)
                yield block

        require_temporary_space(entry_sound.size)
        with temporary_writes():
            _copy_crc_checked(entry_sound.entry, blocks(), write, cancelled)

    return AudioFormat(
        "vpk",
        frozenset({".vpk"}),
        4,
        lambda head: head.startswith(SIGNATURE_BYTES),
        unsupported_open,
        sounds=listing,
        open_sound=open_sound,
        copy_entry=copy_entry,
        minimum_temporary=minimum_temporary,
        volume_name=_volume_name,
        volume_owner=_volume_owner,
    )
