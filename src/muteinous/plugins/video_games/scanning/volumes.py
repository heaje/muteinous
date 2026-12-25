"""Safe stable access to a container's numbered sibling volumes."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator, cast

from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import source_path
from muteinous.plugins.video_games.formats.audio.base import AudioFormat, OpenVolume
from muteinous.plugins.video_games.formats.errors import MalformedFormat


def volume_provider(root: Path, relative: Path, fmt: AudioFormat) -> OpenVolume:
    """Create an independent context-managed stable opener for one format."""
    volume_name = fmt.volume_name
    if volume_name is None:
        raise MalformedFormat("Container format does not support numbered volumes")

    @contextmanager
    def open_volume(index: int) -> Iterator[tuple[BinaryIO, int]]:
        name = volume_name(relative.name, index)
        sibling = relative.with_name(name)
        path = source_path(root, sibling)
        with open_stable_source(path) as opened:
            yield cast(tuple[BinaryIO, int], opened)
            try:
                source_path(root, sibling)
            except OSError as error:
                raise UnstableSourceError("Volume path changed during scan") from error

    return open_volume


@contextmanager
def open_volume_asset(root: Path, relative: Path) -> Iterator[tuple[BinaryIO, int]]:
    """Open a referenced relative volume through the stable-source boundary."""
    path = source_path(root, relative)
    with open_stable_source(path) as opened:
        yield opened
        source_path(root, relative)
