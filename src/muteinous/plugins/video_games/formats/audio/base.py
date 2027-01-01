"""Shared interfaces for game audio readers and format descriptions."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, closing, contextmanager
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import BinaryIO, Protocol

from muteinous.core.audio.pcm import PCMFormat

ARCHIVE_MINIMUM_ENTRY_BYTES = 8 * 1024 * 1024


class AudioReader(Protocol):
    """A bounded reader whose blocks validate its complete native stream.

    Whoever opens a reader closes it."""

    @property
    def info(self) -> PCMFormat: ...

    @property
    def loop(self) -> tuple[int, int] | None: ...

    @property
    def native_encoding(self) -> str: ...

    def blocks(self) -> Iterator[bytes]: ...

    def close(self) -> None: ...


class OpenAudio(Protocol):
    """Open a reader over a caller-owned binary source."""

    def __call__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> AudioReader: ...


class OpenSound(Protocol):
    def __call__(
        self,
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> AbstractContextManager[AudioReader]: ...


OpenVolume = Callable[[int], AbstractContextManager[tuple[BinaryIO, int]]]


class Reusable(Protocol):
    """Optional source-validity check used before reusing container results."""

    def __call__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> bool: ...


class MinimumTemporary(Protocol):
    def __call__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> int: ...


class CopyEntry(Protocol):
    def __call__(
        self,
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None: ...


class StagedBank(Protocol):
    def count(
        self, *, cancelled: Callable[[], bool] | None = None, first_needed: bool = False
    ) -> int: ...

    def open(
        self, index: int, *, cancelled: Callable[[], bool] | None = None
    ) -> AudioReader: ...

    def close(self) -> None: ...


class StageBank(Protocol):
    def __call__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> StagedBank: ...


@dataclass(frozen=True, slots=True)
class Sound:
    key: str
    offset: int
    size: int
    prefetch: bool = False
    extents: tuple[Extent, ...] = ()
    data_location: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class SoundReference:
    """A sound location referenced in another candidate container."""

    owner: str
    path: str
    size: int
    offset: int
    banks: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Extent:
    """One byte range; a sound may refer to at most one non-container volume."""

    volume: int | None
    offset: int
    size: int


@dataclass(frozen=True, slots=True)
class SoundProblem:
    key: str
    error: Exception


@dataclass(frozen=True, slots=True)
class SoundListing:
    """Listed sounds and read bank entries without sounds; release after use."""

    sounds: tuple[Sound, ...]
    problems: tuple[SoundProblem, ...] = ()
    release: Callable[[], None] | None = dataclass_field(default=None, compare=False)
    soundless: tuple[Sound, ...] = ()
    references: tuple[SoundReference, ...] = ()
    banks: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AudioFormat:
    """One built-in game audio format: candidate recognition and its PCM reader."""

    id: str
    suffixes: frozenset[str]
    head_size: int
    matches_head: Callable[[bytes], bool]
    open: OpenAudio
    decoder: str | None = None
    sounds: Callable[..., SoundListing] | None = None
    open_sound: OpenSound | None = None
    stage: StageBank | None = None
    volume_name: Callable[[str, int], str] | None = None
    volume_owner: Callable[[str], tuple[str, ...]] | None = None
    sound_data: Callable[[BinaryIO, Sound], BinaryIO] | None = None
    copy_entry: CopyEntry | None = None
    max_entry_bytes: int | None = None
    minimum_temporary: MinimumTemporary | None = None
    tail_size: int = 0
    matches_tail: Callable[[bytes], bool] | None = None
    matches_stream: Callable[[BinaryIO, bytes], bool] | None = None
    confirms_head: Callable[[BinaryIO, Callable[[], bool]], bool] | None = None
    cross_references: bool = False
    unclaimed_confirm_size: int | None = None
    reusable: Reusable | None = None

    @contextmanager
    def read_sound(
        self,
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Iterator[AudioReader]:
        """Open one listed sound and keep any owned staging resource scoped."""
        if self.open_sound is not None:
            with self.open_sound(source, sound, cancelled=cancelled) as reader:
                yield reader
            return
        with closing(self.open(source, sound.size, cancelled=cancelled)) as reader:
            yield reader
