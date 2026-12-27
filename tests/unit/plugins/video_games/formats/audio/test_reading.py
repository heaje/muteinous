from io import BytesIO
from pathlib import Path

import pytest

from muteinous.plugins.video_games.formats.audio.reading import (
    copy_exact,
    read_exact,
    read_within,
)
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled


def test_copy_exact_writes_and_observes_source_bytes(tmp_path: Path) -> None:
    source_bytes = b"audio bytes"
    observed: list[bytes] = []
    destination = tmp_path / "copy.bin"

    copy_exact(
        BytesIO(source_bytes),
        len(source_bytes),
        destination,
        observe=observed.append,
        check=lambda: None,
        short="short",
        long="long",
    )

    assert destination.read_bytes() == source_bytes
    assert b"".join(observed) == source_bytes


@pytest.mark.parametrize(
    ("data", "size", "message"),
    [(b"x", 2, "short"), (b"xy", 1, "long")],
)
def test_copy_exact_rejects_wrong_source_length(
    tmp_path: Path, data: bytes, size: int, message: str
) -> None:
    with pytest.raises(MalformedFormat):
        copy_exact(
            BytesIO(data),
            size,
            tmp_path / "copy.bin",
            observe=None,
            check=lambda: None,
            short=message,
            long=message,
        )


def test_copy_exact_stops_when_cancelled(tmp_path: Path) -> None:
    def cancel() -> None:
        raise ReadCancelled("cancelled")

    with pytest.raises(ReadCancelled):
        copy_exact(
            BytesIO(b"bytes"),
            5,
            tmp_path / "copy.bin",
            observe=None,
            check=cancel,
            short="short",
            long="long",
        )


def test_read_exact_reports_truncation_and_cancellation() -> None:
    with pytest.raises(MalformedFormat):
        read_exact(BytesIO(b"x"), 2, "truncated")

    def cancel() -> None:
        raise ReadCancelled("cancelled")

    with pytest.raises(ReadCancelled):
        read_exact(BytesIO(b"xx"), 2, "truncated", check=cancel)


def test_read_within_rejects_range_past_declared_size() -> None:
    with pytest.raises(MalformedFormat):
        read_within(
            BytesIO(b"available"),
            0,
            4,
            3,
            outside="outside",
            truncated="truncated",
        )
