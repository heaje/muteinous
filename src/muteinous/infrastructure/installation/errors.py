"""Errors raised by shared installation operations."""

from __future__ import annotations

from typing import Any

from muteinous.infrastructure.installation.results import GuardReport
from muteinous.infrastructure.storage._filesystem import StorageError


class InstallationError(StorageError):
    """An installation operation cannot safely proceed."""


class InstallationBusy(InstallationError):
    """Another installation operation currently owns the installation lock."""


class InstallBlocked(InstallationError):
    def __init__(self, report: GuardReport, recovery_needed: bool = False) -> None:
        self.report = report
        self.recovery_needed = recovery_needed
        super().__init__(" ".join(block.message for block in report.blocks))


class ConfirmationRequired(InstallationError):
    def __init__(self, report: GuardReport) -> None:
        self.report = report
        super().__init__(" ".join(item.message for item in report.confirmations))


class RestoreBlocked(InstallationError):
    """Restore cannot proceed without risking an unexpected file."""

    def __init__(self, report: Any) -> None:
        super().__init__("Restore is blocked by changed or missing files.")
        self.report = report
