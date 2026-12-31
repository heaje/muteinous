"""Audio entries in Infinity Engine BIFF archives."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from typing import BinaryIO

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.plugins.video_games.formats.audio.archive_claims import claim
from muteinous.plugins.video_games.formats.audio.base import (
    ARCHIVE_MINIMUM_ENTRY_BYTES,
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.embedded import bounded_slice
from muteinous.plugins.video_games.formats.containers.bif import BIFEntry, read_bif
from muteinous.plugins.video_games.formats.containers.bif_compressed import (
    COMPRESSED_SIGNATURES,
    DecompressedBIF,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    ReadCancelled,
    UnsupportedFormat,
)


@dataclass(frozen=True, slots=True)
class CompressedBIFSound(Sound):
    plain_offset: int = field(kw_only=True)
    plain_size: int = field(kw_only=True)
    archive: DecompressedBIF = field(kw_only=True, compare=False)


def bif_format(
    inner: Sequence[AudioFormat], limits: AudioLimits = DEFAULT_LIMITS
) -> AudioFormat:
    formats = tuple(fmt for fmt in inner if fmt.sounds is None)
    max_head = max((fmt.head_size for fmt in formats), default=0)

    def listing(
        stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
    ) -> SoundListing:
        stream.seek(0)
        signature = stream.read(8)
        if signature in COMPRESSED_SIGNATURES:
            archive = DecompressedBIF(stream, size, limits.max_bank_bytes, cancelled)
            try:
                archive.finish()
                entries = read_bif(archive.view(), archive.size, cancelled=cancelled)
                return _listing(size, entries, archive.view(), archive, cancelled)
            except BaseException:
                archive.close()
                raise
        entries = read_bif(stream, size, cancelled=cancelled)
        return _listing(size, entries, stream, None, cancelled)

    def _listing(
        source_size: int,
        entries: tuple[BIFEntry, ...],
        data: BinaryIO,
        archive: DecompressedBIF | None,
        cancelled: Callable[[], bool] | None,
    ) -> SoundListing:
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        total = 0
        for entry in entries:
            if cancelled is not None and cancelled():
                raise ReadCancelled("BIF read cancelled")
            data.seek(entry.offset)
            head = data.read(min(entry.size, max_head))
            fmt = claim(formats, "", head)
            if fmt is None:
                if entry.resource_type == 4:
                    problems.append(
                        SoundProblem(
                            str(entry.index),
                            UnsupportedFormat("Unclaimed WAV resource in BIF"),
                        )
                    )
                continue
            if entry.size > limits.max_sound_bytes:
                problems.append(
                    SoundProblem(
                        str(entry.index),
                        UnsupportedFormat(
                            f"BIF audio entry exceeds the {describe_limit(limits.max_sound_bytes)} limit"
                        ),
                    )
                )
                continue
            total += entry.size
            if total > limits.max_archive_audio_bytes:
                problems.append(
                    SoundProblem(
                        str(entry.index),
                        UnsupportedFormat(
                            f"BIF audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                        ),
                    )
                )
                continue
            if archive is None:
                sounds.append(Sound(str(entry.index), entry.offset, entry.size))
            else:
                sounds.append(
                    CompressedBIFSound(
                        str(entry.index),
                        0,
                        source_size,
                        plain_offset=entry.offset,
                        plain_size=entry.size,
                        archive=archive,
                    )
                )
        return SoundListing(
            tuple(sounds),
            tuple(problems),
            release=None if archive is None else archive.close,
        )

    @contextmanager
    def open_sound(
        source: BinaryIO, sound: Sound, *, cancelled: Callable[[], bool] | None = None
    ) -> Iterator[AudioReader]:
        if isinstance(sound, CompressedBIFSound):
            view = sound.archive.view()
            bounded = bounded_slice(
                view, sound.plain_offset, sound.plain_size, sound.archive.size
            )
            source = bounded
            reader_size = sound.plain_size
        else:
            reader_size = sound.size
        source.seek(0)
        head = source.read(max_head)
        fmt = claim(formats, "", head)
        if fmt is None or fmt.sounds is not None:
            raise UnsupportedFormat("BIF entry no longer identifies supported audio")
        source.seek(0)
        try:
            reader = fmt.open(source, reader_size, cancelled=cancelled)
        except DecoderUnavailable as error:
            raise UnsupportedFormat(str(error)) from error
        with closing(reader):
            yield reader

    def unsupported(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("BIF sounds must be opened individually")

    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: object = None,
    ) -> int:
        del volumes
        stream.seek(0)
        if stream.read(8) not in COMPRESSED_SIGNATURES:
            return 0
        archive = DecompressedBIF(stream, size, limits.max_bank_bytes, cancelled)
        try:
            return archive.size if archive.size > ARCHIVE_MINIMUM_ENTRY_BYTES else 0
        finally:
            archive.close()

    return AudioFormat(
        "bif",
        frozenset({".bif"}),
        8,
        lambda head: head.startswith((b"BIFFV1  ", b"BIF V1.0", b"BIFCV1.0")),
        unsupported,
        sounds=listing,
        open_sound=open_sound,
        minimum_temporary=minimum_temporary,
    )
