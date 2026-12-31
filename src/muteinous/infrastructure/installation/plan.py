"""Declarative installation plans and validation before filesystem work."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.core.filtering.settings import AudioSettings
from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.paths import validate_destinations
from muteinous.infrastructure.installation.scope import InstallScope, validate_scope
from muteinous.infrastructure.installation.survey import GameStamp
from muteinous.models.source import SourceFingerprint


@dataclass(frozen=True)
class ReplaceFile:
    destination: str
    staged: Path
    staged_fingerprint: SourceFingerprint
    original_fingerprint: SourceFingerprint


@dataclass(frozen=True)
class AddFile:
    destination: str
    staged: Path
    staged_fingerprint: SourceFingerprint


@dataclass(frozen=True)
class InstallPlan:
    basis: EditBasis
    audio: AudioSettings
    operations: tuple[ReplaceFile | AddFile, ...]
    experimental: bool
    scanned: GameStamp
    scope: InstallScope


def _fingerprint(value: object) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"blake3:[0-9a-f]{64}", value) is not None
    )


def _basis_fingerprint(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def validate_plan(plan: InstallPlan) -> None:
    """Perform the pure checks required before resolving any filesystem path."""
    if not isinstance(plan, InstallPlan):
        raise InstallationError("Invalid installation plan.")
    if not isinstance(plan.scanned, GameStamp):
        raise InstallationError("Installation plan has no valid game stamp.")
    if not validate_scope(plan.scope):
        raise InstallationError("Installation plan has no valid install scope.")
    if not plan.operations:
        raise InstallationError("Installation plan has no operations.")
    if not isinstance(plan.basis, EditBasis) or plan.basis.edits is None:
        raise InstallationError("Installation plan has no complete edit basis.")
    if not _basis_fingerprint(plan.basis.audio_settings):
        raise InstallationError(
            "Installation plan has no valid audio-settings fingerprint."
        )
    if not isinstance(plan.basis.content_id, str) or not plan.basis.content_id:
        raise InstallationError("Installation plan has no content ID.")
    if not all(
        _basis_fingerprint(value)
        for value in (
            plan.basis.language_rules,
            plan.basis.language_outcome,
            plan.basis.edits,
        )
    ):
        raise InstallationError("Installation plan contains an invalid edit basis.")
    if not all(_fingerprint(value) for value in plan.basis.sources.values()):
        raise InstallationError(
            "Installation plan contains an invalid source fingerprint."
        )

    for operation in plan.operations:
        if not isinstance(operation, (ReplaceFile, AddFile)):
            raise InstallationError("Installation plan contains an unknown operation.")
        if not _fingerprint(operation.staged_fingerprint):
            raise InstallationError(
                f"Invalid staged fingerprint for {operation.destination!r}."
            )
        if isinstance(operation, ReplaceFile):
            if not _fingerprint(operation.original_fingerprint):
                raise InstallationError(
                    f"Invalid original fingerprint for {operation.destination!r}."
                )
            if operation.staged_fingerprint == operation.original_fingerprint:
                raise InstallationError(
                    f"Replacement is unchanged from the original: {operation.destination}"
                )
    validate_destinations(tuple(operation.destination for operation in plan.operations))
