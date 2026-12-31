"""Shared installation validation and persistence building blocks."""

from muteinous.infrastructure.installation.errors import (
    ConfirmationRequired,
    InstallationBusy,
    InstallationError,
    InstallBlocked,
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
from muteinous.infrastructure.installation.results import (
    Block,
    BlockKind,
    Confirmation,
    ConfirmationKind,
    GuardReport,
    GuardWarning,
    WarningKind,
)
from muteinous.infrastructure.installation.scope import InstallScope
from muteinous.infrastructure.installation.survey import (
    GameStamp,
    StampedFile,
    deserialize_game_stamp,
    serialize_game_stamp,
    stamp_game,
    stamp_survey,
    survey_game,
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
    "InstallScope",
    "InstallationBusy",
    "InstallationError",
    "InstallBlocked",
    "ConfirmationRequired",
    "Block",
    "BlockKind",
    "Confirmation",
    "ConfirmationKind",
    "GuardReport",
    "GuardWarning",
    "WarningKind",
    "GameStamp",
    "StampedFile",
    "stamp_game",
    "stamp_survey",
    "serialize_game_stamp",
    "deserialize_game_stamp",
    "survey_game",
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
