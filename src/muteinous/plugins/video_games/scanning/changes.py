"""Read-only speech-relevance checks for files changed after a scan."""

from pathlib import Path

from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    open_stable_source,
)
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.inventory import (
    claim_stream,
    is_owned_volume,
)

_MAX_LIST_SIZE = 64 * 1024 * 1024


def could_hold_speech(
    root: Path,
    relative: Path,
    formats: tuple[AudioFormat, ...],
    sibling_names: set[str],
) -> bool:
    """Whether a changed ordinary game file might contain speech."""
    unclaimed = False
    try:
        if is_owned_volume(relative.name, formats, sibling_names):
            return True
        claimed = next(
            (fmt for fmt in formats if relative.suffix.casefold() in fmt.suffixes),
            None,
        )
        with open_stable_source(root / relative) as (stream, size):
            fmt = claim_stream(stream, size, formats, claimed, cancelled=lambda: False)
            if fmt is None:
                unclaimed = True
                return False
            if (
                fmt.sounds is None
                or fmt.volume_name is not None
                or fmt.cross_references
                or size > _MAX_LIST_SIZE
            ):
                return True
            stream.seek(0)
            listing = fmt.sounds(stream, size, cancelled=lambda: False)
            try:
                return bool(listing.sounds or listing.soundless or listing.problems)
            finally:
                if listing.release is not None:
                    listing.release()
    except UnstableSourceError:
        return not unclaimed
    except OSError, MalformedFormat, UnsupportedFormat:
        return True
