"""Preserve-container writer for inline UE3 Ogg sounds."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import BinaryIO

from muteinous.infrastructure.sources.fingerprints import (
    FingerprintCancelled,
    SourceHasher,
    fingerprint_file,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers.upk import read_package
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_BLOCK = 64 * 1024


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Unreal package writing cancelled")


def _fingerprint(path: Path, cancelled: Callable[[], bool] | None) -> SourceFingerprint:
    try:
        return fingerprint_file(path, cancelled=cancelled)
    except FingerprintCancelled as error:
        raise ReadCancelled("Unreal package writing cancelled") from error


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
        block = source.read(min(_BLOCK, end - start))
        if not block:
            raise MalformedFormat("Source ended during Unreal package copy")
        output.write(block)
        start += len(block)


def _splice(
    replacement: Path,
    output: BinaryIO,
    size: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    with replacement.open("rb") as source:
        remaining = size
        while remaining:
            _check(cancelled)
            block = source.read(min(_BLOCK, remaining))
            if not block:
                raise MalformedFormat("Unreal replacement sound is incomplete")
            output.write(block)
            remaining -= len(block)
        if source.read(1):
            raise MalformedFormat("Unreal replacement sound changed size")


def _equal(
    source: BinaryIO,
    staged: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    while start < end:
        _check(cancelled)
        amount = min(_BLOCK, end - start)
        source.seek(start)
        staged.seek(start)
        expected = source.read(amount)
        if len(expected) != amount or staged.read(amount) != expected:
            raise MalformedFormat("Staged Unreal package changed outside patches")
        start += amount


def _replacement_equal(
    staged: BinaryIO,
    replacement: Path,
    offset: int,
    size: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    staged.seek(offset)
    with replacement.open("rb") as expected:
        remaining = size
        while remaining:
            _check(cancelled)
            amount = min(_BLOCK, remaining)
            actual = staged.read(amount)
            block = expected.read(amount)
            if len(block) != amount or actual != block:
                raise MalformedFormat("Staged Unreal patch changed")
            remaining -= amount
        if expected.read(1):
            raise MalformedFormat("Staged Unreal replacement changed size")


def write_patched_package(
    source: Path,
    staged: Path,
    patches: Sequence[tuple[int, Path]],
    *,
    fingerprint: SourceFingerprint,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    ordered = sorted(patches, key=lambda item: item[0])
    created = False
    try:
        with open_stable_source(source) as (original, size):
            hasher = SourceHasher()
            original.seek(0)
            while True:
                _check(cancelled)
                block = original.read(_BLOCK)
                if not block:
                    break
                hasher.update(block)
            if hasher.bytes_read != size or hasher.fingerprint() != fingerprint:
                raise StaleSourceEvidenceError("Unreal package fingerprint changed")
            package = read_package(original, size, cancelled=cancelled)
            if package.chunks:
                raise UnsupportedFormat("Compressed Unreal packages cannot be patched")
            previous_end = 0
            for offset, replacement in ordered:
                replacement_size = replacement.stat().st_size
                if (
                    offset < previous_end
                    or offset < 0
                    or not replacement_size
                    or offset > size
                    or replacement_size > size - offset
                ):
                    raise UnsupportedFormat(
                        "Invalid or overlapping Unreal package patch"
                    )
                original.seek(offset)
                if original.read(4) != b"OggS":
                    raise UnsupportedFormat("Unreal package patch does not target Ogg")
                previous_end = offset + replacement_size
            with staged.open("xb") as output:
                created = True
                position = 0
                for offset, replacement in ordered:
                    replacement_size = replacement.stat().st_size
                    _copy(original, output, position, offset, cancelled)
                    _splice(replacement, output, replacement_size, cancelled)
                    position = offset + replacement_size
                _copy(original, output, position, size, cancelled)
        with (
            open_stable_source(source) as (before, source_size),
            staged.open("rb") as after,
        ):
            if source_size != size or staged.stat().st_size != size:
                raise MalformedFormat("Staged Unreal package size changed")
            position = 0
            for offset, replacement in ordered:
                replacement_size = replacement.stat().st_size
                _equal(before, after, position, offset, cancelled)
                _replacement_equal(
                    after, replacement, offset, replacement_size, cancelled
                )
                position = offset + replacement_size
            _equal(before, after, position, size, cancelled)
            read_package(after, size, cancelled=cancelled)
        return _fingerprint(staged, cancelled)
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(
                    f"Could not remove staged Unreal package: {cleanup_error}"
                )
        raise
