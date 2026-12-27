"""The one path from a sound to its reader, for the scan and speech jobs.

Each job verifies its sources, builds the views over them, and decides how long
staged banks and archive entry copies live and who shares them. Every reader the
jobs read is opened here, and every staged bank and entry copy they read from is
made here. ``on_read`` is called each time a reader is about to be opened. Each
context manager closes the reader on exit.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from typing import BinaryIO

from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    CopyEntry,
    Sound,
    StagedBank,
)
from muteinous.plugins.video_games.formats.audio.containers import staged_sound_data
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedEntryCopy,
    EmbeddedSound,
    inner_sound_data,
)


def _unreported() -> None:
    pass


@contextmanager
def read_file(
    fmt: AudioFormat,
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None],
    cancelled: Callable[[], bool],
    on_read: Callable[[], None] = _unreported,
) -> Iterator[AudioReader]:
    """Read a sound that is a whole file."""
    on_read()
    with closing(
        fmt.open(stream, size, observe=observe, cancelled=cancelled)
    ) as reader:
        yield reader


@contextmanager
def read_listed_sound(
    fmt: AudioFormat,
    view: BinaryIO,
    sound: Sound,
    *,
    cancelled: Callable[[], bool],
    on_read: Callable[[], None] = _unreported,
) -> Iterator[AudioReader]:
    """Read a sound listed in a container from the caller's view of it."""
    on_read()
    with fmt.read_sound(view, sound, cancelled=cancelled) as reader:
        yield reader


@contextmanager
def read_inner_sound(
    copied: EmbeddedEntryCopy,
    sound: EmbeddedSound,
    *,
    cancelled: Callable[[], bool],
    on_read: Callable[[], None] = _unreported,
) -> Iterator[AudioReader]:
    """Read a listed sound of a bank inside an archive from the entry copy."""
    on_read()
    with copied.open() as source:
        view = inner_sound_data(sound.format, source, sound.inner, copied.size)
        with sound.format.read_sound(view, sound.inner, cancelled=cancelled) as reader:
            yield reader


@contextmanager
def read_bank_sound(
    bank: StagedBank,
    index: int,
    *,
    cancelled: Callable[[], bool],
    on_read: Callable[[], None] = _unreported,
) -> Iterator[AudioReader]:
    """Read one numbered sound of a staged bank."""
    on_read()
    with closing(bank.open(index, cancelled=cancelled)) as reader:
        yield reader


def stage_bank(
    fmt: AudioFormat,
    stream: BinaryIO,
    size: int,
    sound: Sound,
    block_digests: tuple[bytes, ...],
    *,
    cancelled: Callable[[], bool],
) -> StagedBank:
    """Stage a decoder-indexed bank from a verified container."""
    assert fmt.stage is not None
    return fmt.stage(
        staged_sound_data(fmt, stream, size, sound, block_digests),
        sound.size,
        cancelled=cancelled,
    )


def copy_bank_entry(
    copy_entry: CopyEntry,
    view: BinaryIO,
    sound: EmbeddedSound,
    *,
    cancelled: Callable[[], bool],
) -> EmbeddedEntryCopy:
    """Copy the archive entry holding an inner sound; the caller closes it."""
    return EmbeddedEntryCopy(
        copy_entry, view, sound.entry, cancelled=cancelled, release=sound.release
    )


def stage_inner_bank(
    copied: EmbeddedEntryCopy,
    sound: EmbeddedSound,
    *,
    cancelled: Callable[[], bool],
) -> StagedBank:
    """Stage a decoder-indexed bank from an archive entry copy."""
    assert sound.format.stage is not None
    with copied.open() as source:
        return sound.format.stage(
            inner_sound_data(sound.format, source, sound.inner, copied.size),
            sound.inner.size,
            cancelled=cancelled,
        )
