"""Typed outcomes from installation safety checks."""

from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum


class BlockKind(StrEnum):
    UNSUPPORTED_SYSTEM = "UNSUPPORTED_SYSTEM"
    UNSUPPORTED_DRIVE = "UNSUPPORTED_DRIVE"
    GAME_RUNNING = "GAME_RUNNING"
    RUNNING_UNKNOWN = "RUNNING_UNKNOWN"
    GAME_UPDATED = "GAME_UPDATED"
    FOLDER_UNREADABLE = "FOLDER_UNREADABLE"
    ADMINISTRATOR_RIGHTS = "ADMINISTRATOR_RIGHTS"
    FILE_READ_ONLY = "FILE_READ_ONLY"
    FILE_IN_USE = "FILE_IN_USE"
    ACCESS_UNKNOWN = "ACCESS_UNKNOWN"


class ConfirmationKind(StrEnum):
    ANTI_CHEAT = "ANTI_CHEAT"
    UNPROVEN_LOADING = "UNPROVEN_LOADING"


class WarningKind(StrEnum):
    GAME_UPDATED_SINCE_INSTALL = "GAME_UPDATED_SINCE_INSTALL"


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    message: str
    items: tuple[str, ...] = ()


@dataclass(frozen=True)
class Confirmation:
    kind: ConfirmationKind
    message: str
    items: tuple[str, ...] = ()


@dataclass(frozen=True)
class GuardWarning:
    kind: WarningKind
    message: str
    items: tuple[str, ...] = ()


@dataclass(frozen=True)
class GuardReport:
    blocks: tuple[Block, ...] = ()
    confirmations: tuple[Confirmation, ...] = ()
    warnings: tuple[GuardWarning, ...] = ()

    def missing(
        self, confirmed: Collection[ConfirmationKind]
    ) -> tuple[Confirmation, ...]:
        return tuple(item for item in self.confirmations if item.kind not in confirmed)
