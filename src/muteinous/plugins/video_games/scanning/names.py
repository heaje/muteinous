"""Display-only resource names read from nearby KEY files."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from pathlib import Path

from muteinous.core.scan import ScanFailure, ScanFailureKind
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import ScanCancelled, source_path
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.containers.bif import read_bif
from muteinous.plugins.video_games.formats.containers.key import SIGNATURE, read_key
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


def read_resource_names(
    root: Path,
    segment_ids: Sequence[str],
    *,
    cancelled: Callable[[], bool],
) -> tuple[dict[str, str], dict[SourceAssetId, ScanFailure]]:
    bif_ids = [item for item in segment_ids if item.startswith("bif:")]
    if not bif_ids:
        return {}, {}
    listings: dict[Path, list[Path] | OSError] = {}
    parsed: dict[Path, dict[str, dict[int, tuple[str, int]]] | None] = {}
    failures: dict[SourceAssetId, ScanFailure] = {}
    result: dict[str, str] = {}

    def check() -> None:
        if cancelled():
            raise ScanCancelled("Scan cancelled")

    def folder_keys(folder: Path) -> list[Path]:
        if folder in listings:
            cached = listings[folder]
            return [] if isinstance(cached, OSError) else cached
        try:
            path = (
                root if not folder.parts else source_path(root, folder, directory=True)
            )
            with os.scandir(path) as entries:
                keys = [
                    folder / item.name
                    for item in entries
                    if item.name.casefold().endswith(".key")
                    and not item.is_dir(follow_symlinks=False)
                ]
            listings[folder] = keys
            return keys
        except OSError as error:
            listings[folder] = error
            failures[SourceAssetId(folder.as_posix())] = ScanFailure(
                ScanFailureKind.UNSTABLE
                if isinstance(error, UnstableSourceError)
                else ScanFailureKind.INACCESSIBLE,
                str(error),
            )
            return []

    def parsed_key(path: Path) -> dict[str, dict[int, tuple[str, int]]] | None:
        if path in parsed:
            return parsed[path]
        try:
            with open_stable_source(source_path(root, path)) as (stream, size):
                head = stream.read(8)
                if head != SIGNATURE:
                    parsed[path] = None
                    return None
                parsed[path] = read_key(stream, size, cancelled=cancelled)
                return parsed[path]
        except ReadCancelled as error:
            raise ScanCancelled("Scan cancelled") from error
        except MalformedFormat as error:
            failures[SourceAssetId(path.as_posix())] = ScanFailure(
                ScanFailureKind.MALFORMED, str(error)
            )
        except OSError as error:
            failures[SourceAssetId(path.as_posix())] = ScanFailure(
                ScanFailureKind.UNSTABLE
                if isinstance(error, UnstableSourceError)
                else ScanFailureKind.INACCESSIBLE,
                str(error),
            )
        parsed[path] = None
        return None

    grouped: dict[Path, list[tuple[str, int]]] = {}
    for segment_id in bif_ids:
        asset_path, index_text = segment_id[4:].rsplit("::", 1)
        relative = Path(asset_path)
        grouped.setdefault(relative, []).append((segment_id, int(index_text)))

    for relative, sounds in grouped.items():
        check()
        folder = relative.parent
        selected: dict[int, tuple[str, int]] | None = None
        current = folder
        while True:
            check()
            rel = relative.relative_to(current).as_posix().casefold()
            merged: dict[int, tuple[str, int]] = {}
            conflicts: set[int] = set()
            listed = False
            for key_path in sorted(folder_keys(current)):
                table = parsed_key(key_path)
                if table is None:
                    continue
                exact = table.get(rel)
                suffixes = [
                    (len(name), entries)
                    for name, entries in table.items()
                    if "/" in name and rel.endswith("/" + name)
                ]
                chosen = (
                    exact
                    if exact is not None
                    else (
                        max(suffixes, key=lambda item: item[0])[1] if suffixes else None
                    )
                )
                if chosen is not None:
                    listed = True
                    for index, value in chosen.items():
                        if index in merged and merged[index] != value:
                            conflicts.add(index)
                        else:
                            merged[index] = value
            if listed:
                for index in conflicts:
                    merged.pop(index, None)
                selected = merged
                break
            if not current.parts:
                break
            current = current.parent
        if not selected:
            continue
        try:
            with open_stable_source(source_path(root, relative)) as (stream, size):
                entries = {
                    entry.index: entry.resource_type
                    for entry in read_bif(stream, size, cancelled=cancelled)
                }
        except ReadCancelled as error:
            raise ScanCancelled("Scan cancelled") from error
        except OSError, MalformedFormat, UnsupportedFormat:
            continue
        for segment_id, file_index in sounds:
            named = selected.get(file_index)
            if named is not None and entries.get(file_index) == named[1]:
                result[segment_id] = named[0]
    return result, failures
