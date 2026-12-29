"""Audio discovery and staged reading for generic P3A archives."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from typing import BinaryIO, cast

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.plugins.video_games.formats.audio.archive_claims import (
    claim,
    nested_archive,
    suffix,
)
from muteinous.plugins.video_games.formats.audio.base import (
    ARCHIVE_MINIMUM_ENTRY_BYTES,
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedSound,
    copied_entry,
    reject_identity_conflicts,
)
from muteinous.plugins.video_games.formats.containers.p3a import (
    MAGIC,
    P3ADirectory,
    P3AEntry,
    read_head,
    read_p3a,
)
from muteinous.plugins.video_games.formats.containers.p3a import (
    copy_entry as copy_p3a_entry,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


@dataclass(frozen=True, slots=True)
class P3ASound(Sound):
    entry: P3AEntry = field(kw_only=True)
    directory: P3ADirectory = field(kw_only=True)


def p3a_format(
    inner: Sequence[AudioFormat], limits: AudioLimits = DEFAULT_LIMITS
) -> AudioFormat:
    formats = tuple(inner)
    max_head = max((fmt.head_size for fmt in formats), default=0)
    inner_suffixes = frozenset(ext for fmt in formats for ext in fmt.suffixes)

    def listing(
        stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
    ) -> SoundListing:
        directory = read_p3a(stream, size, cancelled=cancelled)
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        summary: list[Exception] = []
        bank_names: set[str] = set()

        def report(name: str, error: Exception) -> None:
            if suffix(name) in inner_suffixes or suffix(name) in {
                ".p3a",
                ".zip",
                ".vpk",
            }:
                problems.append(SoundProblem(name, error))
            else:
                summary.append(error)

        for name, error in directory.problems:
            report(name, error)
        total = 0
        for entry in directory.entries:
            if cancelled is not None and cancelled():
                raise ReadCancelled("P3A read cancelled")
            try:
                head = read_head(
                    stream,
                    directory,
                    entry,
                    max_head,
                    max_compressed_bytes=limits.max_sound_bytes,
                    cancelled=cancelled,
                )
            except (MalformedFormat, UnsupportedFormat) as error:
                report(entry.name, error)
                continue
            if (
                suffix(entry.name) == ".p3a"
                or head.startswith(MAGIC)
                or nested_archive(entry.name, head)
            ):
                report(
                    entry.name,
                    UnsupportedFormat("Nested archives are unsupported in P3A"),
                )
                continue
            fmt = claim(formats, entry.name, head)
            if fmt is None:
                continue
            bank = fmt.sounds is not None
            limit = (
                (
                    limits.max_bank_bytes
                    if fmt.max_entry_bytes is None
                    else fmt.max_entry_bytes
                )
                if bank
                else limits.max_sound_bytes
            )
            if entry.uncompressed_size > limit:
                report(
                    entry.name,
                    UnsupportedFormat(
                        f"P3A entry exceeds the {describe_limit(limit)} limit"
                    ),
                )
                continue
            total += entry.uncompressed_size
            if total > limits.max_archive_audio_bytes:
                report(
                    entry.name,
                    UnsupportedFormat(
                        f"P3A audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                    ),
                )
                continue
            sound = P3ASound(entry.name, 0, size, entry=entry, directory=directory)
            if not bank:
                sounds.append(sound)
                continue
            bank_names.add(entry.name)
            try:
                with copied_entry(
                    copy_entry, stream, sound, cancelled=cancelled
                ) as staged:
                    staged.seek(0, 2)
                    bank_size = staged.tell()
                    staged.seek(0)
                    bank_lister = fmt.sounds
                    assert bank_lister is not None
                    inner_listing = bank_lister(staged, bank_size, cancelled=cancelled)
                    if inner_listing.release is not None:
                        inner_listing.release()
                problems.extend(
                    SoundProblem(f"{entry.name}::{p.key}", p.error)
                    for p in inner_listing.problems
                )
                sounds.extend(
                    EmbeddedSound(
                        f"{entry.name}::{item.key}",
                        0,
                        size,
                        item.prefetch,
                        (),
                        format=fmt,
                        inner=item,
                        entry=sound,
                        release=inner_listing.release,
                    )
                    for item in inner_listing.sounds
                )
            except ReadCancelled:
                raise
            except (MalformedFormat, UnsupportedFormat, OSError) as error:
                problems.append(SoundProblem(entry.name, error))
        if summary:
            kind = (
                UnsupportedFormat
                if any(isinstance(e, UnsupportedFormat) for e in summary)
                else MalformedFormat
            )
            problems.append(
                SoundProblem(
                    "", kind(f"{len(summary)} unclaimed P3A entries had read errors")
                )
            )
        sounds, conflicts = reject_identity_conflicts(sounds, bank_names)
        return SoundListing(tuple(sounds), tuple(problems + conflicts))

    def copy_entry(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        if not isinstance(entry_sound, P3ASound):
            raise MalformedFormat("P3A sound has no archive entry")
        require_temporary_space(entry_sound.entry.uncompressed_size)
        with temporary_writes():
            copy_p3a_entry(
                source,
                entry_sound.directory,
                entry_sound.entry,
                write,
                max_compressed_bytes=limits.max_sound_bytes,
                cancelled=cancelled,
            )

    @contextmanager
    def open_sound(
        source: BinaryIO, sound: Sound, *, cancelled: Callable[[], bool] | None = None
    ) -> Iterator[AudioReader]:
        if isinstance(sound, EmbeddedSound):
            raise UnsupportedFormat(
                "Embedded P3A bank sounds require a staged bank reader"
            )
        if not isinstance(sound, P3ASound):
            raise MalformedFormat("P3A sound has no archive entry")
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as staged:
            if sound.entry.uncompressed_size > 8 * 1024 * 1024:
                require_temporary_space(sound.entry.uncompressed_size)
            with temporary_writes():
                copy_p3a_entry(
                    source,
                    sound.directory,
                    sound.entry,
                    staged.write,
                    max_compressed_bytes=limits.max_sound_bytes,
                    cancelled=cancelled,
                )
                staged.seek(0)
            head = staged.read(max_head)
            fmt = claim(formats, sound.key, head)
            if fmt is None or fmt.sounds is not None:
                raise UnsupportedFormat(
                    "P3A entry no longer identifies supported audio"
                )
            staged.seek(0)
            try:
                reader = fmt.open(
                    cast(BinaryIO, staged),
                    sound.entry.uncompressed_size,
                    cancelled=cancelled,
                )
            except DecoderUnavailable as error:
                raise UnsupportedFormat(str(error)) from error
            with closing(reader):
                yield reader

    def unsupported(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("P3A sounds must be opened individually")

    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: object = None,
    ) -> int:
        del volumes
        directory = read_p3a(stream, size, cancelled=cancelled)
        for entry in sorted(
            directory.entries, key=lambda item: item.uncompressed_size, reverse=True
        ):
            if entry.uncompressed_size <= ARCHIVE_MINIMUM_ENTRY_BYTES:
                return 0
            if cancelled is not None and cancelled():
                raise ReadCancelled("P3A read cancelled")
            try:
                head = read_head(
                    stream,
                    directory,
                    entry,
                    max_head,
                    max_compressed_bytes=limits.max_sound_bytes,
                    cancelled=cancelled,
                )
            except MalformedFormat, UnsupportedFormat:
                continue
            fmt = claim(formats, entry.name, head)
            if (
                fmt is not None
                and suffix(entry.name) != ".p3a"
                and not nested_archive(entry.name, head)
                and entry.uncompressed_size
                <= (limits.max_bank_bytes if fmt.sounds else limits.max_sound_bytes)
            ):
                return entry.uncompressed_size
        return 0

    return AudioFormat(
        "p3a",
        frozenset({".p3a"}),
        8,
        lambda head: head.startswith(MAGIC),
        unsupported,
        sounds=listing,
        open_sound=open_sound,
        copy_entry=copy_entry,
        minimum_temporary=minimum_temporary,
    )
