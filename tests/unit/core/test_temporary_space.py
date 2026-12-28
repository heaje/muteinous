from __future__ import annotations

import errno
import tempfile
from collections import namedtuple

import pytest

from muteinous.core.temporary_space import (
    TemporarySpaceShortfall,
    format_bytes,
    require_temporary_space,
    temporary_space_shortfall,
    temporary_writes,
)
from muteinous.infrastructure.storage._filesystem import InsufficientSpace, StorageError


def test_known_shortfall_has_human_message_without_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage(100, 90, 10),
    )

    with pytest.raises(
        TemporarySpaceShortfall, match="Not enough temporary disk space"
    ) as error:
        require_temporary_space(1024**3)

    assert "free" in str(error.value)
    assert "needed" in str(error.value)
    assert tempfile.gettempdir() not in str(error.value)
    assert format_bytes(300 * 1024**2) == "300.0 MiB"
    assert format_bytes(2048) == "2.0 KiB"
    assert format_bytes(12) == "12 bytes"


def test_write_translation_only_changes_disk_full_errors() -> None:
    with pytest.raises(InsufficientSpace, match="Storage ran out of space"):
        with temporary_writes():
            raise OSError(errno.ENOSPC, "full")

    ordinary = OSError(errno.EACCES, "denied")
    with pytest.raises(OSError) as error:
        with temporary_writes():
            raise ordinary
    assert error.value is ordinary


def test_sufficient_space_allows_known_write(monkeypatch: pytest.MonkeyPatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage(100, 0, 100),
    )

    require_temporary_space(50)


def test_failed_temporary_space_measurement_is_sanitized_and_advisory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(_path: object) -> object:
        raise OSError("measurement failed")

    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        unavailable,
    )
    assert temporary_space_shortfall(1024) is None
    with pytest.raises(
        StorageError, match="Cannot establish available temporary disk space"
    ) as error:
        require_temporary_space(1024)
    assert tempfile.gettempdir() not in str(error.value)
