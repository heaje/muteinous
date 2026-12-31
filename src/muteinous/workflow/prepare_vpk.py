"""Preparation helpers for sounds stored in Valve VPK archives."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.installation.plan import ReplaceFile
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers.vpk import volume_name
from muteinous.plugins.video_games.formats.containers.vpk_writer import write_vpk
from muteinous.plugins.video_games.vpk_mods import VPKRoute, check_vpk_routes


def vpk_parts(segment_id: str, encoding: str) -> tuple[str, str] | None:
    """Return the archive and entry for a supported direct VPK sound."""
    if not segment_id.startswith("vpk:"):
        return None
    parts = segment_id[4:].split("::")
    if len(parts) != 2:
        return None
    archive, entry = parts
    supported = (
        encoding.startswith("wav-pcm-")
        or encoding.startswith("wav-extensible-pcm-")
        or encoding in ("wav-ms-adpcm", "wav-ima-adpcm", "opus", "mp3", "vorbis")
    )
    if not supported or (encoding == "opus" and entry.casefold().endswith(".wem")):
        return None
    return archive, entry


def vpk_checker(
    game: Path, app_root: Path
) -> Callable[[Mapping[str, tuple[str, str]]], dict[str, VPKRoute]]:
    view: OriginalView | None = None
    attempted = False

    def managed(relative: str) -> bool:
        nonlocal view, attempted
        if attempted and view is None:
            return False
        try:
            if not attempted:
                view = OriginalView(game, app_root)
                attempted = True
            assert view is not None
            return view.is_added(Path(relative))
        except InstallationError, OSError:
            view = None
            attempted = True
            return False

    return lambda lines: check_vpk_routes(game, lines, managed=managed)


def volume_relative(archive: str, chunk: int) -> str:
    """Return the directory-relative path of one numbered VPK volume."""
    return Path(archive).with_name(volume_name(Path(archive).name, chunk)).as_posix()


def rewrite_vpk(
    archive: str,
    directory: Path,
    volumes: Mapping[int, Path],
    replacements: Mapping[str, Path],
    staging: Path,
    fingerprints: Mapping[int | None, SourceFingerprint],
    cancelled: Callable[[], bool],
) -> tuple[ReplaceFile, ...]:
    """Rewrite one VPK archive and describe all changed installation files."""
    staged_files = write_vpk(
        directory,
        volumes,
        replacements,
        staging,
        fingerprints=fingerprints,
        cancelled=cancelled,
    )
    operations = []
    for item in staged_files:
        destination = (
            archive if item.volume is None else volume_relative(archive, item.volume)
        )
        operations.append(
            ReplaceFile(
                destination,
                item.path,
                item.fingerprint,
                item.original_fingerprint,
            )
        )
    return tuple(operations)


def prepared_vpk_routes(
    lines: Sequence[tuple[str, str, str]],
    checker: Callable[[Mapping[str, tuple[str, str]]], Mapping[str, VPKRoute]],
) -> dict[str, tuple[tuple[str, str], VPKRoute]]:
    """Parse prepared VPK lines once and recheck their current routes."""
    parts_by_id = {
        sid: parts
        for sid, encoding, _destination in lines
        if (parts := vpk_parts(sid, encoding)) is not None
    }
    routes = checker(parts_by_id) if parts_by_id else {}
    return {sid: (parts, routes[sid]) for sid, parts in parts_by_id.items()}
