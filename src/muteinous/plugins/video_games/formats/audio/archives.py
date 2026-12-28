"""Read-only audio discovery and decoding for ZIP archives."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from typing import BinaryIO, cast

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
from muteinous.plugins.video_games.formats.audio.archive_claims import claim as _claim
from muteinous.plugins.video_games.formats.audio.archive_claims import nested_archive
from muteinous.plugins.video_games.formats.audio.archive_claims import suffix as _suffix
from muteinous.plugins.video_games.formats.audio.base import (
    ARCHIVE_MINIMUM_ENTRY_BYTES,
    AudioFormat,
    AudioReader,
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
    copy_blocks,
    reject_identity_conflicts,
)
from muteinous.plugins.video_games.formats.containers.vpk import SIGNATURE_BYTES
from muteinous.plugins.video_games.formats.containers.zip_archive import (
    CHUNK_SIZE,
    ZipEntry,
    read_directory,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


@dataclass(frozen=True, slots=True)
class ZipSound(Sound):
    """A sound identity paired with its shared ZIP archive and directory record."""

    entry: ZipEntry = field(kw_only=True)


def _suffix_claims_audio_or_zip(name: str, suffixes: frozenset[str]) -> bool:
    suffix = _suffix(name)
    return suffix in {".zip", ".vpk"} or suffix in suffixes


def zip_format(
    inner: Sequence[AudioFormat], limits: AudioLimits = DEFAULT_LIMITS
) -> AudioFormat:
    formats = tuple(inner)
    max_head = max((item.head_size for item in formats), default=0)
    inner_suffixes = frozenset(suffix for fmt in formats for suffix in fmt.suffixes)

    def listing(
        stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
    ) -> SoundListing:
        directory = read_directory(stream, size, cancelled=cancelled)
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        total = 0
        unsupported_summary = False
        summary_count = 0

        def summary(error: Exception) -> None:
            nonlocal unsupported_summary, summary_count
            summary_count += 1
            unsupported_summary |= isinstance(error, UnsupportedFormat)

        def entry_problem(name: str, error: Exception) -> None:
            if _suffix_claims_audio_or_zip(name, inner_suffixes):
                problems.append(SoundProblem(name, error))
            else:
                summary(error)

        for problem in directory.problems:
            if _suffix_claims_audio_or_zip(problem.name, inner_suffixes):
                problems.append(SoundProblem(problem.name, problem.error))
            else:
                summary(problem.error)
        bank_names: set[str] = set()
        for entry in directory.entries:
            suffix = _suffix(entry.name)
            try:
                with entry.archive.open_entry(entry.info, stream, cancelled) as opened:
                    head = opened.read(max_head)
            except (MalformedFormat, UnsupportedFormat) as error:
                entry_problem(entry.name, error)
                continue
            if nested_archive(entry.name, head):
                nested_name = (
                    "VPK"
                    if suffix == ".vpk" or head.startswith(SIGNATURE_BYTES)
                    else "ZIP"
                )
                problems.append(
                    SoundProblem(
                        entry.name,
                        UnsupportedFormat(
                            f"Nested {nested_name} archives are unsupported"
                        ),
                    )
                )
                continue
            fmt = _claim(formats, entry.name, head)
            if fmt is None:
                continue
            if fmt.sounds is not None:
                bank_names.add(entry.name)
            bank_limit = (
                limits.max_bank_bytes
                if fmt.max_entry_bytes is None
                else fmt.max_entry_bytes
            )
            if fmt.sounds is not None and entry.info.file_size > bank_limit:
                problems.append(
                    SoundProblem(
                        entry.name,
                        UnsupportedFormat(
                            f"ZIP {'Unity bundle' if fmt.id == 'unity' else 'bank'} entry exceeds the {describe_limit(bank_limit)} limit"
                        ),
                    )
                )
                continue
            if fmt.sounds is None and entry.info.file_size > limits.max_sound_bytes:
                problems.append(
                    SoundProblem(
                        entry.name,
                        UnsupportedFormat(
                            f"ZIP audio entry exceeds the {describe_limit(limits.max_sound_bytes)} limit"
                        ),
                    )
                )
                continue
            total += entry.info.file_size
            if total > limits.max_archive_audio_bytes:
                problems.append(
                    SoundProblem(
                        entry.name,
                        UnsupportedFormat(
                            f"ZIP audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                        ),
                    )
                )
                continue
            zip_sound = ZipSound(entry.name, 0, size, entry=entry)
            if fmt.sounds is not None:
                try:
                    with copied_entry(
                        copy_entry, stream, zip_sound, cancelled=cancelled
                    ) as staged:
                        staged.seek(0, 2)
                        bank_size = staged.tell()
                        staged.seek(0)
                        if bank_size > bank_limit:
                            raise UnsupportedFormat(
                                f"ZIP {'Unity bundle' if fmt.id == 'unity' else 'bank'} entry exceeds the {describe_limit(bank_limit)} limit"
                            )
                        bank_listing = fmt.sounds(
                            staged, bank_size, cancelled=cancelled
                        )
                        inner_sounds = bank_listing.sounds
                        inner_problems = bank_listing.problems
                        inner_release = bank_listing.release
                        if inner_release is not None:
                            inner_release()
                except UnstableSourceError, VerifiedBlockMismatch, ReadCancelled:
                    raise
                except (MalformedFormat, UnsupportedFormat, OSError) as error:
                    problems.append(SoundProblem(entry.name, error))
                    continue
                problems.extend(
                    SoundProblem(f"{entry.name}::{p.key}", p.error)
                    for p in inner_problems
                )
                sounds.extend(
                    EmbeddedSound(
                        f"{entry.name}::{item.key}",
                        zip_sound.offset,
                        zip_sound.size,
                        item.prefetch,
                        zip_sound.extents,
                        format=fmt,
                        inner=item,
                        entry=zip_sound,
                        release=inner_release,
                    )
                    for item in inner_sounds
                )
            else:
                sounds.append(zip_sound)
        if summary_count:
            error_type = UnsupportedFormat if unsupported_summary else MalformedFormat
            problems.append(
                SoundProblem(
                    "",
                    error_type(
                        f"{summary_count} unclaimed ZIP entries had directory or read errors"
                    ),
                )
            )
        sounds, conflicts = reject_identity_conflicts(sounds, bank_names)
        problems.extend(conflicts)
        return SoundListing(tuple(sounds), tuple(problems))

    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> int:
        directory = read_directory(stream, size, cancelled=cancelled)
        if (
            sum(entry.info.file_size for entry in directory.entries)
            > limits.max_archive_audio_bytes
        ):
            return 0
        for entry in sorted(
            directory.entries, key=lambda item: item.info.file_size, reverse=True
        ):
            if entry.info.file_size <= ARCHIVE_MINIMUM_ENTRY_BYTES:
                break
            if cancelled is not None and cancelled():
                raise ReadCancelled("ZIP read cancelled")
            try:
                with entry.archive.open_entry(entry.info, stream, cancelled) as opened:
                    head = opened.read(max_head)
            except MalformedFormat, UnsupportedFormat:
                continue
            if nested_archive(entry.name, head):
                continue
            fmt = _claim(formats, entry.name, head)
            if fmt is None:
                continue
            entry_size = entry.info.file_size
            if fmt.sounds is not None:
                limit = (
                    limits.max_bank_bytes
                    if fmt.max_entry_bytes is None
                    else fmt.max_entry_bytes
                )
                if entry_size <= limit:
                    return entry_size
            elif entry_size <= limits.max_sound_bytes:
                return entry_size
        return 0

    @contextmanager
    def open_sound(
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Iterator[AudioReader]:
        if isinstance(sound, EmbeddedSound):
            raise UnsupportedFormat("Embedded bank sounds require a staged bank reader")
        if not isinstance(sound, ZipSound):
            raise MalformedFormat("ZIP sound has no archive entry")
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as staged:
            staged_size = 0
            if sound.entry.info.file_size > 8 * 1024 * 1024:
                require_temporary_space(sound.entry.info.file_size)
            with temporary_writes():
                with sound.entry.archive.open_entry(
                    sound.entry.info, source, cancelled
                ) as opened:
                    while True:
                        if cancelled is not None and cancelled():
                            raise ReadCancelled("ZIP read cancelled")
                        block = opened.read(CHUNK_SIZE)
                        if not block:
                            break
                        staged.write(block)
                        staged_size += len(block)
                staged.seek(0)
            head = staged.read(max_head)
            fmt = _claim(formats, sound.entry.name, head)
            if fmt is None or fmt.sounds is not None:
                raise UnsupportedFormat(
                    "ZIP entry no longer identifies supported audio"
                )
            staged.seek(0)
            try:
                reader = fmt.open(
                    cast(BinaryIO, staged),
                    staged_size,
                    cancelled=cancelled,
                )
            except DecoderUnavailable as error:
                raise UnsupportedFormat(str(error)) from error
            with closing(reader):
                yield reader

    def unsupported_open(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("ZIP sounds must be opened individually")

    def copy_entry(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        if not isinstance(entry_sound, ZipSound):
            raise MalformedFormat("ZIP entry has no directory record")
        require_temporary_space(entry_sound.entry.info.file_size)
        with temporary_writes():
            with entry_sound.entry.archive.open_entry(
                entry_sound.entry.info, source, cancelled
            ) as opened:
                copy_blocks(cast(BinaryIO, opened), write, cancelled=cancelled)

    return AudioFormat(
        "zip",
        frozenset({".zip"}),
        4,
        lambda head: head.startswith((b"PK\x03\x04", b"PK\x05\x06")),
        unsupported_open,
        sounds=listing,
        open_sound=open_sound,
        copy_entry=copy_entry,
        minimum_temporary=minimum_temporary,
    )
