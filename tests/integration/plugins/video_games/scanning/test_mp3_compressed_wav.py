import io
import struct
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import av
import numpy as np
import pytest

from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.jobs.queue import JobContext, JobState
from muteinous.plugins.video_games.formats.audio.mp3 import (
    MP3_FORMAT,
    _matches_mp3_head,
)
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.audio.wem import _matches_wem
from muteinous.plugins.video_games.scanning.inventory import enumerate_candidates
from tests.support.speech import (
    speech_setup,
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


def _riff_fmt(tag: int, fmt_size: int, *, guid: bytes = b"") -> bytes:
    fmt = struct.pack("<HHIIHH", tag, 1, 8000, 16000, 2, 16)
    fmt += bytes(max(0, fmt_size - len(fmt)))
    if guid:
        fmt = fmt[:24] + guid + fmt[40:]
    return (
        b"RIFF"
        + struct.pack("<I", 4 + 8 + fmt_size + 8)
        + b"WAVEfmt "
        + struct.pack("<I", fmt_size)
        + fmt
        + b"data"
        + struct.pack("<I", 0)
    )


def test_combined_audio_routing_is_content_first(tmp_path: Path) -> None:
    atrac9_guid = bytes.fromhex("d242e147ba368d4d88fc61654f8c836c")
    standard = (
        _riff_fmt(2, 50),
        _riff_fmt(0x11, 20),
        _riff_fmt(0x55, 30),
        _riff_fmt(0xFFFE, 52, guid=atrac9_guid),
    )
    wwise = (
        _riff_fmt(2, 0x14),
        _riff_fmt(2, 0x18),
        _riff_fmt(2, 0x28),
        _riff_fmt(0x69, 0x18),
        _riff_fmt(0xFFFF, 16),
        _riff_fmt(0xFFFC, 16),
        _riff_fmt(0xFFFE, 0x18),
    )
    for index, content in enumerate(standard):
        (tmp_path / f"standard-{index}.wem").write_bytes(content)
    for index, content in enumerate(wwise):
        (tmp_path / f"wwise-{index}.wav").write_bytes(content)
    mp3_content = _mp3()
    (tmp_path / "audio.wem").write_bytes(mp3_content)
    (tmp_path / "bank.data").write_bytes(b"BKHD")
    (tmp_path / "package.wav").write_bytes(b"AKPK")
    assert all(not _matches_mp3_head(content) for content in (*standard, *wwise))

    formats = audio_formats()
    assert all(not _matches_wem(content[:40]) for content in standard)
    assert all(_matches_wem(content[:40]) for content in wwise)
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )
    selected = enumerate_candidates(tmp_path, context, {}, kinds=formats)

    assert {path.name: kind.id for path, kind in selected} == {
        **{f"standard-{index}.wem": "wav" for index in range(len(standard))},
        **{f"wwise-{index}.wav": "wem" for index in range(len(wwise))},
        "bank.data": "bnk",
        "package.wav": "pck",
        "audio.wem": "mp3",
    }


def test_candidate_tail_signature_wins_over_suffix(tmp_path: Path) -> None:
    content = b"opaque payload" + b"TAIL!"
    (tmp_path / "archive.bin").write_bytes(content)
    confirms: list[bool] = []

    def confirm(_stream: Any, _cancelled: Any) -> bool:
        confirms.append(True)
        return True

    kind = SimpleNamespace(
        id="tail",
        suffixes=frozenset({".bin"}),
        head_size=4,
        matches_head=lambda _head: False,
        matches_stream=None,
        tail_size=5,
        matches_tail=lambda tail: tail == b"TAIL!",
        confirms_head=confirm,
        unclaimed_confirm_size=1,
        volume_owner=None,
    )
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )

    selected = enumerate_candidates(tmp_path, context, {}, kinds=(kind,))

    assert [(path.name, candidate.id) for path, candidate in selected] == [
        ("archive.bin", "tail")
    ]
    assert confirms == []


def test_candidate_tail_read_failure_preserves_suffix_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import contextmanager

    from muteinous.infrastructure.sources import fingerprints

    path = tmp_path / "archive.bin"
    path.write_bytes(b"opaqueTAIL!")
    kind = SimpleNamespace(
        id="suffix",
        suffixes=frozenset({".bin"}),
        head_size=4,
        matches_head=lambda _head: False,
        matches_stream=None,
        tail_size=5,
        matches_tail=lambda tail: tail == b"TAIL!",
        confirms_head=None,
        unclaimed_confirm_size=None,
        volume_owner=None,
    )
    real_open = fingerprints.open_stable_source

    @contextmanager
    def broken_tail(candidate: Path) -> Any:
        with real_open(candidate) as (stream, size):

            class TailFailure:
                def read(self, count: int) -> bytes:
                    if stream.tell() >= size - 5:
                        raise OSError("tail read failed")
                    return stream.read(count)

                def seek(self, offset: int, whence: int = 0) -> int:
                    return stream.seek(offset, whence)

                def tell(self) -> int:
                    return stream.tell()

            yield TailFailure(), size

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.inventory.open_stable_source",
        broken_tail,
    )
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )

    selected = enumerate_candidates(tmp_path, context, {}, kinds=(kind,))

    assert [(candidate.id, relative.name) for relative, candidate in selected] == [
        ("suffix", "archive.bin")
    ]


def test_candidate_stream_head_confirmation_and_suffix_order(tmp_path: Path) -> None:
    path = tmp_path / "archive.bin"
    path.write_bytes(b"candidate content")
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )

    confirmed_calls: list[str] = []

    def candidate(
        name: str,
        *,
        stream_match: bool = False,
        confirms: bool | None = None,
        head_match: bool = False,
        suffix: bool = False,
        unclaimed_size: int | None = None,
    ) -> SimpleNamespace:
        def confirm_head(_stream: Any, _cancelled: Any) -> bool:
            confirmed_calls.append(name)
            return confirms is True

        return SimpleNamespace(
            id=name,
            suffixes=frozenset({".bin"}) if suffix else frozenset(),
            head_size=4,
            matches_head=lambda _head: head_match,
            matches_stream=lambda _stream, _head: stream_match,
            confirms_head=None if confirms is None else confirm_head,
            unclaimed_confirm_size=unclaimed_size,
            tail_size=0,
            matches_tail=None,
            volume_owner=None,
        )

    stream_kind = candidate("stream", stream_match=True)
    confirmed_kind = candidate("confirmed", confirms=True, head_match=True)
    selected = enumerate_candidates(
        tmp_path, context, {}, kinds=(stream_kind, confirmed_kind)
    )
    assert selected[0][1].id == "stream"
    assert confirmed_calls == []

    selected = enumerate_candidates(
        tmp_path,
        context,
        {},
        kinds=(candidate("declining-stream"), confirmed_kind),
    )
    assert selected[0][1].id == "confirmed"
    assert confirmed_calls == ["confirmed"]

    confirmed_calls.clear()
    suffix_kind = candidate("suffix", suffix=True)
    selected = enumerate_candidates(
        tmp_path,
        context,
        {},
        kinds=(
            candidate("declining-stream"),
            candidate("declining-head", confirms=False, head_match=True),
            candidate("unclaimed-confirm", confirms=True, unclaimed_size=1),
            suffix_kind,
        ),
    )
    assert selected[0][1].id == "suffix"
    assert confirmed_calls == ["declining-head"]


def test_mp3_and_compressed_wav_scan_and_speech_flow(tmp_path: Path) -> None:
    (tmp_path / "opaque.data").write_bytes(_mp3())
    (tmp_path / "voice.wav").write_bytes(_adpcm_wav())
    (tmp_path / "broken.mp3").write_bytes(b"not an audio stream")
    formats = (WAV_FORMAT, MP3_FORMAT)

    with speech_setup(tmp_path, formats=formats) as (queue, scan, job, *_):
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
