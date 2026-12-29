"""Audio entries in Infinity Engine BIFF archives."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from typing import BinaryIO

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.plugins.video_games.formats.audio.archive_claims import claim
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.containers.bif import read_bif
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    ReadCancelled,
    UnsupportedFormat,
)


def bif_format(
    inner: Sequence[AudioFormat], limits: AudioLimits = DEFAULT_LIMITS
) -> AudioFormat:
    formats = tuple(fmt for fmt in inner if fmt.sounds is None)
    max_head = max((fmt.head_size for fmt in formats), default=0)

    def listing(
        stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
    ) -> SoundListing:
        entries = read_bif(stream, size, cancelled=cancelled)
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        total = 0
        for entry in entries:
            if cancelled is not None and cancelled():
                raise ReadCancelled("BIF read cancelled")
            stream.seek(entry.offset)
            head = stream.read(min(entry.size, max_head))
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
            sounds.append(Sound(str(entry.index), entry.offset, entry.size))
        return SoundListing(tuple(sounds), tuple(problems))

    @contextmanager
    def open_sound(
        source: BinaryIO, sound: Sound, *, cancelled: Callable[[], bool] | None = None
    ) -> Iterator[AudioReader]:
        source.seek(0)
        head = source.read(max_head)
        fmt = claim(formats, "", head)
        if fmt is None or fmt.sounds is not None:
            raise UnsupportedFormat("BIF entry no longer identifies supported audio")
        source.seek(0)
        try:
            reader = fmt.open(source, sound.size, cancelled=cancelled)
        except DecoderUnavailable as error:
            raise UnsupportedFormat(str(error)) from error
        with closing(reader):
            yield reader

    def unsupported(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("BIF sounds must be opened individually")

    return AudioFormat(
        "bif",
        frozenset({".bif"}),
        8,
        lambda head: head.startswith((b"BIFFV1  ", b"BIF V1.0", b"BIFCV1.0")),
        unsupported,
        sounds=listing,
        open_sound=open_sound,
    )
