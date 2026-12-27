"""Bounded temporary copies and identities for archive-embedded sound banks."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from pathlib import Path
from typing import BinaryIO, cast

from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    CopyEntry,
    Sound,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True, slots=True)
class EmbeddedSound(Sound):
    """Inner sound identity with the archive entry's verified source extent."""

    format: AudioFormat = dataclass_field(kw_only=True)
    inner: Sound = dataclass_field(kw_only=True)
    entry: Sound = dataclass_field(kw_only=True)
    release: Callable[[], None] | None = dataclass_field(default=None, compare=False)


class BoundedSlice:
    """Seekable, bounded view with an independent position over a bank copy."""

    def __init__(self, source: BinaryIO, offset: int, size: int, bound: int) -> None:
        if offset < 0 or size < 0 or offset + size > bound:
            raise MalformedFormat("Inner sound exceeds embedded bank size")
        self.source, self.offset, self.size, self.position = source, offset, size, 0

    def seek(self, offset: int, whence: int = 0) -> int:
        target = (
            offset
            if whence == 0
            else self.position + offset
            if whence == 1
            else self.size + offset
        )
        if whence not in (0, 1, 2) or target < 0:
            raise ValueError("invalid seek")
        self.position = target
        return target

    def tell(self) -> int:
        return self.position

    def read(self, count: int = -1) -> bytes:
        if self.position >= self.size:
            return b""
        amount = (
            self.size - self.position
            if count < 0
            else min(count, self.size - self.position)
        )
        self.source.seek(self.offset + self.position)
        data = self.source.read(amount)
        self.position += len(data)
        return data


def bounded_slice(source: BinaryIO, offset: int, size: int, bound: int) -> BinaryIO:
    """Return a typed, bounded file-like view for existing reader contracts."""
    return cast(BinaryIO, BoundedSlice(source, offset, size, bound))


def reject_identity_conflicts(
    sounds: Sequence[Sound], bank_names: set[str]
) -> tuple[list[Sound], list[SoundProblem]]:
    retained: list[Sound] = []
    problems: list[SoundProblem] = []
    for sound in sounds:
        if isinstance(sound, EmbeddedSound) or not any(
            sound.key.startswith(f"{name}::") for name in bank_names
        ):
            retained.append(sound)
        else:
            problems.append(
                SoundProblem(
                    sound.key,
                    UnsupportedFormat(
                        "Entry name conflicts with an embedded bank identity"
                    ),
                )
            )
    return retained, problems


class EmbeddedEntryCopy:
    """Own one reusable, private fixed-name copy with per-reader file handles."""

    def __init__(
        self,
        copy_entry: CopyEntry,
        source: BinaryIO,
        entry: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
        release: Callable[[], None] | None = None,
    ) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix="muteinous-bank-")
        self.release = release
        self.path = Path(self.directory.name) / "bank.bin"
        try:
            with self.path.open("w+b") as target:
                copy_entry(source, entry, target.write, cancelled=cancelled)
                target.flush()
                self.size = target.tell()
        except BaseException:
            self.close()
            raise

    def open(self) -> BinaryIO:
        return self.path.open("rb")

    def close(self) -> None:
        try:
            self.directory.cleanup()
        finally:
            if self.release is not None:
                release, self.release = self.release, None
                release()


def inner_sound_data(
    fmt: AudioFormat, source: BinaryIO, sound: Sound, bound: int
) -> BinaryIO:
    """Return the format-aware view used to read one sound from an entry copy."""
    if fmt.sound_data is not None:
        return fmt.sound_data(source, sound)
    return bounded_slice(source, sound.offset, sound.size, bound)


@contextmanager
def copied_entry(
    copy_entry: CopyEntry,
    source: BinaryIO,
    entry: Sound,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[BinaryIO]:
    """Copy an archive entry to a private fixed-name temporary directory."""
    copied = EmbeddedEntryCopy(copy_entry, source, entry, cancelled=cancelled)
    try:
        with copied.open() as target:
            yield target
    finally:
        copied.close()


def copy_blocks(
    source: BinaryIO,
    write: Callable[[bytes], object],
    *,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    while True:
        if cancelled is not None and cancelled():
            raise ReadCancelled("Embedded bank copy cancelled")
        block = source.read(CHUNK_SIZE)
        if not block:
            break
        write(block)


@contextmanager
def open_copied_inner_sound(
    copied: EmbeddedEntryCopy,
    sound: EmbeddedSound,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[AudioReader]:
    with copied.open() as source:
        bounded = inner_sound_data(sound.format, source, sound.inner, copied.size)
        with sound.format.read_sound(
            bounded, sound.inner, cancelled=cancelled
        ) as reader:
            yield reader
