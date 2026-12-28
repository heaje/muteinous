"""Private temporary-directory helpers for decoder operations."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager

from muteinous.core.temporary_space import temporary_writes

_LOG = logging.getLogger(__name__)


def create_directory() -> tempfile.TemporaryDirectory[str]:
    with temporary_writes():
        return tempfile.TemporaryDirectory(prefix="muteinous-decoder-")


def remove_directory(directory: tempfile.TemporaryDirectory[str]) -> None:
    try:
        directory.cleanup()
    except OSError as error:
        _LOG.warning(
            "Could not remove temporary directory %s: %s", directory.name, error
        )


@contextmanager
def temporary_directory() -> Iterator[str]:
    directory = create_directory()
    try:
        yield directory.name
    finally:
        remove_directory(directory)
