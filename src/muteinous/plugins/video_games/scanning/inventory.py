"""Safe installation inventory and source-path boundary checks for scans."""

import os
import stat
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import BinaryIO, Protocol

from muteinous.core.scan import ScanFailure, ScanFailureKind
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.jobs.queue import JobContext, Progress, WorkCount
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import (
    ScanCancelled,
    ordinary_path,
)
from muteinous.plugins.video_games.formats.errors import ReadCancelled


class CandidateKind(Protocol):
    @property
    def suffixes(self) -> frozenset[str]: ...

    @property
    def head_size(self) -> int: ...

    @property
    def matches_head(self) -> Callable[[bytes], bool]: ...

    @property
    def matches_stream(self) -> Callable[[BinaryIO, bytes], bool] | None: ...

    @property
    def tail_size(self) -> int: ...

    @property
    def matches_tail(self) -> Callable[[bytes], bool] | None: ...

    @property
    def confirms_head(
        self,
    ) -> Callable[[BinaryIO, Callable[[], bool]], bool] | None: ...

    @property
    def unclaimed_confirm_size(self) -> int | None: ...

    @property
    def volume_owner(self) -> Callable[[str], tuple[str, ...]] | None: ...


def _first_claim[K: CandidateKind](
    kinds: Sequence[K], claims: Callable[[K], bool]
) -> K | None:
    return next((kind for kind in kinds if claims(kind)), None)


def enumerate_candidates[K: CandidateKind](
    root: Path,
    context: JobContext,
    failures: dict[str, ScanFailure],
    *,
    kinds: Sequence[K],
    view: OriginalView | None = None,
) -> list[tuple[Path, K]]:
    """Classify ordinary candidates by content first, then by suffix.

    Each ordinary regular file's head is read once, and the first matching
    kind wins. A kind that claims by reading the source (matches_stream) takes
    precedence over head matches. If no content signature matches, the first
    suffix claimant wins. A head-read failure preserves a suffix claim so the
    reader can report the asset failure. A format can confirm a head match by
    reading the source. Suffixes are casefolded by the caller.
    """
    view = view or OriginalView(root)
    pending = [Path()]
    selected: list[tuple[Path, K]] = []
    head_size = max((kind.head_size for kind in kinds), default=0)
    tail_size = max(
        (kind.tail_size for kind in kinds if kind.matches_tail is not None),
        default=0,
    )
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
                path = view.path(directory, directory=True)
            else:
                ordinary_path(root, directory=True)
                path = root
            with os.scandir(path) as entries:
                records = list(entries)
                sibling_names = {
                    entry.name.casefold()
                    for entry in records
                    if not view.is_added(directory / entry.name)
                }
                for entry in records:
                    check()
                    relative = directory / entry.name
                    if view.is_added(relative):
                        continue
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
                        if (
                            getattr(info, "st_file_attributes", 0)
                            & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        ):
                            raise OSError("Reparse point is outside scan boundary")
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(relative)
                        elif stat.S_ISREG(info.st_mode):
                            if any(
                                kind.volume_owner is not None
                                and any(
                                    owner.casefold() in sibling_names
                                    for owner in kind.volume_owner(entry.name)
                                )
                                for kind in kinds
                            ):
                                continue
                            suffix = relative.suffix.casefold()
                            claimed = _first_claim(
                                kinds, lambda kind: suffix in kind.suffixes
                            )
                            matched = None
                            if kinds:
                                candidate = view.path(relative)
                                try:
                                    with open_stable_source(candidate) as (
                                        stream,
                                        size,
                                    ):
                                        head = stream.read(head_size)
                                        tail = b""

                                        def matches_stream(kind: K) -> bool:
                                            matcher = kind.matches_stream
                                            return matcher is not None and matcher(
                                                stream, head
                                            )

                                        stream_match = _first_claim(
                                            kinds,
                                            matches_stream,
                                        )
                                        if stream_match is not None:
                                            matched = stream_match
                                        else:
                                            matched = _first_claim(
                                                kinds,
                                                lambda kind: (
                                                    kind.matches_head(head)
                                                    and (
                                                        kind.confirms_head is None
                                                        or kind.confirms_head(
                                                            stream,
                                                            lambda: context.cancelled,
                                                        )
                                                    )
                                                ),
                                            )
                                        if tail_size:
                                            stream.seek(0, os.SEEK_END)
                                            size = stream.tell()
                                            stream.seek(max(0, size - tail_size))
                                            tail = stream.read(tail_size)
                                        if matched is None and tail_size:
                                            matched = _first_claim(
                                                kinds,
                                                lambda kind: (
                                                    kind.matches_tail is not None
                                                    and kind.matches_tail(tail)
                                                ),
                                            )
                                        if matched is None and claimed is None:
                                            matched = _first_claim(
                                                kinds,
                                                lambda kind: (
                                                    kind.unclaimed_confirm_size
                                                    is not None
                                                    and size
                                                    >= kind.unclaimed_confirm_size
                                                    and kind.confirms_head is not None
                                                    and kind.confirms_head(
                                                        stream,
                                                        lambda: context.cancelled,
                                                    )
                                                ),
                                            )
                                except ReadCancelled as error:
                                    raise ScanCancelled(
                                        "Scan enumeration cancelled"
                                    ) from error
                                except OSError:
                                    if claimed is not None:
                                        selected.append((relative, claimed))
                                        continue
                                    raise
                                view.path(relative)
                            winner = matched if matched is not None else claimed
                            if winner is not None:
                                selected.append((relative, winner))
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
