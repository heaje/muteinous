import io
from fractions import Fraction
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest

from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.plugins.video_games.formats.audio.mp3 import MP3_FORMAT
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from tests.integration.plugins.video_games.scanning.test_speech import (
    _setup,
)

pytestmark = pytest.mark.portable


def _mp3() -> bytes:
    output = io.BytesIO()
    container = av.open(output, mode="w", format="mp3")
    stream: Any = container.add_stream("libmp3lame", rate=44100)
    stream.codec_context.layout = "mono"
    samples = np.arange(44100, dtype=np.int16).reshape(1, -1)
    frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
    frame.sample_rate = 44100
    frame.pts = 0
    frame.time_base = Fraction(1, 44100)
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def _adpcm_wav() -> bytes:
    output = io.BytesIO()
    container = av.open(output, mode="w", format="wav")
    stream: Any = container.add_stream("adpcm_ima_wav", rate=8000)
    stream.codec_context.layout = "mono"
    samples = np.arange(5000, dtype=np.int16).reshape(1, -1)
    frame = av.AudioFrame.from_ndarray(samples, format="s16p", layout="mono")
    frame.sample_rate = 8000
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def test_mp3_and_compressed_wav_scan_and_speech_flow(tmp_path: Path) -> None:
    (tmp_path / "opaque.data").write_bytes(_mp3())
    (tmp_path / "voice.wav").write_bytes(_adpcm_wav())
    (tmp_path / "broken.mp3").write_bytes(b"not an audio stream")
    formats = (WAV_FORMAT, MP3_FORMAT)

    with _setup(tmp_path, formats=formats) as (queue, scan, job, *_):
        assert queue.drain(10)
        assert queue.snapshot(job).state == JobState.COMPLETED
        assert isinstance(scan, ScanResult)
        assert set(scan.audio) == {"mp3:opaque.data", "wav:voice.wav"}
        assert scan.audio["mp3:opaque.data"].pcm.frames == 44100
        assert scan.audio["wav:voice.wav"].pcm.frames == 6123
        assert any(str(asset_id) == "broken.mp3" for asset_id in scan.failures)

        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert set(result.assessments) == {"mp3:opaque.data", "wav:voice.wav"}
        assert {
            segment_id: assessment.kind
            for segment_id, assessment in result.assessments.items()
        } == {
            "mp3:opaque.data": SpeechAssessmentKind.SPEECH_RECOGNIZED,
            "wav:voice.wav": SpeechAssessmentKind.SPEECH_RECOGNIZED,
        }, result.assessments
