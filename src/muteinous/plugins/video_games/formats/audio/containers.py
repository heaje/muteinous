"""Bounded Wwise container indexing and media-slice access."""

from __future__ import annotations

from collections.abc import Callable
from typing import BinaryIO

from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.bnk import read_bank
from muteinous.plugins.video_games.formats.audio.pck import read_package
from muteinous.plugins.video_games.formats.audio.wem import WEMReader
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)


def list_bank(
    stream: BinaryIO,
    offset: int,
    size: int,
    *,
    prefix: str = "",
    cancelled: Callable[[], bool] | None = None,
) -> SoundListing:
    stream.seek(offset)
    if stream.read(4) != b"BKHD":
        raise UnsupportedFormat("not a Wwise sound bank")
    media = read_bank(stream, offset, size, cancelled=cancelled)
    return SoundListing(
        tuple(
            Sound(f"{prefix}{item.media_id}", item.offset, item.size, True)
            for item in media
        )
    )


def list_package(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> SoundListing:
    entries = read_package(stream, size, cancelled=cancelled)
    sounds: list[Sound] = []
    problems: list[SoundProblem] = []
    for entry in entries:
        if entry.kind == "bank":
            bank_key = f"bank:{entry.language}:{entry.file_id}"
            try:
                nested = list_bank(
                    stream,
                    entry.offset,
                    entry.size,
                    prefix=f"{bank_key}:",
                    cancelled=cancelled,
                )
            except (MalformedFormat, UnsupportedFormat) as error:
                problems.append(SoundProblem(bank_key, error))
            else:
                sounds.extend(nested.sounds)
                problems.extend(nested.problems)
        else:
            category = "stream" if entry.kind == "stream" else "external"
            sounds.append(
                Sound(
                    f"{category}:{entry.language}:{entry.file_id}",
                    entry.offset,
                    entry.size,
                )
            )
    return SoundListing(tuple(sounds), tuple(problems))


def bank_format(
    decoder: Callable[[], VgmstreamDecoder] | None,
) -> AudioFormat:
    def matches(head: bytes) -> bool:
        return head.startswith(b"BKHD")

    return AudioFormat(
        "bnk",
        frozenset({".bnk"}),
        4,
        matches,
        lambda stream, size, **kwargs: WEMReader(
            stream, size, decoder=decoder, **kwargs
        ),
        "vgmstream-r2168",
        lambda stream, size, **kwargs: list_bank(stream, 0, size, **kwargs),
    )


def package_format(
    decoder: Callable[[], VgmstreamDecoder] | None,
) -> AudioFormat:
    return AudioFormat(
        "pck",
        frozenset({".pck"}),
        4,
        lambda head: head.startswith(b"AKPK"),
        lambda stream, size, **kwargs: WEMReader(
            stream, size, decoder=decoder, **kwargs
        ),
        "vgmstream-r2168",
        list_package,
    )


class BoundedSlice:
    """Seekable view constrained to one range of a caller-owned source."""

    def __init__(
        self,
        source: BinaryIO,
        offset: int,
        size: int,
    ) -> None:
        self.source = source
        self.offset = offset
        self.size = size
        self.position = 0

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            target = offset
        elif whence == 1:
            target = self.position + offset
        elif whence == 2:
            target = self.size + offset
        else:
            raise ValueError("invalid seek mode")
        if target < 0:
            raise ValueError("negative seek")
        self.position = target
        return target

    def tell(self) -> int:
        return self.position

    def read(self, count: int = -1) -> bytes:
        if self.position >= self.size:
            return b""
        remaining = self.size - self.position
        count = remaining if count < 0 else min(count, remaining)
        self.source.seek(self.offset + self.position)
        data = self.source.read(count)
        self.position += len(data)
        return data
