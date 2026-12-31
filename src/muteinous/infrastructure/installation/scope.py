"""Non-content summary of the scope recorded for an installation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InstallScope:
    excluded: tuple[str, ...]
    lines_scanned: int
    lines_changed: int
    left_out_with_match: int
    left_out_blocked: tuple[tuple[str, int], ...]
    unverified_language: int
    left_by_language: int
    unreadable_files: int

    @property
    def partial(self) -> bool:
        return bool(self.excluded or self.left_by_language or self.unreadable_files)


def validate_scope(scope: object) -> bool:
    """Return whether a scope obeys the persisted metadata contract."""
    if not isinstance(scope, InstallScope):
        return False
    if (
        not isinstance(scope.excluded, tuple)
        or any(not isinstance(item, str) or not item for item in scope.excluded)
        or scope.excluded != tuple(sorted(set(scope.excluded)))
    ):
        return False
    counts = (
        scope.lines_scanned,
        scope.lines_changed,
        scope.left_out_with_match,
        scope.unverified_language,
        scope.left_by_language,
        scope.unreadable_files,
    )
    if any(type(count) is not int or count < 0 for count in counts):
        return False
    if not isinstance(scope.left_out_blocked, tuple) or any(
        not isinstance(item, tuple) or len(item) != 2 for item in scope.left_out_blocked
    ):
        return False
    if any(
        not isinstance(reason, str)
        or not reason
        or type(count) is not int
        or count <= 0
        for reason, count in scope.left_out_blocked
    ):
        return False
    return scope.left_out_blocked == tuple(
        sorted(set(scope.left_out_blocked), key=lambda item: item[0])
    )
