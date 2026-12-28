from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.plugins.video_games.formats.audio.base import AudioReader
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from tests.support.scanning import (
    FAKE_FORMAT,
    write_ast,
    write_wav,
)
from tests.support.speech import speech_setup


def test_reader_malformed_during_blocks_has_no_verified_fingerprint(
    tmp_path: Path,
) -> None:
    write_ast(tmp_path / "voice.fake")
    fail_during_speech = False

    class MalformedReader:
        def __init__(self, inner: AudioReader) -> None:
            self.inner = inner

        @property
        def info(self) -> PCMFormat:
            return self.inner.info

        @property
        def loop(self) -> tuple[int, int] | None:
            return self.inner.loop

        @property
        def native_encoding(self) -> str:
            return self.inner.native_encoding

        def blocks(self) -> Iterator[bytes]:
            for index, block in enumerate(self.inner.blocks()):
                yield block
                if fail_during_speech and index == 0:
                    raise MalformedFormat("synthetic truncated stream")

        def close(self) -> None:
            self.inner.close()

    def open_reader(*args: Any, **kwargs: Any) -> AudioReader:
        return MalformedReader(FAKE_FORMAT.open(*args, **kwargs))

    def after_scan(_scan: object) -> None:
        nonlocal fail_during_speech
        fail_during_speech = True

    with speech_setup(
        tmp_path,
        formats=(replace(FAKE_FORMAT, open=open_reader),),
        after_scan=after_scan,
    ) as (queue, scan, job, *_):
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED
        result = snapshot.result
        assert isinstance(result, SpeechScanResult)
        segment_id = scan.segments[0].id
        assert result.assessments[segment_id].kind.value == "failed"
        assert segment_id not in result.source_fingerprints


def test_midstream_nonfinite_conversion_drains_same_reader_stream(
    tmp_path: Path,
) -> None:
    write_wav(tmp_path / "voice.wav", data=bytes(10_000))
    inject_nonfinite = False
    blocks_calls = 0

    class FloatReader:
        def __init__(self, inner: AudioReader) -> None:
            self.inner = inner

        @property
        def info(self) -> PCMFormat:
            return replace(self.inner.info, representation="f32")

        @property
        def loop(self) -> tuple[int, int] | None:
            return self.inner.loop

        @property
        def native_encoding(self) -> str:
            return self.inner.native_encoding

        def blocks(self) -> Iterator[bytes]:
            nonlocal blocks_calls
            blocks_calls += 1
            for index, block in enumerate(self.inner.blocks()):
                values = (
                    np.frombuffer(block, dtype=np.uint8).astype(np.float32) - 128
                ) / 128
                if inject_nonfinite and index == 0:
                    values[0] = np.nan
                yield values.astype("<f4").tobytes()

        def close(self) -> None:
            self.inner.close()

    def open_reader(*args: Any, **kwargs: Any) -> AudioReader:
        return FloatReader(WAV_FORMAT.open(*args, **kwargs))

    def after_scan(_scan: object) -> None:
        nonlocal inject_nonfinite
        inject_nonfinite = True

    fmt = replace(WAV_FORMAT, open=open_reader)
    with speech_setup(
        tmp_path,
        formats=(fmt,),
        after_scan=after_scan,
    ) as (queue, scan, job, *_):
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        segment_id = scan.segments[0].id
        assessment = result.assessments[segment_id]
        assert assessment.kind.value == "failed"
        assert assessment.detail == "ValueError: non-finite PCM samples"
        asset = next(iter(scan.dependencies[segment_id]))
        assert result.source_fingerprints[asset] == scan.fingerprints[asset]
        assert blocks_calls == 2
