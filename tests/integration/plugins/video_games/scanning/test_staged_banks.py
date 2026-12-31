import os
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.infrastructure.tools import ToolFailure
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio import staged as staged_module
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.fsb import fmod_format
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.scanning import job as job_module
from muteinous.plugins.video_games.scanning import reopen as reopen_module
from muteinous.plugins.video_games.scanning import speech as speech_module
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.audio_banks import fmod_container, fsb5, marker
from tests.support.job_queue import eventually
from tests.support.scanning import (
    make_queue,
    originals,
    write_wav,
)
from tests.support.speech import (
    FakeAligner,
    FakeRecognizer,
    speech_pipeline,
)
from tests.support.wwise import stand_in_provider


def _formats(stage_calls: list[Path] | None = None) -> tuple[AudioFormat, ...]:
    base = fmod_format(stand_in_provider())
    if stage_calls is None:
        return (base,)
    stage = base.stage
    assert stage is not None

    def counted(*args: Any, **kwargs: Any) -> Any:
        bank = stage(*args, **kwargs)
        stage_calls.append(bank.path)  # type: ignore[attr-defined]
        return bank

    return (replace(base, stage=counted),)


def _submit(
    queue: Any,
    root: Path,
    namespace: ProvisionalNamespace,
    formats: tuple[AudioFormat, ...],
) -> str:
    return submit_scan(
        queue,
        namespace=namespace,
        root=root,
        check_original=originals,
        formats=formats,
    )


def test_staged_scan_speech_reuse_failures_and_cleanup(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    first = fsb5(marker(["01000200", "fail"]), count=2)
    second = fsb5(marker(["03000400"]), count=1)
    (root / "voice.bank").write_bytes(fmod_container([first, second]))
    (root / "bad.bank").write_bytes(
        fmod_container([fsb5(b"STANDIN1 bad", count=1), second])
    )
    (root / "reuse.bank").write_bytes(fmod_container([second]))
    (root / "many.bank").write_bytes(
        fmod_container(
            [
                fsb5(
                    marker(["01000200", "03000400", "05000600"]),
                    count=3,
                )
            ]
        )
    )
    scan_stages: list[Path] = []
    formats = _formats(scan_stages)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    count_starts: list[Path] = []
    range_starts: list[Path] = []
    subsong_count = VgmstreamDecoder.subsong_count
    decode_range = VgmstreamDecoder.decode_range

    def counted_count(
        decoder: VgmstreamDecoder, source: Path, *args: Any, **kwargs: Any
    ) -> int:
        count_starts.append(source)
        return subsong_count(decoder, source, *args, **kwargs)

    def counted_range(
        decoder: VgmstreamDecoder, source: Path, *args: Any, **kwargs: Any
    ) -> Any:
        range_starts.append(source)
        return decode_range(decoder, source, *args, **kwargs)

    monkeypatch.setattr(VgmstreamDecoder, "subsong_count", counted_count)
    monkeypatch.setattr(VgmstreamDecoder, "decode_range", counted_range)

    with make_queue() as queue:
        job = _submit(queue, root, namespace, formats)
        assert queue.drain(10)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        assert {segment.id for segment in scan.segments} == {
            "fmod:voice.bank::0/1",
            "fmod:voice.bank::1/1",
            "fmod:bad.bank::1/1",
            "fmod:reuse.bank::0/1",
            "fmod:many.bank::0/1",
            "fmod:many.bank::0/2",
            "fmod:many.bank::0/3",
        }
        assert SourceAssetId("voice.bank::0/2") in scan.failures
        assert SourceAssetId("bad.bank::0") in scan.failures
        assert all(not path.exists() for path in scan_stages)
        count_starts.clear()
        range_starts.clear()

        stages_before_reuse = len(scan_stages)
        reused_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
        )
        assert queue.drain(10)
        reused = queue.snapshot(reused_job)
        assert reused.state == JobState.COMPLETED
        assert isinstance(reused.result, ScanResult)
        assert reused.result.segments == scan.segments
        assert len(scan_stages) == stages_before_reuse + 2
        assert count_starts
        assert not range_starts

        speech_stages: list[Path] = []
        speech_formats = _formats(speech_stages)
        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(
                RecommendedSettings(1, 2, 1),
                worker_override=2,
                threads_override=1,
            ),
            logical_cpu_count=4,
            max_in_flight_seconds=120,
            pipeline_factory=lambda _plan: pipeline,
            formats=speech_formats,
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
        assert isinstance(speech, SpeechScanResult)
        assert set(speech.assessments) == {segment.id for segment in scan.segments}
        assert len(speech_stages) == 5
        assert all(not path.exists() for path in speech_stages)
        many_assessments = {
            key: speech.assessments[key]
            for key in speech.assessments
            if key.startswith("fmod:many.bank::")
        }
        assert len(many_assessments) == 3
        assert all(
            item.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
            for item in many_assessments.values()
        )


def test_loose_bank_space_shortfall_is_item_local(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.bank").write_bytes(
        fmod_container([fsb5(marker(["01000200"]), count=1)])
    )
    write_wav(root / "voice.wav")
    usage = SimpleNamespace(total=10**9, used=10**9 - 1, free=1)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage,
    )
    formats = (*_formats(), WAV_FORMAT)
    with make_queue() as queue:
        job = _submit(
            queue,
            root,
            ProvisionalNamespace("video-games", "known-originals"),
            formats,
        )
        assert queue.drain(10)
        snapshot = queue.snapshot(job)
    scan = snapshot.result
    assert isinstance(scan, ScanResult)
    assert "wav:voice.wav" in {segment.id for segment in scan.segments}
    failure = next(
        failure
        for asset, failure in scan.failures.items()
        if str(asset).startswith("voice.bank")
    )
    assert failure.kind is ScanFailureKind.INACCESSIBLE
    assert "Not enough temporary disk space" in failure.detail


def test_decoder_failure_with_exhausted_space_fails_scan(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.bank").write_bytes(
        fmod_container([fsb5(marker(["01000200"]), count=1)])
    )
    usage = SimpleNamespace(total=10**9, used=0, free=10**9)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage,
    )

    class Decoder:
        def decode(self, *_args: object, **_kwargs: object) -> object:
            usage.free = 0
            raise ToolFailure("synthetic decoder failure")

        def subsong_count(self, *_args: object, **_kwargs: object) -> int:
            usage.free = 0
            raise ToolFailure("synthetic decoder failure")

    monkeypatch.setattr(staged_module, "decoder_instance", lambda _factory: Decoder())
    with make_queue() as queue:
        job = _submit(
            queue,
            root,
            ProvisionalNamespace("video-games", "known-originals"),
            _formats(),
        )
        assert queue.drain(10)
        snapshot = queue.snapshot(job)
    assert snapshot.state is JobState.FAILED
    assert snapshot.result is None
    assert snapshot.detail is not None
    assert "Storage ran out of space" in snapshot.detail


def test_staged_bank_sound_range_change_after_proof_is_stale(
    tmp_path: Path, monkeypatch: Any
) -> None:
    path = tmp_path / "voice.bank"
    root = tmp_path
    original = fmod_container([fsb5(marker(["01000200", "03000400"]), count=2)])
    changed = fmod_container([fsb5(marker(["05000600", "07000800"]), count=2)])
    path.write_bytes(original)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = _formats()
    prove = getattr(speech_module, "prove_container")

    def prove_then_edit(*args: Any, **kwargs: Any) -> Any:
        proof = prove(*args, **kwargs)
        before = path.stat()
        path.write_bytes(changed)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        return proof

    monkeypatch.setattr(speech_module, "prove_container", prove_then_edit)
    with make_queue() as queue:
        scan_job = _submit(queue, root, namespace, formats)
        assert queue.drain(10)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            logical_cpu_count=4,
            max_in_flight_seconds=120,
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(10)
        result = queue.snapshot(speech_job).result
        assert isinstance(result, SpeechScanResult)
        assert all(
            item.kind == SpeechAssessmentKind.STALE_SOURCE
            for item in result.assessments.values()
        )


def test_staged_scan_detects_change_after_container_fingerprint(
    tmp_path: Path, monkeypatch: Any
) -> None:
    path = tmp_path / "voice.bank"
    path.write_bytes(fmod_container([fsb5(marker(["01000200"]), count=1)]))
    fingerprint: Callable[..., Any] = getattr(job_module, "fingerprint_container")

    def fingerprint_then_edit(*args: Any, **kwargs: Any) -> Any:
        evidence = fingerprint(*args, **kwargs)
        before = path.stat()
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        return evidence

    monkeypatch.setattr(job_module, "fingerprint_container", fingerprint_then_edit)
    with make_queue() as queue:
        job = _submit(
            queue,
            tmp_path,
            ProvisionalNamespace("video-games", "known-originals"),
            _formats(),
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    asset = SourceAssetId("voice.bank")
    assert not result.segments
    assert not result.fingerprints
    assert result.failures[asset].kind.value == "unstable"


def test_staged_speech_detects_change_after_container_fingerprint(
    tmp_path: Path, monkeypatch: Any
) -> None:
    path = tmp_path / "voice.bank"
    path.write_bytes(fmod_container([fsb5(marker(["01000200"]), count=1)]))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = _formats()
    with make_queue() as queue:
        scan_job = _submit(queue, tmp_path, namespace, formats)
        assert queue.drain(10)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        fingerprint: Callable[..., Any] = getattr(
            reopen_module, "fingerprint_container"
        )

        def fingerprint_then_edit(*args: Any, **kwargs: Any) -> Any:
            evidence = fingerprint(*args, **kwargs)
            before = path.stat()
            data = bytearray(path.read_bytes())
            data[-1] ^= 1
            path.write_bytes(data)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            return evidence

        monkeypatch.setattr(
            reopen_module, "fingerprint_container", fingerprint_then_edit
        )
        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=tmp_path,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            logical_cpu_count=4,
            max_in_flight_seconds=120,
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(10)
        result = queue.snapshot(speech_job).result
    assert isinstance(result, SpeechScanResult)
    assert all(
        item.kind == SpeechAssessmentKind.STALE_SOURCE
        for item in result.assessments.values()
    )


def test_out_of_range_fmod_bank_does_not_hide_following_good_bank(
    tmp_path: Path,
) -> None:
    bad = bytearray(fsb5(marker(["01000200"]), count=1))
    # The FSB declares a bank longer than the containing SND chunk.
    bad[20:24] = (len(bad) + 100).to_bytes(4, "little")
    (tmp_path / "mixed.bank").write_bytes(
        fmod_container([bytes(bad), fsb5(marker(["03000400"]), count=1)])
    )
    with make_queue() as queue:
        job = _submit(
            queue,
            tmp_path,
            ProvisionalNamespace("video-games", "known-originals"),
            _formats(),
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    assert {item.id for item in result.segments} == {"fmod:mixed.bank::0/1"}
    assert any(str(key).startswith("mixed.bank::skipped") for key in result.failures)


def test_cancelling_scan_stops_vgmstream_bank_count(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.bank").write_bytes(
        fmod_container([fsb5(marker(["01000200"]), count=1)])
    )
    started = tmp_path / "count-started"
    decoder_script = tmp_path / "decoder.py"
    decoder_script.write_text(
        "import pathlib, sys, time\n"
        "pathlib.Path(sys.argv[1]).write_text('started')\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    interpreter = getattr(sys, "_base_executable", sys.executable)
    # A Windows venv's python.exe launches a second process; killing it can leave
    # that process holding the decoder's temporary directory.
    decoder = VgmstreamDecoder((interpreter, "-I", str(decoder_script), str(started)))
    formats = (fmod_format(lambda: decoder),)
    with make_queue() as queue:
        job = _submit(
            queue,
            root,
            ProvisionalNamespace("video-games", "known-originals"),
            formats,
        )
        try:
            eventually(started.exists)
            assert queue.cancel(job)
        finally:
            if not started.exists():
                queue.cancel(job)
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
    assert snapshot.state == JobState.CANCELLED
    assert snapshot.result is None
    assert not snapshot.physical_running
