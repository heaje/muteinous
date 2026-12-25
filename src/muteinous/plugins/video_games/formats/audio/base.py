"""Shared interfaces for game audio readers and format descriptions."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO, Protocol

from muteinous.core.audio.pcm import PCMFormat


class AudioReader(Protocol):
    """A bounded reader whose blocks validate its complete native stream."""

    @property
    def info(self) -> PCMFormat: ...

    @property
    def loop(self) -> tuple[int, int] | None: ...

    @property
    def native_encoding(self) -> str: ...

    def blocks(self) -> Iterator[bytes]: ...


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


@dataclass(frozen=True, slots=True)
class Sound:
    key: str
    offset: int
    size: int
    prefetch: bool = False


@dataclass(frozen=True, slots=True)
class SoundProblem:
    key: str
    error: Exception


@dataclass(frozen=True, slots=True)
class SoundListing:
    sounds: tuple[Sound, ...]
    problems: tuple[SoundProblem, ...] = ()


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
