"""Bounded Wwise container indexing and media-slice access."""

from __future__ import annotations

from collections.abc import Callable
from typing import BinaryIO

from blake3 import blake3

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


class VerifiedSlice:
    """Expose a sound slice only after verifying its covering file blocks."""

    def __init__(
        self,
        source: BinaryIO,
        offset: int,
        size: int,
        block_digests: tuple[tuple[int, str], ...],
        *,
        block_size: int = 64 * 1024,
    ) -> None:
        self.source = source
        self.offset = offset
        self.size = size
        self.block_digests = block_digests
        self.block_size = block_size
        self.position = 0
        self.cached_index: int | None = None
        self.cached_data = b""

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

    def _verified_block(self, index: int) -> bytes:
        if index == self.cached_index:
            return self.cached_data
        if index >= len(self.block_digests):
            raise VerifiedBlockMismatch("Source block is missing")
        expected_length, expected_digest = self.block_digests[index]
        self.source.seek(index * self.block_size)
        data = self.source.read(expected_length)
        if (
            len(data) != expected_length
            or blake3(data, max_threads=1).hexdigest() != expected_digest
        ):
            raise VerifiedBlockMismatch("Source block changed after verification")
        self.cached_index = index
        self.cached_data = data
        return data

    def read(self, count: int = -1) -> bytes:
        if self.position >= self.size:
            return b""
        remaining = self.size - self.position
        wanted = remaining if count < 0 else min(count, remaining)
        result: list[bytes] = []
        while wanted:
            absolute = self.offset + self.position
            block_index = absolute // self.block_size
            in_block = absolute % self.block_size
            block = self._verified_block(block_index)
            amount = min(wanted, len(block) - in_block)
            if amount <= 0:
                raise VerifiedBlockMismatch("Sound extends beyond verified blocks")
            result.append(block[in_block : in_block + amount])
            self.position += amount
            wanted -= amount
        return b"".join(result)


class VerifiedBlockMismatch(RuntimeError):
    """A source block differs from the block verified for this speech job."""
