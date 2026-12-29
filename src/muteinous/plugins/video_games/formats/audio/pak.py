"""Audio discovery and staged reading for generic Unreal pak archives."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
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
    OpenVolume,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.containers import VerifiedBlockMismatch
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedSound,
    copied_entry,
    reject_identity_conflicts,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    PakDirectory,
    PakEntry,
    matches_tail,
    read_directory,
    read_head,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    copy_entry as copy_pak_entry,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


@dataclass(frozen=True, slots=True)
class PakSound(Sound):
    entry: PakEntry = field(kw_only=True)
    directory: PakDirectory = field(kw_only=True)


def pak_format(
    inner: Sequence[AudioFormat], limits: AudioLimits = DEFAULT_LIMITS
) -> AudioFormat:
    formats = tuple(inner)
    max_head = max((fmt.head_size for fmt in formats), default=0)
    inner_suffixes = frozenset(ext for fmt in formats for ext in fmt.suffixes)

    def report(
        name: str,
        error: Exception,
        problems: list[SoundProblem],
        summary: list[Exception],
    ) -> None:
        if suffix(name) in inner_suffixes or suffix(name) in {".zip", ".vpk", ".pak"}:
            problems.append(SoundProblem(name, error))
        else:
            summary.append(error)

    def listing(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> SoundListing:
        del volumes
        directory = read_directory(stream, size, cancelled=cancelled)
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        summary: list[Exception] = []
        for name, error in directory.problems:
            report(name, error, problems, summary)
        total = 0
        bank_names: set[str] = set()
        for entry in directory.entries:
            if cancelled is not None and cancelled():
                raise ReadCancelled("Pak read cancelled")
            try:
                head = read_head(
                    stream, directory, entry, max_head, cancelled=cancelled
                )
            except (MalformedFormat, UnsupportedFormat) as error:
                report(entry.path, error, problems, summary)
                continue
            if suffix(entry.path) == ".pak" or nested_archive(entry.path, head):
                report(
                    entry.path,
                    UnsupportedFormat("Nested archives are unsupported in pak"),
                    problems,
                    summary,
                )
                continue
            fmt = claim(formats, entry.path, head)
            if fmt is None:
                continue
            bank = fmt.sounds is not None
            limit = (
                limits.max_bank_bytes
                if fmt.max_entry_bytes is None
                else fmt.max_entry_bytes
            )
            if entry.size > (limit if bank else limits.max_sound_bytes):
                report(
                    entry.path,
                    UnsupportedFormat(
                        f"Pak entry exceeds the {describe_limit(limit if bank else limits.max_sound_bytes)} limit"
                    ),
                    problems,
                    summary,
                )
                continue
            total += entry.size
            if total > limits.max_archive_audio_bytes:
                report(
                    entry.path,
                    UnsupportedFormat(
                        f"Pak audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                    ),
                    problems,
                    summary,
                )
                continue
            sound = PakSound(entry.path, 0, size, entry=entry, directory=directory)
            if not bank:
                sounds.append(sound)
                continue
            bank_names.add(entry.path)
            try:
                with copied_entry(
                    copy_entry, stream, sound, cancelled=cancelled
                ) as staged:
                    staged.seek(0, 2)
                    bank_size = staged.tell()
                    staged.seek(0)
                    bank_lister = fmt.sounds
                    assert bank_lister is not None
                    bank_listing = bank_lister(staged, bank_size, cancelled=cancelled)
                    inner_sounds, inner_problems, release = (
                        bank_listing.sounds,
                        bank_listing.problems,
                        bank_listing.release,
                    )
                    if release is not None:
                        release()
            except UnstableSourceError, VerifiedBlockMismatch, ReadCancelled:
                raise
            except (MalformedFormat, UnsupportedFormat, OSError) as error:
                problems.append(SoundProblem(entry.path, error))
                continue
            problems.extend(
                SoundProblem(f"{entry.path}::{item.key}", item.error)
                for item in inner_problems
            )
            sounds.extend(
                EmbeddedSound(
                    f"{entry.path}::{item.key}",
                    0,
                    size,
                    item.prefetch,
                    (),
                    format=fmt,
                    inner=item,
                    entry=sound,
                    release=release,
                )
                for item in inner_sounds
            )
        if summary:
            kind = (
                UnsupportedFormat
                if any(isinstance(error, UnsupportedFormat) for error in summary)
                else MalformedFormat
            )
            problems.append(
                SoundProblem(
                    "", kind(f"{len(summary)} unclaimed pak entries had read errors")
                )
            )
        sounds, conflicts = reject_identity_conflicts(sounds, bank_names)
        problems.extend(conflicts)
        return SoundListing(tuple(sounds), tuple(problems))

    def unsupported_open(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("Pak sounds must be opened individually")

    def copy_entry(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        if not isinstance(entry_sound, PakSound):
            raise MalformedFormat("Pak sound has no archive entry")
        require_temporary_space(entry_sound.entry.size)
        with temporary_writes():
            copy_pak_entry(
                source,
                entry_sound.directory,
                entry_sound.entry,
                write,
                cancelled=cancelled,
            )

    @contextmanager
    def open_sound(
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Iterator[AudioReader]:
        if isinstance(sound, EmbeddedSound):
            raise UnsupportedFormat(
                "Embedded pak bank sounds require a staged bank reader"
            )
        if not isinstance(sound, PakSound):
            raise MalformedFormat("Pak sound has no archive entry")
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as staged:
            if sound.entry.size > 8 * 1024 * 1024:
                require_temporary_space(sound.entry.size)
            with temporary_writes():
                copy_pak_entry(
                    source,
                    sound.directory,
                    sound.entry,
                    staged.write,
                    cancelled=cancelled,
                )
                staged.seek(0)
            head = staged.read(max_head)
            fmt = claim(formats, sound.key, head)
            if fmt is None or fmt.sounds is not None:
                raise UnsupportedFormat(
                    "Pak entry no longer identifies supported audio"
                )
            staged.seek(0)
            try:
                reader = fmt.open(
                    cast(BinaryIO, staged), sound.entry.size, cancelled=cancelled
                )
            except DecoderUnavailable as error:
                raise UnsupportedFormat(str(error)) from error
            with closing(reader):
                yield reader

    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> int:
        del volumes
        directory = read_directory(stream, size, cancelled=cancelled)
        for entry in sorted(
            directory.entries, key=lambda item: item.size, reverse=True
        ):
            if entry.size <= ARCHIVE_MINIMUM_ENTRY_BYTES:
                return 0
            if cancelled is not None and cancelled():
                raise ReadCancelled("Pak read cancelled")
            try:
                head = read_head(
                    stream, directory, entry, max_head, cancelled=cancelled
                )
            except MalformedFormat, UnsupportedFormat:
                continue
            fmt = claim(formats, entry.path, head)
            if fmt is None or nested_archive(entry.path, head):
                continue
            limit = (
                limits.max_bank_bytes
                if fmt.max_entry_bytes is None
                else fmt.max_entry_bytes
            )
            if entry.size <= (
                limit if fmt.sounds is not None else limits.max_sound_bytes
            ):
                return entry.size
        return 0

    return AudioFormat(
        "pak",
        frozenset({".pak"}),
        0,
        lambda _head: False,
        unsupported_open,
        sounds=listing,
        open_sound=open_sound,
        copy_entry=copy_entry,
        minimum_temporary=minimum_temporary,
        tail_size=205,
        matches_tail=matches_tail,
    )
