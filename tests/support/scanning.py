"""Shared scan-test fixtures and helpers."""

import struct
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.scan import ScanResult
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.sources.scheduled import (
    OriginalCheck,
    validate_source_plan,
)
from muteinous.plugins.video_games.formats.audio.base import AudioFormat, AudioReader
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled
from muteinous.plugins.video_games.scanning.job import (
    SCAN_BACKEND,
    validate_scan_plan,
)

# Bounds hung jobs; scans and speech start a decoder per read, so machine load
# can increase their run time.
JOB_HANG_SECONDS = 60


def write_ast(path: Path, left: int = -123, *, codec: int = 1) -> bytes:
    body = (
        b"BLCK"
        + struct.pack(">I", 4)
        + bytes(24)
        + struct.pack(">hhhh", left, 32767, -32768, 42)
    )
    native = (
        struct.pack(">4sI4H5I", b"STRM", len(body), codec, 16, 2, 0, 8000, 2, 0, 2, 4)
        + bytes(4)
        + b"\x7f"
        + bytes(23)
        + body
    )
    path.write_bytes(native)
    return native


def write_wav(path: Path, *, tag: int = 1, data: bytes = b"\x01\x02") -> bytes:
    fmt = struct.pack("<HHIIHH", tag, 1, 8000, 8000, 1, 8)
    payload = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    payload += b"data" + struct.pack("<I", len(data)) + data
    if len(data) & 1:
        payload += b"\0"
    native = b"RIFF" + struct.pack("<I", len(payload)) + payload
    path.write_bytes(native)
    return native


class FakeReader:
    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._stream = stream
        self._size = size
        self._observe = observe
        self._cancelled = cancelled
        if size % 4:
            raise MalformedFormat("Fake source is not stereo s16")
        self._info = PCMFormat(8000, 2, "s16", size // 4, 3)

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return None

    @property
    def native_encoding(self) -> str:
        return "fake-pcm-s16"

    def blocks(self) -> Iterator[bytes]:
        read = 0
        while read < self._size:
            if self._cancelled is not None and self._cancelled():
                raise ReadCancelled("Fake reading cancelled")
            data = self._stream.read(min(4096, self._size - read))
            if not data:
                raise OSError("Fake source truncated")
            read += len(data)
            if self._observe is not None:
                self._observe(data)
            yield data
        if read != self._size:
            raise OSError("Fake source size changed")

    def close(self) -> None:
        """The source stream remains caller-owned."""


def open_fake(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> AudioReader:
    return FakeReader(stream, size, observe=observe, cancelled=cancelled)


def matches_fake_head(head: bytes) -> bool:
    return head.startswith(b"FAKEHEAD")


FAKE_FORMAT = AudioFormat(
    id="fake",
    suffixes=frozenset({".fake"}),
    head_size=8,
    matches_head=matches_fake_head,
    open=open_fake,
)


def originals(provider: str, source_id: str, root: Path) -> str | None:
    if (
        provider == "video-games"
        and source_id in {"known-originals", "other-originals"}
        and root.is_dir()
    ):
        return None
    return "Unverified original context"


@contextmanager
def make_queue(check: OriginalCheck = originals) -> Iterator[JobQueue]:
    queue = JobQueue(
        lambda submitted: (
            validate_scan_plan(submitted, check)
            if submitted.backend == SCAN_BACKEND
            else validate_source_plan(submitted, check)
            if submitted.backend == "blake3"
            else None
        ),
    )
    try:
        yield queue
    finally:
        queue.close()


def result(queue: JobQueue, job: str) -> ScanResult:
    assert queue.drain(5)
    snapshot = queue.snapshot(job)
    assert snapshot.state == JobState.COMPLETED, snapshot.detail
    assert isinstance(snapshot.result, ScanResult)
    return snapshot.result
