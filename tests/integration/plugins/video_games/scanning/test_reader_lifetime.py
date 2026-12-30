from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.plugins.video_games.formats.audio import decoded
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.audio_banks import fmod_container, fsb5, marker
from tests.support.scanning import make_queue, originals
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.vpk import build_vpk
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank

_SOUNDS = {
    "wem:loose.wem",
    "bnk:voice.bnk::17",
    "zip:voice.zip::voice.wem",
    "vpk:voice.vpk::voice.wem",
    "fmod:voice.bank::0/1",
}


class _TrackingTempfile:
    def __init__(self) -> None:
        self.paths: list[Path] = []

    def TemporaryFile(self) -> Any:
        return tempfile.TemporaryFile()

    def mkstemp(self, **kwargs: Any) -> tuple[int, str]:
        fd, name = tempfile.mkstemp(**kwargs)
        self.paths.append(Path(name))
        return fd, name


def _install(root: Path) -> None:
    wem = build_wem(b"\x01\x00\x02\x00" * 2000)
    (root / "loose.wem").write_bytes(wem)
    (root / "voice.bnk").write_bytes(build_bank([(17, wem)]))
    with zipfile.ZipFile(root / "voice.zip", "w") as archive:
        archive.writestr("voice.wem", wem)
    vpk, _ = build_vpk("voice.wem", wem)
    (root / "voice.vpk").write_bytes(vpk)
    (root / "voice.bank").write_bytes(
        fmod_container([fsb5(marker(["01000200"]), count=1)])
    )


@pytest.mark.parametrize("job_kind", ("scan", "speech"))
@pytest.mark.parametrize("outcome", ("success", "error", "cancel"))
def test_reader_lifetime(
    tmp_path: Path, monkeypatch: Any, job_kind: str, outcome: str
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _install(root)
    tracker = _TrackingTempfile()
    monkeypatch.setattr(decoded, "tempfile", tracker)
    formats = audio_formats(stand_in_provider())
    namespace = ProvisionalNamespace("video-games", "known-originals")

    with make_queue() as queue:
        scan: ScanResult | None = None
        if job_kind == "speech":
            initial_job = submit_scan(
                queue,
                namespace=namespace,
                root=root,
                check_original=originals,
                formats=formats,
            )
            assert queue.drain(10)
            initial = queue.snapshot(initial_job).result
            assert isinstance(initial, ScanResult)
            scan = initial
            tracker.paths.clear()

        submitted = Event()
        job_ids: list[str] = []
        if outcome == "error":

            def failing(info: Any, blocks: Any) -> Any:
                raise MalformedFormat("synthetic read error")
                yield b""

            monkeypatch.setattr(decoded, "checked_blocks", failing)
        elif outcome == "cancel":

            def cancelling(info: Any, blocks: Any) -> Any:
                assert submitted.wait(5)
                queue.cancel(job_ids[0])
                raise ReadCancelled("synthetic cancellation")
                yield b""

            monkeypatch.setattr(decoded, "checked_blocks", cancelling)

        if job_kind == "scan":
            job = submit_scan(
                queue,
                namespace=namespace,
                root=root,
                check_original=originals,
                formats=formats,
            )
        else:
            assert scan is not None
            pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
            job = submit_speech_analysis(
                queue,
                namespace=namespace,
                scan=scan,
                root=root,
                check_original=originals,
                plan=SpeechPlan(
                    engine="parakeet", models=(), signature=pipeline.signature
                ),
                performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
                pipeline_factory=lambda _plan: pipeline,
                formats=formats,
            )
        job_ids.append(job)
        submitted.set()
        assert queue.drain(10)
        snapshot = queue.snapshot(job)

        if outcome == "cancel":
            assert snapshot.state == JobState.CANCELLED
        else:
            assert snapshot.state == JobState.COMPLETED
            if job_kind == "scan":
                result = snapshot.result
                assert isinstance(result, ScanResult)
                if outcome == "success":
                    assert _SOUNDS <= {segment.id for segment in result.segments}
                else:
                    assert not result.segments
                    assert len(result.failures) == 5
            else:
                result = snapshot.result
                assert isinstance(result, SpeechScanResult)
                assert _SOUNDS <= set(result.assessments)
                if outcome == "success":
                    assert all(
                        result.assessments[key].kind
                        == SpeechAssessmentKind.SPEECH_RECOGNIZED
                        for key in _SOUNDS
                    )
                else:
                    assert all(
                        result.assessments[key].kind == SpeechAssessmentKind.FAILED
                        for key in _SOUNDS
                    )

        assert tracker.paths
        if outcome != "cancel":
            assert len(tracker.paths) >= 5
        assert all(not path.exists() for path in tracker.paths)
