"""Safe stable access to a container's numbered sibling volumes."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator, cast

from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    open_stable_source,
)
from muteinous.plugins.video_games.formats.audio.base import AudioFormat, OpenVolume
from muteinous.plugins.video_games.formats.errors import MalformedFormat


def volume_provider(
    root: Path, relative: Path, fmt: AudioFormat, view: OriginalView | None = None
) -> OpenVolume:
    """Create an independent context-managed stable opener for one format."""
    view = view or OriginalView(root)
    volume_name = fmt.volume_name
    if volume_name is None:
        raise MalformedFormat("Container format does not support numbered volumes")

    @contextmanager
    def open_volume(index: int) -> Iterator[tuple[BinaryIO, int]]:
        name = volume_name(relative.name, index)
        sibling = relative.with_name(name)
        path = view.path(sibling)
        with open_stable_source(path) as opened:
            yield cast(tuple[BinaryIO, int], opened)
            try:
                view.path(sibling)
            except OSError as error:
                raise UnstableSourceError("Volume path changed during scan") from error

    return open_volume


@contextmanager
def open_volume_asset(
    root: Path, relative: Path, view: OriginalView | None = None
) -> Iterator[tuple[BinaryIO, int]]:
    """Open a referenced relative volume through the stable-source boundary."""
    view = view or OriginalView(root)
    path = view.path(relative)
    with open_stable_source(path) as opened:
        yield opened
        view.path(relative)
