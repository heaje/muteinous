"""Preparation helpers for Ogg Opus entries stored in P3A archives."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    fingerprint_file,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers.p3a import (
    P3ADirectory,
    P3AEntry,
    copy_entry,
    read_p3a,
)
from muteinous.plugins.video_games.formats.containers.p3a_writer import write_p3a
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from muteinous.plugins.video_games.p3a_mods import ModCheck, check_mod_route


def mod_checker(
    game: Path, app_root: Path
) -> Callable[[Mapping[str, tuple[str, str]]], ModCheck]:
    view: OriginalView | None = None
    view_attempted = False

    def managed(relative: str) -> bool:
        nonlocal view, view_attempted
        if view_attempted and view is None:
            return False
        try:
            if not view_attempted:
                view = OriginalView(game, app_root)
                view_attempted = True
            assert view is not None
            return view.is_added(Path(relative))
        except InstallationError, OSError:
            view = None
            view_attempted = True
            return False

    return lambda lines: check_mod_route(game, lines, managed=managed)


def p3a_parts(segment_id: str, native_encoding: str) -> tuple[str, str] | None:
    if not segment_id.startswith("p3a:") or native_encoding != "opus":
        return None
    parts = segment_id[4:].split("::")
    return (parts[0], parts[1]) if len(parts) == 2 else None


class P3ASources:
    def __init__(self) -> None:
        self._directories: dict[Path, P3ADirectory] = {}
        self._entries: dict[Path, dict[str, P3AEntry]] = {}
        self._fingerprints: dict[Path, SourceFingerprint] = {}

    def extract(
        self,
        path: Path,
        expected: SourceFingerprint,
        entry_name: str,
        destination: Path,
        cancelled: Callable[[], bool],
    ) -> SourceFingerprint:
        if path not in self._directories:
            if fingerprint_file(path) != expected:
                raise StaleSourceEvidenceError("P3A archive changed since scan")
            with open_stable_source(path) as (stream, size):
                directory = read_p3a(stream, size, cancelled=cancelled)
            self._directories[path] = directory
            self._entries[path] = {entry.name: entry for entry in directory.entries}
            self._fingerprints[path] = expected
        directory = self._directories[path]
        entry = self._entries[path].get(entry_name)
        if entry is None:
            raise StaleSourceEvidenceError("P3A entry is no longer available")
        hasher = SourceHasher()
        with open_stable_source(path) as (stream, _size):
            with destination.open("xb") as output:

                def write(data: bytes) -> None:
                    output.write(data)
                    hasher.update(data)

                copy_entry(
                    stream,
                    directory,
                    entry,
                    write,
                    max_compressed_bytes=max(
                        entry.compressed_size, entry.uncompressed_size
                    ),
                    cancelled=cancelled,
                )
        return hasher.fingerprint()

    def require_unchanged(self) -> None:
        for path, expected in self._fingerprints.items():
            if fingerprint_file(path) != expected:
                raise StaleSourceEvidenceError("P3A archive changed during preparation")


def build_mod(
    destination: Path,
    sounds: Sequence[tuple[str, Path, SourceFingerprint]],
    cancelled: Callable[[], bool],
) -> SourceFingerprint:
    write_p3a(
        destination, [(name, path) for name, path, _ in sounds], cancelled=cancelled
    )
    expected = {name: fingerprint for name, _path, fingerprint in sounds}
    with open_stable_source(destination) as (stream, size):
        directory = read_p3a(stream, size, cancelled=cancelled)
        if directory.problems or directory.version != 1200:
            raise MalformedFormat("Invalid staged P3A archive")
        if {entry.name for entry in directory.entries} != set(expected):
            raise MalformedFormat("Staged P3A entries differ from expected entries")
        for entry in directory.entries:
            hasher = SourceHasher()
            copy_entry(
                stream,
                directory,
                entry,
                hasher.update,
                max_compressed_bytes=entry.uncompressed_size,
                cancelled=cancelled,
            )
            if hasher.fingerprint() != expected[entry.name]:
                raise MalformedFormat("Staged P3A entry fingerprint differs")
    return fingerprint_file(destination)
