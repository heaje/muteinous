"""Split prepared analysis audio at low-energy boundaries."""

from collections.abc import Iterator

import numpy as np
from numpy.typing import NDArray

from muteinous.core.audio.resample import ANALYSIS_RATE

PIECE_SECONDS = 60
MAXIMUM_CLIP_SECONDS = 1800
QUIET_WINDOW_SECONDS = 0.2
QUIET_SEARCH_STEP_SECONDS = 0.01
QUIET_WINDOW_SAMPLES = int(QUIET_WINDOW_SECONDS * ANALYSIS_RATE)
QUIET_SEARCH_STEP = int(QUIET_SEARCH_STEP_SECONDS * ANALYSIS_RATE)


def piece_seconds(max_clip_seconds: float) -> float:
    """Cap the piece length at the largest call accepted by the pipeline."""
    return min(PIECE_SECONDS, max_clip_seconds)


def split_pieces(
    samples: NDArray[np.float32], maximum_samples: int
) -> Iterator[tuple[int, NDArray[np.float32]]]:
    """Yield disjoint (start sample, piece) pairs, preferring quiet cut points."""
    start = 0
    while len(samples) - start > maximum_samples:
        search_end = start + maximum_samples - QUIET_WINDOW_SAMPLES
        candidates = range(
            start + maximum_samples // 2,
            search_end + 1,
            QUIET_SEARCH_STEP,
        )
        cut = (
            min(
                candidates,
                key=lambda index: float(
                    np.square(
                        samples[index : index + QUIET_WINDOW_SAMPLES].astype(
                            np.float64, copy=False
                        )
                    ).sum(dtype=np.float64)
                ),
            )
            + QUIET_WINDOW_SAMPLES // 2
        )
        yield start, samples[start:cut]
        start = cut
    if start < len(samples):
        yield start, samples[start:]
