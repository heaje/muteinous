"""Unit tests for job queue construction and input validation."""

from __future__ import annotations

import pytest

from muteinous.infrastructure.jobs.queue import JobQueue

pytestmark = pytest.mark.portable


@pytest.mark.parametrize(
    ("progress_interval", "revalidate_interval"),
    [(0.0, 1.0), (1.0, float("inf"))],
)
def test_intervals_must_be_finite_and_positive(
    progress_interval: float, revalidate_interval: float
) -> None:
    queue: JobQueue | None = None
    try:
        with pytest.raises(ValueError):
            queue = JobQueue(
                lambda _: None,
                progress_interval=progress_interval,
                revalidate_interval=revalidate_interval,
            )
    finally:
        if queue is not None:
            queue.close()

