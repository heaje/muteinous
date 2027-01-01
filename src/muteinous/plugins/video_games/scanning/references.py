"""Resolve cross-container sound references against successfully listed audio."""

from collections.abc import Callable, Iterable, Mapping
from pathlib import PurePosixPath

from muteinous.core.scan import ScanFailure, ScanFailureKind
from muteinous.infrastructure.sources.paths import ScanCancelled
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import SoundReference


def resolve_references(
    candidates: Iterable[SourceAssetId],
    locations: Mapping[SourceAssetId, Iterable[tuple[str, tuple[int, int]]]],
    references: Mapping[SourceAssetId, Iterable[SoundReference]],
    cancelled: Callable[[], bool] = lambda: False,
    banks: Iterable[str] = (),
) -> dict[SourceAssetId, ScanFailure]:
    """Report references not established by every matching candidate package."""
    candidate_list = tuple(candidates)
    owners = {
        reference.owner.casefold()
        for values in references.values()
        for reference in values
        if reference.owner
    }
    owner_packages: dict[str, dict[str, list[SourceAssetId]]] = {
        owner: {} for owner in owners
    }
    for asset in candidate_list:
        stem = PurePosixPath(str(asset)).stem.casefold()
        possible_owners = {stem}
        possible_owners.update(
            stem[:index] for index, char in enumerate(stem) if char == "_"
        )
        for owner in possible_owners & owners:
            owner_packages[owner].setdefault(stem, []).append(asset)

    data_index: dict[tuple[str, int, int], set[SourceAssetId]] = {}
    bank_index = {path.casefold() for path in banks}
    for asset, sounds in locations.items():
        for path, (size, offset) in sounds:
            key = (path.casefold(), size, offset)
            data_index.setdefault(key, set()).add(asset)

    failures: dict[SourceAssetId, ScanFailure] = {}
    for asset, refs in references.items():
        unmet = 0
        for reference in refs:
            if cancelled():
                raise ScanCancelled("Scan cancelled")
            owner = reference.owner.casefold()
            if reference.banks:
                if not any(path.casefold() in bank_index for path in reference.banks):
                    unmet += 1
                continue
            if not owner:
                unmet += 1
                continue
            matching = owner_packages.get(owner, {})
            target = (
                reference.path.casefold(),
                reference.size,
                reference.offset,
            )
            if not matching or not any(
                all(package in data_index.get(target, set()) for package in same_stem)
                for same_stem in matching.values()
            ):
                unmet += 1
        if unmet:
            failures[SourceAssetId(f"{asset}::")] = ScanFailure(
                ScanFailureKind.UNSUPPORTED,
                f"{unmet} sounds keep their audio data in another file that was not listed and were not read",
            )
    return failures
