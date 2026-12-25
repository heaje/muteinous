"""Read-only audio discovery and decoding for ZIP archives."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import BinaryIO, cast

from muteinous.plugins.video_games.formats.audio.archive_claims import claim as _claim
from muteinous.plugins.video_games.formats.audio.archive_claims import nested_archive
from muteinous.plugins.video_games.formats.audio.archive_claims import suffix as _suffix
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.containers.zip_archive import (
    CHUNK_SIZE,
    ZipEntry,
    read_directory,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

MAX_ZIP_SOUND_BYTES = 512 * 1024 * 1024
MAX_ZIP_AUDIO_BYTES = 32 * 1024 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ZipSound(Sound):
    """A sound identity paired with its shared ZIP archive and directory record."""

    entry: ZipEntry = field(kw_only=True)


def _suffix_claims_audio_or_zip(name: str, suffixes: frozenset[str]) -> bool:
    suffix = _suffix(name)
    return suffix in {".zip", ".vpk"} or suffix in suffixes


def zip_format(inner: Sequence[AudioFormat]) -> AudioFormat:
    formats = tuple(inner)
    max_head = max((item.head_size for item in formats), default=0)
    inner_suffixes = frozenset(suffix for fmt in formats for suffix in fmt.suffixes)

    def listing(
        stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
    ) -> SoundListing:
        directory = read_directory(stream, size, cancelled=cancelled)
        sounds: list[ZipSound] = []
        problems: list[SoundProblem] = []
        total = 0
        unsupported_summary = False
        summary_count = 0

        def summary(error: Exception) -> None:
            nonlocal unsupported_summary, summary_count
            summary_count += 1
            unsupported_summary |= isinstance(error, UnsupportedFormat)

        def entry_problem(name: str, error: Exception) -> None:
            if _suffix_claims_audio_or_zip(name, inner_suffixes):
                problems.append(SoundProblem(name, error))
            else:
                summary(error)

        for problem in directory.problems:
            if _suffix_claims_audio_or_zip(problem.name, inner_suffixes):
                problems.append(SoundProblem(problem.name, problem.error))
            else:
                summary(problem.error)
        for entry in directory.entries:
            suffix = _suffix(entry.name)
            try:
                with entry.archive.open_entry(entry.info, stream, cancelled) as opened:
                    head = opened.read(max_head)
            except (MalformedFormat, UnsupportedFormat) as error:
                entry_problem(entry.name, error)
                continue
            if nested_archive(entry.name, head):
                nested_name = (
                    "VPK"
                    if suffix == ".vpk" or head.startswith(b"\x34\x12\xaa\x55")
                    else "ZIP"
                )
                problems.append(
                    SoundProblem(
                        entry.name,
                        UnsupportedFormat(
                            f"Nested {nested_name} archives are unsupported"
                        ),
                    )
                )
                continue
            fmt = _claim(formats, entry.name, head)
            if fmt is None:
                continue
            if fmt.sounds is not None:
                problems.append(
                    SoundProblem(
                        entry.name,
                        UnsupportedFormat(
                            "Nested audio containers are unsupported in ZIP archives"
                        ),
                    )
                )
                continue
            if entry.info.file_size > MAX_ZIP_SOUND_BYTES:
                problems.append(
                    SoundProblem(
                        entry.name,
                        UnsupportedFormat("ZIP audio entry exceeds the 512 MiB limit"),
                    )
                )
                continue
            total += entry.info.file_size
            if total > MAX_ZIP_AUDIO_BYTES:
                problems.append(
                    SoundProblem(
                        entry.name,
                        UnsupportedFormat("ZIP audio exceeds the 32 GiB limit"),
                    )
                )
                continue
            sounds.append(ZipSound(entry.name, 0, size, entry=entry))
        if summary_count:
            error_type = UnsupportedFormat if unsupported_summary else MalformedFormat
            problems.append(
                SoundProblem(
                    "",
                    error_type(
                        f"{summary_count} unclaimed ZIP entries had directory or read errors"
                    ),
                )
            )
        return SoundListing(tuple(sounds), tuple(problems))

    @contextmanager
    def open_sound(
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Iterator[AudioReader]:
        if not isinstance(sound, ZipSound):
            raise MalformedFormat("ZIP sound has no archive entry")
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as staged:
            staged_size = 0

            with sound.entry.archive.open_entry(
                sound.entry.info, source, cancelled
            ) as opened:
                while True:
                    if cancelled is not None and cancelled():
                        raise ReadCancelled("ZIP read cancelled")
                    block = opened.read(CHUNK_SIZE)
                    if not block:
                        break
                    staged.write(block)
                    staged_size += len(block)
            staged.seek(0)
            head = staged.read(max_head)
            fmt = _claim(formats, sound.entry.name, head)
            if fmt is None or fmt.sounds is not None:
                raise UnsupportedFormat(
                    "ZIP entry no longer identifies supported audio"
                )
            staged.seek(0)
            try:
                reader = fmt.open(
                    cast(BinaryIO, staged),
                    staged_size,
                    cancelled=cancelled,
                )
            except DecoderUnavailable as error:
                raise UnsupportedFormat(str(error)) from error
            yield reader

    def unsupported_open(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("ZIP sounds must be opened individually")

    return AudioFormat(
        "zip",
        frozenset({".zip"}),
        4,
        lambda head: head.startswith((b"PK\x03\x04", b"PK\x05\x06")),
        unsupported_open,
        sounds=listing,
        open_sound=open_sound,
    )
