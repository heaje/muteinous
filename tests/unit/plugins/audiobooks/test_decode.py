from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest

from muteinous.plugins.audiobooks import decode
from muteinous.plugins.audiobooks.container import Layout, Profile
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.inventory import ScanCancelled


class FakeRunner:
    def __init__(self, blocks: tuple[bytes, ...], outcome: object) -> None:
        self._blocks = blocks
        self.outcome = outcome

    def blocks(self) -> Iterator[bytes]:
        yield from self._blocks


def profile(channels: int = 1) -> Profile:
    return Profile(44100, channels, 1024, 2, Layout((), 0, 0, 0, 0))


def test_count_frames_streams_read_only_pcm_in_bounded_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}

    @contextmanager
    def stream(argv: list[str], **kwargs: object) -> Iterator[FakeRunner]:
        seen["argv"] = argv
        seen.update(kwargs)
        yield FakeRunner(
            (bytes(1024 * 4),),
            SimpleNamespace(
                cancelled=False, timed_out=False, launch_error=None, exit_code=0
            ),
        )

    monkeypatch.setattr(decode, "stream_process", stream)
    assert (
        decode.count_decoded_frames(Path("ffmpeg.exe"), Path("book.m4b"), profile())
        == 1024
    )
    argv = seen["argv"]
    assert isinstance(argv, list)
    assert argv[argv.index("-c:a") : argv.index("-i")] == ["-c:a", "aac"]
    assert argv[-3:] == ["-f", "f32le", "-"]
    assert "-y" not in argv
    assert seen["block_size"] == 1 * 4 * 4096


@pytest.mark.parametrize(
    ("offset", "accepted"),
    [(0, True), (1023, True), (-1, False), (1024, False)],
    ids=("presentation", "max-padding", "below-presentation", "excess-padding"),
)
def test_count_frames_enforces_presentation_timeline_bounds(
    monkeypatch: pytest.MonkeyPatch, offset: int, accepted: bool
) -> None:
    selected_profile = profile()
    decoded = selected_profile.presentation_frames + offset
    outcome = SimpleNamespace(
        cancelled=False, timed_out=False, launch_error=None, exit_code=0
    )

    @contextmanager
    def stream(argv: list[str], **kwargs: object) -> Iterator[FakeRunner]:
        yield FakeRunner((bytes(decoded * selected_profile.channels * 4),), outcome)

    monkeypatch.setattr(decode, "stream_process", stream)
    if accepted:
        assert (
            decode.count_decoded_frames(
                Path(sys.executable), Path("book.m4b"), selected_profile
            )
            == decoded
        )
    else:
        with pytest.raises(MalformedFormat):
            decode.count_decoded_frames(
                Path(sys.executable), Path("book.m4b"), selected_profile
            )


def test_count_frames_refuses_unaligned_or_failed_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outcome = SimpleNamespace(
        cancelled=False, timed_out=False, launch_error=None, exit_code=0
    )

    @contextmanager
    def unaligned(argv: list[str], **kwargs: object) -> Iterator[FakeRunner]:
        yield FakeRunner((b"x",), outcome)

    monkeypatch.setattr(decode, "stream_process", unaligned)
    with pytest.raises(MalformedFormat):
        decode.count_decoded_frames(Path("ffmpeg.exe"), Path("book.m4b"), profile())

    @contextmanager
    def failed(argv: list[str], **kwargs: object) -> Iterator[FakeRunner]:
        yield FakeRunner(
            (),
            SimpleNamespace(
                cancelled=False, timed_out=False, launch_error=None, exit_code=1
            ),
        )

    monkeypatch.setattr(decode, "stream_process", failed)
    with pytest.raises(UnsupportedFormat):
        decode.count_decoded_frames(Path("ffmpeg.exe"), Path("book.m4b"), profile())


def test_decode_process_failures_with_controlled_child_processes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from muteinous.infrastructure.inference import execution

    real_stream_process = execution.stream_process

    def child_process(
        script: str,
    ) -> Callable[..., AbstractContextManager[object]]:
        def run(argv: Sequence[str], **kwargs: Any) -> AbstractContextManager[object]:
            return real_stream_process(
                [sys.executable, "-c", script],
                **kwargs,
            )

        return run

    monkeypatch.setattr(decode, "stream_process", child_process("raise SystemExit(9)"))
    with pytest.raises(UnsupportedFormat):
        decode.count_decoded_frames(Path("ffmpeg.exe"), Path("book.m4b"), profile())

    monkeypatch.setattr(
        decode,
        "stream_process",
        child_process("import time; time.sleep(10)"),
    )
    with pytest.raises(ScanCancelled):
        decode.count_decoded_frames(
            Path("ffmpeg.exe"),
            Path("book.m4b"),
            profile(),
            cancelled=lambda: True,
        )

    @contextmanager
    def launch_error(argv: object, **kwargs: object) -> Iterator[FakeRunner]:
        yield FakeRunner(
            (),
            SimpleNamespace(
                cancelled=False,
                timed_out=False,
                launch_error="executable not found",
                exit_code=None,
            ),
        )

    monkeypatch.setattr(decode, "stream_process", launch_error)
    with pytest.raises(UnsupportedFormat, match="executable not found"):
        decode.count_decoded_frames(Path("ffmpeg.exe"), Path("book.m4b"), profile())
