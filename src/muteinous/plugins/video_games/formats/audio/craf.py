"""SEAD bank discovery for CRAF archives."""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import BinaryIO, cast

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedSound,
    bounded_slice,
    copy_blocks,
)
from muteinous.plugins.video_games.formats.containers.craf import (
    BANK_HEADER_SIZE,
    MAGIC,
    BankSearch,
    check_cancelled,
    inflate_bank,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)

MAX_BANKS = 100_000
SPOOL_SIZE = 8 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class CrafBank(Sound):
    """One bank's on-disk span: offset and size are positions in the archive."""

    compressed: bool = field(kw_only=True)
    declared: int = field(kw_only=True)


def craf_format(sead: AudioFormat, limits: AudioLimits = DEFAULT_LIMITS) -> AudioFormat:
    lister = sead.sounds
    assert lister is not None

    def listing(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> SoundListing:
        stream.seek(0)
        if stream.read(4) != MAGIC:
            raise UnsupportedFormat("not a CRAF archive")
        search = BankSearch(stream, size, cancelled)
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        total = 0
        count = 0
        for found in search:
            if count >= MAX_BANKS:
                problems.append(
                    SoundProblem(
                        "", UnsupportedFormat("CRAF archive has too many banks")
                    )
                )
                break
            check_cancelled(cancelled)
            offset, declared = found.offset, found.declared
            inner: SoundListing
            if not found.compressed:
                if not BANK_HEADER_SIZE <= declared <= size - offset:
                    continue
                if declared > limits.max_bank_bytes:
                    problems.append(_bank_limit_problem(offset, limits))
                    count += 1
                    search.skip_to(offset + declared)
                    continue
                try:
                    inner = lister(
                        bounded_slice(stream, offset, declared, size),
                        declared,
                        cancelled=cancelled,
                    )
                except MalformedFormat, UnsupportedFormat:
                    continue
                span = declared
            else:
                if declared > limits.max_bank_bytes:
                    problems.append(_bank_limit_problem(offset, limits))
                    count += 1
                    continue
                try:
                    if declared > SPOOL_SIZE:
                        require_temporary_space(declared)
                    with tempfile.SpooledTemporaryFile(max_size=SPOOL_SIZE) as staged:
                        with temporary_writes():
                            end = inflate_bank(
                                stream,
                                offset,
                                size,
                                declared,
                                staged.write,
                                cancelled=cancelled,
                            )
                        staged.seek(0)
                        inner = lister(
                            cast(BinaryIO, staged), declared, cancelled=cancelled
                        )
                except (MalformedFormat, UnsupportedFormat, OSError) as error:
                    problems.append(SoundProblem(str(offset), error))
                    count += 1
                    continue
                span = end - offset
            count += 1
            search.skip_to(offset + span)
            total += declared
            if total > limits.max_archive_audio_bytes:
                problems.append(
                    SoundProblem(
                        str(offset),
                        UnsupportedFormat(
                            f"CRAF audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                        ),
                    )
                )
                continue
            bank = CrafBank(
                str(offset),
                offset,
                span,
                compressed=found.compressed,
                declared=declared,
            )
            sounds.extend(
                EmbeddedSound(
                    f"{offset}::{item.key}",
                    offset,
                    span,
                    item.prefetch,
                    (),
                    format=sead,
                    inner=item,
                    entry=bank,
                )
                for item in inner.sounds
            )
            problems.extend(
                SoundProblem(f"{offset}::{problem.key}", problem.error)
                for problem in inner.problems
            )
        return SoundListing(tuple(sounds), tuple(problems))

    def copy_entry(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        if not isinstance(entry_sound, CrafBank):
            raise MalformedFormat("CRAF sound has no bank entry")
        require_temporary_space(entry_sound.declared)
        with temporary_writes():
            if not entry_sound.compressed:
                source.seek(0)
                copy_blocks(source, write, cancelled=cancelled)
                return
            end = inflate_bank(
                source,
                0,
                entry_sound.size,
                entry_sound.declared,
                write,
                base=entry_sound.offset,
                cancelled=cancelled,
            )
            if end != entry_sound.size:
                raise MalformedFormat("CRAF bank span mismatch")

    def unsupported(
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> AudioReader:
        del stream, size, observe, cancelled
        raise UnsupportedFormat("CRAF banks must be opened individually")

    return AudioFormat(
        "craf",
        frozenset({".earc"}),
        4,
        lambda head: head.startswith(MAGIC),
        unsupported,
        sounds=listing,
        copy_entry=copy_entry,
    )


def _bank_limit_problem(offset: int, limits: AudioLimits) -> SoundProblem:
    return SoundProblem(
        str(offset),
        UnsupportedFormat(
            f"CRAF bank exceeds the {describe_limit(limits.max_bank_bytes)} limit"
        ),
    )
