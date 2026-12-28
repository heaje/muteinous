"""Shared policy for temporary storage used by scan and speech work."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from muteinous.infrastructure.storage._filesystem import InsufficientSpace, StorageError
from muteinous.infrastructure.storage.space import (
    SpaceAssessment,
    SpaceRequirement,
    preflight,
    translate_write_error,
)

_MIB = 1024**2
_GIB = 1024**3


class TemporarySpaceShortfall(OSError):
    """A known temporary write is larger than the currently available space."""


def format_bytes(size: int) -> str:
    """Format byte counts using human-scale binary units."""
    if size >= _GIB:
        return f"{size / _GIB:.1f} GiB"
    if size >= _MIB:
        return f"{size / _MIB:.1f} MiB"
    if size >= 1024:
        return f"{size / 1024:.1f} KiB"
    return f"{size} bytes"


def _temporary_space_assessment(size: int | None) -> SpaceAssessment:
    directory = Path(tempfile.gettempdir()).resolve()
    try:
        (assessment,) = preflight([SpaceRequirement(directory, 0, size)])
    except StorageError as error:
        raise StorageError("Cannot establish available temporary disk space") from error
    return assessment


def temporary_space_shortfall(size: int) -> int | None:
    """Return available bytes when a nonbinding estimate exceeds free space."""
    try:
        assessment = _temporary_space_assessment(size)
    except StorageError:
        return None
    return assessment.available if size > assessment.available else None


def require_temporary_space(size: int) -> None:
    """Decline a known temporary write that cannot fit right now."""
    assessment = _temporary_space_assessment(size)
    if assessment.available < size:
        raise TemporarySpaceShortfall(
            "Not enough temporary disk space: "
            f"{format_bytes(assessment.available)} free, "
            f"{format_bytes(size)} needed"
        )


@contextmanager
def temporary_writes() -> Iterator[None]:
    """Translate disk-full write failures without obscuring other I/O errors."""
    try:
        yield
    except OSError as error:
        translate_write_error(error)


def raise_if_temporary_space_exhausted() -> None:
    """Recognize a decoder failure likely caused by exhausted temp storage."""
    assessment = _temporary_space_assessment(None)
    if assessment.available < _MIB:
        raise InsufficientSpace("Storage ran out of space; affected work stopped")
