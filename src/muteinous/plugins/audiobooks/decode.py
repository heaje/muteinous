"""Bounded read-only AAC presentation-frame validation."""

from collections.abc import Callable
from pathlib import Path

from muteinous.infrastructure.inference.execution import stream_process
from muteinous.plugins.audiobooks.container import Profile
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.inventory import ScanCancelled


def count_decoded_frames(
    ffmpeg: Path,
    source: Path,
    profile: Profile,
    *,
    cancelled: Callable[[], bool] = lambda: False,
) -> int:
    """Decode only to a bounded PCM stream and count complete frames."""
    block_size = profile.channels * 4 * 4096
    argv = [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-c:a",
        "aac",
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-c:a",
        "pcm_f32le",
        "-f",
        "f32le",
        "-",
    ]
    count = 0
    with stream_process(
        argv, cwd=ffmpeg.parent, cancelled=cancelled, block_size=block_size
    ) as runner:
        for block in runner.blocks():
            if len(block) % (profile.channels * 4):
                raise MalformedFormat("Decoded PCM is not frame-aligned")
            count += len(block) // (profile.channels * 4)
        outcome = runner.outcome
    assert outcome is not None
    if outcome.cancelled or cancelled():
        raise ScanCancelled("Audio decode cancelled")
    if outcome.timed_out or outcome.launch_error or outcome.exit_code != 0:
        raise UnsupportedFormat(outcome.launch_error or "AAC decode failed")
    if not profile.presentation_frames <= count <= profile.presentation_frames + 1023:
        raise MalformedFormat(
            "Decoded AAC frame count differs from presentation timeline"
        )
    return count
