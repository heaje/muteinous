"""Bounded Wwise container indexing and media-slice access."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO, cast

from blake3 import blake3

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    UnstableSourceError,
)
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.models.source import SourceFingerprint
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
    ReadCancelled,
    UnsupportedFormat,
)

CONTAINER_BLOCK_SIZE = 64 * 1024


@dataclass(frozen=True, slots=True)
class ContainerEvidence:
    fingerprint: SourceFingerprint
    block_digests: tuple[bytes, ...]


def verified_sound_view(
    source: BinaryIO,
    source_size: int,
    sound: Sound,
    source_digests: tuple[bytes, ...],
    *,
    volume: tuple[BinaryIO, int, tuple[bytes, ...]] | None = None,
) -> BinaryIO:
    """Build a verified view over a container sound or its declared extents."""
    if not sound.extents:
        if sound.offset + sound.size > source_size:
            raise MalformedFormat("Sound exceeds source size")
        return cast(
            BinaryIO,
            VerifiedSlice(
                source, sound.offset, sound.size, source_digests, source_size
            ),
        )
    slices: list[VerifiedSlice] = []
    for extent in sound.extents:
        if extent.volume is None:
            extent_source, extent_size, digests = (
                source,
                source_size,
                source_digests,
            )
        else:
            if volume is None:
                raise MalformedFormat("Sound volume evidence is missing")
            extent_source, extent_size, digests = volume
        if extent.offset + extent.size > extent_size:
            raise MalformedFormat("Sound extent exceeds source size")
        slices.append(
            VerifiedSlice(
                extent_source, extent.offset, extent.size, digests, extent_size
            )
        )
    return ConcatenatedVerifiedSlice(tuple(slices))  # type: ignore[return-value]


def staged_sound_data(
    fmt: AudioFormat,
    source: BinaryIO,
    size: int,
    sound: Sound,
    digests: tuple[bytes, ...],
) -> BinaryIO:
    """Return a staged sound view while retaining source block verification."""
    whole = cast(BinaryIO, VerifiedSlice(source, 0, size, digests, size))
    if fmt.sound_data is not None:
        return fmt.sound_data(whole, sound)
    return cast(
        BinaryIO, VerifiedSlice(source, sound.offset, sound.size, digests, size)
    )


def fingerprint_container(
    source: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool],
    progress: Callable[[int], None] | None = None,
) -> ContainerEvidence:
    """Fingerprint a container and retain fixed-size block digests in one pass."""
    hasher = SourceHasher()
    block_digests: list[bytes] = []
    source.seek(0)
    while hasher.bytes_read < size:
        if cancelled():
            raise ReadCancelled("Container fingerprinting cancelled")
        expected_length = min(CONTAINER_BLOCK_SIZE, size - hasher.bytes_read)
        pieces: list[bytes] = []
        remaining = expected_length
        while remaining:
            piece = source.read(remaining)
            if not piece:
                raise UnstableSourceError("Incomplete source fingerprint")
            pieces.append(piece)
            remaining -= len(piece)
        block = b"".join(pieces)
        hasher.update(block)
        block_digests.append(blake3(block, max_threads=1).digest())
        if progress is not None:
            progress(hasher.bytes_read)
    if hasher.bytes_read != size:
        raise UnstableSourceError("Incomplete source fingerprint")
    if cancelled():
        raise ReadCancelled("Container fingerprinting cancelled")
    return ContainerEvidence(hasher.fingerprint(), tuple(block_digests))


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


def _minimum_listed_sound(
    listing: Callable[..., SoundListing],
    stream: BinaryIO,
    size: int,
    *,
    max_bytes: int,
    cancelled: Callable[[], bool] | None = None,
) -> int:
    result = listing(stream, size, cancelled=cancelled)
    try:
        return max(
            (
                sound.size
                for sound in result.sounds
                if 0 <= sound.offset <= size
                and 0 <= sound.size <= max_bytes
                and sound.size <= size - sound.offset
            ),
            default=0,
        )
    finally:
        if result.release is not None:
            result.release()


def bank_format(
    decoder: Callable[[], VgmstreamDecoder] | None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    def matches(head: bytes) -> bool:
        return head.startswith(b"BKHD")

    return AudioFormat(
        "bnk",
        frozenset({".bnk"}),
        4,
        matches,
        lambda stream, size, **kwargs: WEMReader(
            stream, size, decoder=decoder, max_bytes=limits.max_sound_bytes, **kwargs
        ),
        "vgmstream-r2168",
        lambda stream, size, **kwargs: list_bank(stream, 0, size, **kwargs),
        minimum_temporary=lambda stream, size, **kwargs: _minimum_listed_sound(
            lambda source, length, **options: list_bank(source, 0, length, **options),
            stream,
            size,
            max_bytes=limits.max_sound_bytes,
            cancelled=kwargs.get("cancelled"),
        ),
    )


def package_format(
    decoder: Callable[[], VgmstreamDecoder] | None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    return AudioFormat(
        "pck",
        frozenset({".pck"}),
        4,
        lambda head: head.startswith(b"AKPK"),
        lambda stream, size, **kwargs: WEMReader(
            stream, size, decoder=decoder, max_bytes=limits.max_sound_bytes, **kwargs
        ),
        "vgmstream-r2168",
        list_package,
        minimum_temporary=lambda stream, size, **kwargs: _minimum_listed_sound(
            list_package,
            stream,
            size,
            max_bytes=limits.max_sound_bytes,
            cancelled=kwargs.get("cancelled"),
        ),
    )


class VerifiedSlice:
    """Expose a sound slice only after verifying its covering file blocks."""

    def __init__(
        self,
        source: BinaryIO,
        offset: int,
        size: int,
        block_digests: tuple[bytes, ...],
        source_size: int,
    ) -> None:
        self.source = source
        self.offset = offset
        self.size = size
        self.block_digests = block_digests
        self.source_size = source_size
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
        expected_length = min(
            CONTAINER_BLOCK_SIZE, self.source_size - index * CONTAINER_BLOCK_SIZE
        )
        expected_digest = self.block_digests[index]
        self.source.seek(index * CONTAINER_BLOCK_SIZE)
        data = self.source.read(expected_length)
        if (
            len(data) != expected_length
            or blake3(data, max_threads=1).digest() != expected_digest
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
            available = self.source_size - absolute
            if available <= 0:
                break
            wanted = min(wanted, available)
            block_index = absolute // CONTAINER_BLOCK_SIZE
            in_block = absolute % CONTAINER_BLOCK_SIZE
            block = self._verified_block(block_index)
            amount = min(wanted, len(block) - in_block)
            result.append(block[in_block : in_block + amount])
            self.position += amount
            wanted -= amount
        return b"".join(result)


class VerifiedBlockMismatch(RuntimeError):
    """A source block differs from verified evidence during scan or speech."""


class ConcatenatedVerifiedSlice:
    """A seekable concatenation of independently verified file extents."""

    def __init__(self, slices: tuple[VerifiedSlice, ...]) -> None:
        self.slices = slices
        self.size = sum(item.size for item in slices)
        self.position = 0

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = 0) -> int:
        target = (
            offset
            if whence == 0
            else self.position + offset
            if whence == 1
            else self.size + offset
        )
        if target < 0:
            raise ValueError("negative seek")
        self.position = target
        return target

    def read(self, count: int = -1) -> bytes:
        remaining = self.size - self.position
        wanted = remaining if count < 0 else min(count, remaining)
        parts: list[bytes] = []
        base = 0
        for item in self.slices:
            if wanted <= 0:
                break
            if self.position >= base + item.size:
                base += item.size
                continue
            local = max(0, self.position - base)
            item.seek(local)
            part = item.read(wanted)
            parts.append(part)
            amount = len(part)
            self.position += amount
            wanted -= amount
            base += item.size
            if amount == 0:
                break
        return b"".join(parts)

    def seekable(self) -> bool:
        return True
