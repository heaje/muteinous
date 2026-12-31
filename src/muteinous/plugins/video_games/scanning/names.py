"""Display-only resource names read from nearby KEY files."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from pathlib import Path

from muteinous.core.audio.limits import LIMIT_RANGES
from muteinous.core.scan import ScanFailure, ScanFailureKind
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import ScanCancelled
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.containers.bif import read_bif
from muteinous.plugins.video_games.formats.containers.bif_compressed import (
    bif_data_view,
)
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
    view: OriginalView | None = None,
) -> tuple[dict[str, str], dict[SourceAssetId, ScanFailure]]:
    view = view or OriginalView(root)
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
            path = root if not folder.parts else view.path(folder, directory=True)
            with os.scandir(path) as entries:
                keys = [
                    folder / item.name
                    for item in entries
                    if item.name.casefold().endswith(".key")
                    and not item.is_dir(follow_symlinks=False)
                    and not view.is_added(folder / item.name)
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
            path_to_read = view.path(path)
            with open_stable_source(path_to_read) as (stream, size):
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
                alternatives = [rel]
                if rel.endswith(".cbf"):
                    alternatives.append(rel[:-4] + ".bif")
                chosen = next(
                    (table[name] for name in alternatives if name in table), None
                )
                if chosen is None:
                    suffixes = [
                        (len(name), entries)
                        for name, entries in table.items()
                        if "/" in name
                        and any(
                            candidate.endswith("/" + name) for candidate in alternatives
                        )
                    ]
                    chosen = (
                        max(suffixes, key=lambda item: item[0])[1] if suffixes else None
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
            path_to_read = view.path(relative)
            with open_stable_source(path_to_read) as (stream, size):
                with bif_data_view(
                    stream,
                    size,
                    LIMIT_RANGES["max_bank_bytes"][1],
                    cancelled=cancelled,
                ) as (bif_stream, bif_size):
                    entries = {
                        entry.index: entry.resource_type
                        for entry in read_bif(bif_stream, bif_size, cancelled=cancelled)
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
