"""Errors raised by shared installation operations."""

from __future__ import annotations

from typing import Any

from muteinous.infrastructure.storage._filesystem import StorageError


class InstallationError(StorageError):
    """An installation operation cannot safely proceed."""


class InstallationBusy(InstallationError):
    """Another installation operation currently owns the installation lock."""


class RestoreBlocked(InstallationError):
    """Restore cannot proceed without risking an unexpected file."""

    def __init__(self, report: Any) -> None:
        super().__init__("Restore is blocked by changed or missing files.")
        self.report = report
