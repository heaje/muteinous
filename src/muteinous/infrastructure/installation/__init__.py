"""Shared installation validation and persistence building blocks."""

from muteinous.infrastructure.installation.errors import (
    InstallationBusy,
    InstallationError,
    RestoreBlocked,
)
from muteinous.infrastructure.installation.files import copy_verified
from muteinous.infrastructure.installation.installer import (
    FileState,
    FileStatus,
    InstallationState,
    InstallationStatus,
    Installer,
    RestoreReport,
)
from muteinous.infrastructure.installation.manifest import (
    Manifest,
    ManifestFile,
    load_manifest,
    parse_manifest,
    serialize_manifest,
    write_manifest,
)
from muteinous.infrastructure.installation.paths import (
    Destination,
    validate_destination,
    validate_destinations,
    validate_root,
    walk_destination,
)
from muteinous.infrastructure.installation.plan import (
    AddFile,
    InstallPlan,
    ReplaceFile,
    validate_plan,
)

__all__ = [
    "AddFile",
    "Destination",
    "FileState",
    "FileStatus",
    "InstallationState",
    "InstallationStatus",
    "Installer",
    "InstallPlan",
    "InstallationBusy",
    "InstallationError",
    "Manifest",
    "ManifestFile",
    "ReplaceFile",
    "RestoreBlocked",
    "RestoreReport",
    "copy_verified",
    "load_manifest",
    "parse_manifest",
    "serialize_manifest",
    "validate_destination",
    "validate_destinations",
    "validate_plan",
    "validate_root",
    "walk_destination",
    "write_manifest",
]
