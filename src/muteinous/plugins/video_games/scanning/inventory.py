"""Safe installation inventory and source-path boundary checks for scans."""

import os
import stat
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from muteinous.core.scan import ScanFailure, ScanFailureKind
from muteinous.infrastructure.jobs.queue import JobContext, Progress, WorkCount
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    open_stable_source,
)


class ScanCancelled(RuntimeError):
    """The scan was cancelled; no result may be published."""


class CandidateKind(Protocol):
    @property
    def suffixes(self) -> frozenset[str]: ...

    @property
    def head_size(self) -> int: ...

    @property
    def matches_head(self) -> Callable[[bytes], bool]: ...


def _first_claim[K: CandidateKind](
    kinds: Sequence[K], claims: Callable[[K], bool]
) -> K | None:
    return next((kind for kind in kinds if claims(kind)), None)


def ordinary_path(path: Path, *, directory: bool) -> None:
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise OSError("Not an ordinary source path")


def source_path(root: Path, relative: Path, *, directory: bool = False) -> Path:
    if relative.is_absolute() or relative.anchor or not relative.parts:
        raise OSError("Asset path must be relative to the original root")
    if ".." in relative.parts or any("\x00" in part for part in relative.parts):
        raise OSError("Asset path traverses outside the original root")
    ordinary_path(root, directory=True)
    path = root
    for index, part in enumerate(relative.parts):
        if os.name == "nt" and os.path.isreserved(part):
            raise OSError("Reserved source path")
        path = path / part
        ordinary_path(path, directory=directory or index < len(relative.parts) - 1)
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (ValueError, RuntimeError) as error:
        raise OSError("Invalid original source path") from error
    return path


def enumerate_candidates[K: CandidateKind](
    root: Path,
    context: JobContext,
    failures: dict[str, ScanFailure],
    *,
    kinds: Sequence[K],
) -> list[tuple[Path, K]]:
    """Classify ordinary candidates by suffix or head across the given kinds.

    Earlier kinds win when more than one kind claims a file. Suffixes are
    casefolded by the caller.
    """
    pending = [Path()]
    selected: list[tuple[Path, K]] = []
    head_size = max((kind.head_size for kind in kinds), default=0)
    examined = 0
    last_report = time.monotonic()
    context.report(Progress(stage="Enumerating candidates", stage_count=WorkCount(0)))

    def check() -> None:
        if context.cancelled:
            raise ScanCancelled("Scan enumeration cancelled")

    def failed(relative: Path, error: OSError) -> None:
        kind = (
            ScanFailureKind.UNSTABLE
            if isinstance(error, UnstableSourceError)
            else ScanFailureKind.INACCESSIBLE
        )
        failures[relative.as_posix()] = ScanFailure(kind, str(error))

    while pending:
        check()
        directory = pending.pop()
        try:
            if directory.parts:
                path = source_path(root, directory, directory=True)
            else:
                ordinary_path(root, directory=True)
                path = root
            with os.scandir(path) as entries:
                for entry in entries:
                    check()
                    relative = directory / entry.name
                    examined += 1
                    now = time.monotonic()
                    if now - last_report >= 0.25:
                        context.report(
                            Progress(
                                stage="Enumerating candidates",
                                activity=relative.as_posix(),
                                stage_count=WorkCount(examined),
                            ),
                            meaningful=True,
                        )
                        last_report = now
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if getattr(info, "st_file_attributes", 0) & 0x400:
                            raise OSError("Reparse point is outside scan boundary")
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(relative)
                        elif stat.S_ISREG(info.st_mode):
                            suffix = relative.suffix.casefold()
                            matched = _first_claim(
                                kinds, lambda kind: suffix in kind.suffixes
                            )
                            if matched is not None:
                                selected.append((relative, matched))
                            elif kinds:
                                candidate = source_path(root, relative)
                                with open_stable_source(candidate) as (stream, _):
                                    head = stream.read(head_size)
                                source_path(root, relative)
                                matched = _first_claim(
                                    kinds, lambda kind: kind.matches_head(head)
                                )
                                if matched is not None:
                                    selected.append((relative, matched))
                        else:
                            raise OSError("Not an ordinary source path")
                    except OSError as error:
                        failed(relative, error)
        except OSError as error:
            failed(directory, error)
    check()
    context.report(
        Progress(
            stage="Enumerating candidates",
            stage_count=WorkCount(examined),
            overall_count=WorkCount(0, len(selected), reliable=not failures),
        ),
        meaningful=True,
    )
    # Use actual directory-entry spellings, never case-folded Path equality.
    return sorted(selected, key=lambda item: item[0].as_posix())
