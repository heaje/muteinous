"""Preserve-container writer for censored XACT wave-bank entries."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO, cast

from muteinous.infrastructure.sources.fingerprints import (
    FingerprintCancelled,
    SourceHasher,
    fingerprint_file,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.adpcm_wav_writer import (
    write_censored_adpcm_wav,
)
from muteinous.plugins.video_games.formats.audio.base import SoundListing
from muteinous.plugins.video_games.formats.audio.wav_writer import write_censored_wav
from muteinous.plugins.video_games.formats.audio.xwb import (
    XWB_FORMAT,
    EntryPatch,
    wave_header,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_WINDOW = 64 * 1024


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("XWB writing cancelled")


def _fingerprint(path: Path, cancelled: Callable[[], bool] | None) -> SourceFingerprint:
    try:
        return fingerprint_file(path, cancelled=cancelled)
    except FingerprintCancelled as error:
        raise ReadCancelled("XWB writing cancelled") from error


def _copy(
    source: BinaryIO,
    output: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    source.seek(start)
    while start < end:
        _check(cancelled)
        block = source.read(min(_WINDOW, end - start))
        if not block:
            raise MalformedFormat("Source ended during XWB copy")
        output.write(block)
        start += len(block)


def _splice(
    wave: Path,
    output: BinaryIO,
    header_size: int,
    size: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    with wave.open("rb") as source:
        source.seek(header_size)
        remaining = size
        while remaining:
            _check(cancelled)
            block = source.read(min(_WINDOW, remaining))
            if not block:
                raise MalformedFormat("Censored XWB entry is incomplete")
            output.write(block)
            remaining -= len(block)


def _listing(
    stream: BinaryIO, size: int, cancelled: Callable[[], bool] | None
) -> SoundListing:
    listing = XWB_FORMAT.sounds
    assert listing is not None
    return listing(stream, size, cancelled=cancelled)


def _problems(listing: object) -> tuple[tuple[str, str], ...]:
    return tuple(
        (problem.key, str(problem.error))
        for problem in listing.problems  # type: ignore[attr-defined]
    )


def _verify_staged(
    original: Path,
    staged: Path,
    patches: Sequence[EntryPatch],
    waves: Sequence[tuple[Path, int]],
    size: int,
    cancelled: Callable[[], bool] | None,
) -> SourceFingerprint:
    with (
        open_stable_source(original) as (before, original_size),
        staged.open("rb") as after,
    ):
        if original_size != size or staged.stat().st_size != size:
            raise MalformedFormat("Staged XWB file failed preservation checks")
        position = 0
        for patch, (wave, header_size) in zip(patches, waves, strict=True):
            _verify_equal(before, after, position, patch.offset, cancelled)
            after.seek(patch.offset)
            with wave.open("rb") as expected:
                expected.seek(header_size)
                remaining = patch.size
                while remaining:
                    _check(cancelled)
                    amount = min(_WINDOW, remaining)
                    left, right = after.read(amount), expected.read(amount)
                    if len(left) != amount or left != right:
                        raise MalformedFormat(
                            "Staged XWB entry failed preservation checks"
                        )
                    remaining -= amount
            position = patch.offset + patch.size
        _verify_equal(before, after, position, size, cancelled)
        original_listing = _listing(before, size, cancelled)
        staged_listing = _listing(after, size, cancelled)
        if staged_listing.sounds != original_listing.sounds or _problems(
            staged_listing
        ) != _problems(original_listing):
            raise MalformedFormat("Staged XWB listing changed")
    return _fingerprint(staged, cancelled)


def _verify_equal(
    original: BinaryIO,
    staged: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    while start < end:
        _check(cancelled)
        amount = min(_WINDOW, end - start)
        original.seek(start)
        staged.seek(start)
        block = original.read(amount)
        if len(block) != amount or staged.read(amount) != block:
            raise MalformedFormat("Staged XWB file changed outside its entries")
        start += amount


def write_patched_bank(
    original: Path,
    staged: Path,
    patches: Sequence[EntryPatch],
    *,
    work: Path,
    fingerprint: SourceFingerprint,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    """Censor selected XWB entry bytes while preserving the bank structure."""
    normalized = sorted(patches, key=lambda patch: patch.offset)
    for previous, current in zip(normalized, normalized[1:]):
        if current.offset < previous.offset + previous.size:
            raise UnsupportedFormat("Overlapping XWB entry patches")

    temporary: list[Path] = []
    created = False
    try:
        with open_stable_source(original) as (source, size):
            hasher = SourceHasher()
            source.seek(0)
            while True:
                _check(cancelled)
                block = source.read(_WINDOW)
                if not block:
                    break
                hasher.update(block)
            if hasher.bytes_read != size or hasher.fingerprint() != fingerprint:
                raise StaleSourceEvidenceError("XWB source fingerprint changed")

            listing = _listing(source, size, cancelled)
            by_key = {sound.key: sound for sound in listing.sounds}
            for patch in normalized:
                listed = by_key.get(patch.sound.key)
                if (
                    listed != patch.sound
                    or patch.offset != patch.sound.offset
                    or patch.size != patch.sound.size
                    or patch.offset < 0
                    or patch.size < 0
                    or patch.offset + patch.size > size
                ):
                    raise StaleSourceEvidenceError("XWB entry evidence changed")

            waves: list[tuple[Path, int]] = []
            for patch in normalized:
                _check(cancelled)
                header = wave_header(patch.sound)
                with NamedTemporaryFile(dir=work, suffix=".wav", delete=False) as temp:
                    source_wave = Path(temp.name)
                    temporary.append(source_wave)
                    temp.write(header)
                    _copy(
                        source,
                        cast(BinaryIO, temp.file),
                        patch.offset,
                        patch.offset + patch.size,
                        cancelled,
                    )
                source_fingerprint = _fingerprint(source_wave, cancelled)
                censored = work / f"{source_wave.stem}.censored.wav"
                temporary.append(censored)
                if patch.sound.codec == "ms-adpcm":
                    write_censored_adpcm_wav(
                        source_wave,
                        censored,
                        patch.instruction,
                        fingerprint=source_fingerprint,
                        pcm=patch.pcm,
                        cancelled=cancelled,
                    )
                elif patch.sound.codec in ("pcm-u8", "pcm-s16le"):
                    write_censored_wav(
                        source_wave,
                        censored,
                        patch.instruction,
                        fingerprint=source_fingerprint,
                        pcm=patch.pcm,
                        cancelled=cancelled,
                    )
                else:
                    raise UnsupportedFormat(
                        f"Unsupported XWB codec {patch.sound.codec}"
                    )
                with censored.open("rb") as result:
                    if (
                        censored.stat().st_size != len(header) + patch.size
                        or result.read(len(header)) != header
                    ):
                        raise MalformedFormat("Censored XWB WAV changed its header")
                source_wave.unlink()
                waves.append((censored, len(header)))

            with staged.open("xb") as output:
                created = True
                position = 0
                for patch, (wave, header_size) in zip(normalized, waves, strict=True):
                    _check(cancelled)
                    _copy(source, output, position, patch.offset, cancelled)
                    _splice(wave, output, header_size, patch.size, cancelled)
                    position = patch.offset + patch.size
                _copy(source, output, position, size, cancelled)
        return _verify_staged(original, staged, normalized, waves, size, cancelled)
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(f"Could not remove staged XWB file: {cleanup_error}")
        raise
    finally:
        for path in temporary:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
