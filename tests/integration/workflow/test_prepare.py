"""Pure preparation-scope contract checks."""

import hashlib
import io
import os
import platform
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, NoReturn, cast

import av
import numpy as np
import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import (
    AudioInstruction,
    AudioPlanStatus,
    BlockedTarget,
    BlockReason,
)
from muteinous.core.filtering.language import (
    CoverageStatus,
    LanguageAssessment,
    LanguageVerdict,
)
from muteinous.core.filtering.reevaluation import EditBasis, StaleReason
from muteinous.core.filtering.settings import (
    AudioOverrides,
    ContentSettings,
    Preference,
)
from muteinous.core.preview import LinePreview, PreviewService
from muteinous.core.scan import ScanResult
from muteinous.core.speech.stages import Cancelled, Recognition, Samples
from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import ConfirmationKind, InstallationError
from muteinous.infrastructure.persistence.censorship_settings import (
    set_content_settings,
)
from muteinous.infrastructure.storage._filesystem import InsufficientSpace
from muteinous.models.source import SourceFingerprint
from muteinous.models.speech import WordTiming
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.wav_writer import write_censored_wav
from muteinous.plugins.video_games.formats.errors import UnsupportedFormat
from muteinous.workflow import prepare as prepare_module
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    BlockedLine,
    LineBlock,
    LineFailure,
    PreparedInstall,
    PrepareRefusal,
    RefusalKind,
    WarningKind,
    review_basis,
    scope_of,
)
from muteinous.workflow.service import (
    GameSession,
    Review,
    WorkflowCancelled,
    WorkflowService,
)
from tests.integration.cli import test_diagnose as shared
from tests.integration.installation.helpers import make_installer, make_plan, snapshot
from tests.integration.workflow import test_service as helpers
from tests.support.scanning import write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline

pytestmark = pytest.mark.portable


def _review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    extra: tuple[str, ...] = (),
    program: bool = False,
) -> tuple[WorkflowService, GameSession, Review]:
    helpers._speech(tmp_path, monkeypatch, "bitch")
    for name in extra:
        write_wav(tmp_path / "synthetic-installation" / name, data=bytes([7]) * 32000)
    if program:
        (tmp_path / "synthetic-installation" / "game.exe").write_bytes(b"program")
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service, session = helpers._open(tmp_path)
    review = session.scan()
    assert review.preview is not None
    assert review.stamp is not None
    assert review.speech is not None
    return service, session, review


def test_ready_line_is_listed_as_changing_and_missing_stamp_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _session, review = _review(tmp_path, monkeypatch)
    try:
        scope = scope_of(review)
        assert not isinstance(scope, PrepareRefusal)
        assert scope.changing
        assert scope.blocked == ()
        assert scope_of(replace(review, stamp=None)) == PrepareRefusal(
            RefusalKind.NEEDS_RESCAN
        )
    finally:
        service.close()


def test_blocked_lines_and_exclusions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _session, review = _review(tmp_path, monkeypatch)
    try:
        assert review.preview is not None
        sid = review.scan.segments[0].id
        original_line = review.preview.line
        plan = original_line(sid).audio
        assert plan is not None
        occurrence = review.classified[0].occurrence if review.classified else None
        assert occurrence is not None

        def with_block(reason: BlockReason) -> LinePreview:
            blocked = replace(
                plan,
                status=AudioPlanStatus.BLOCKED,
                instruction=None,
                blocked=(BlockedTarget(occurrence, reason),),
            )
            return replace(original_line(sid), audio=blocked)

        class Preview:
            reason = BlockReason.UNALIGNED

            def line(self, segment_id: str) -> LinePreview:
                assert segment_id == sid
                return with_block(self.reason)

        preview = Preview()
        for reason, expected in (
            (BlockReason.UNALIGNED, LineBlock.UNALIGNED),
            (BlockReason.JUDGMENT_UNRESOLVED, LineBlock.UNDECIDED),
        ):
            preview.reason = reason
            altered = replace(review, preview=cast(PreviewService, preview))
            scope = scope_of(altered)
            assert not isinstance(scope, PrepareRefusal)
            assert scope.blocked == (BlockedLine(sid, (expected,)),)
            excluded = scope_of(altered, frozenset({sid}))
            assert not isinstance(excluded, PrepareRefusal)
            assert excluded.blocked == ()
            assert excluded.changing == ()
            assert excluded.excluded == frozenset({sid})

        metadata = dict(review.scan.audio)
        metadata[sid] = replace(metadata[sid], native_encoding="synthetic-compressed")
        unsupported = replace(review, scan=replace(review.scan, audio=metadata))
        scope = scope_of(unsupported)
        assert not isinstance(scope, PrepareRefusal)
        assert scope.blocked == (BlockedLine(sid, (LineBlock.UNSUPPORTED_FORMAT,)),)
        assert scope_of(review, frozenset({"unknown-id"})) == PrepareRefusal(
            RefusalKind.UNKNOWN_LINE, detail="unknown-id"
        )
    finally:
        service.close()


def test_unverified_language_is_warning_not_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _session, review = _review(tmp_path, monkeypatch)
    try:
        sid = review.scan.segments[0].id
        outcome = replace(
            review.language.outcome(sid),
            coverage=CoverageStatus.UNVERIFIED,
        )
        language = replace(
            review.language,
            outcomes=tuple(
                outcome if item.segment_id == sid else item
                for item in review.language.outcomes
            ),
        )
        scope = scope_of(replace(review, language=language))
        assert not isinstance(scope, PrepareRefusal)
        assert sid in scope.changing
        assert scope.blocked == ()
        assert scope.warnings[0].kind is WarningKind.LANGUAGE_UNVERIFIED
        assert scope.warnings[0].ids == (sid,)
    finally:
        service.close()


def test_unsupported_language_without_audio_plan_is_warned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _session, review = _review(tmp_path, monkeypatch)
    try:
        sid = review.scan.segments[0].id
        outcome = replace(
            review.language.outcome(sid),
            verdict=LanguageVerdict.UNSUPPORTED,
        )
        language = replace(
            review.language,
            outcomes=tuple(
                outcome if item.segment_id == sid else item
                for item in review.language.outcomes
            ),
        )
        assert review.preview is not None
        preview = review.preview

        class Preview:
            def line(self, segment_id: str) -> LinePreview:
                assert segment_id == sid
                return replace(preview.line(segment_id), audio=None)

        scope = scope_of(
            replace(
                review,
                language=language,
                preview=cast(PreviewService, Preview()),
            )
        )
        assert not isinstance(scope, PrepareRefusal)
        assert scope.warnings[0].kind is WarningKind.LEFT_BY_LANGUAGE
        assert scope.warnings[0].ids == (sid,)
    finally:
        service.close()


def test_compare_current_unchanged_and_without_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        basis = review_basis(review)
        assert isinstance(basis, EditBasis)
        assert session.compare_current(review, frozenset(), basis) == ()
        session.persistence = None
        assert session.compare_current(review, frozenset(), basis) == ()
    finally:
        service.close()


@pytest.mark.parametrize("change", ("source", "program"))
def test_compare_current_rejects_changed_game(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        basis = review_basis(review)
        assert isinstance(basis, EditBasis)
        assert review.stamp is not None
        if change == "source":
            source = session.folder / review.stamp.sources[0].path
            source.write_bytes(source.read_bytes() + b"changed")
        else:
            (session.folder / "synthetic.exe").write_bytes(b"synthetic program")
        result = session.compare_current(review, frozenset(), basis)
        assert isinstance(result, PrepareRefusal)
        assert result.kind is RefusalKind.GAME_CHANGED
    finally:
        service.close()


def test_compare_current_reports_audio_staleness_and_unknown_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        basis = review_basis(review)
        assert isinstance(basis, EditBasis)
        set_content_settings(
            service.app_root,
            review.content_id,
            ContentSettings(audio=AudioOverrides(before_ms=100)),
        )
        result = session.compare_current(review, frozenset(), basis)
        assert result == (StaleReason.AUDIO_SETTINGS,)
        assert session.compare_current(
            review, frozenset(), replace(basis, edits=None)
        ) == (StaleReason.AUDIO_SETTINGS, StaleReason.EDITS_UNKNOWN)
    finally:
        service.close()


def test_compare_current_detects_newer_scan_and_ignores_unrelated_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        basis = review_basis(review)
        assert isinstance(basis, EditBasis)
        set_content_settings(
            service.app_root,
            review.content_id,
            ContentSettings(text_enabled=False),
        )
        assert session.compare_current(review, frozenset(), basis) == ()
        session.service._latest_source_fingerprints[review.scan.content_id] = {}
        assert session.compare_current(review, frozenset(), basis) == (
            StaleReason.SOURCE,
        )
    finally:
        service.close()


def test_compare_current_detects_changed_required_edits_and_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        basis = review_basis(review)
        assert isinstance(basis, EditBasis)
        assert review.classified
        entry_id = review.classified[0].occurrence.entry_id
        set_content_settings(
            service.app_root,
            review.content_id,
            ContentSettings(entry_preferences={entry_id: Preference.DISABLE}),
        )
        changed_edits = session.compare_current(review, frozenset(), basis)
        assert not isinstance(changed_edits, PrepareRefusal)
        assert StaleReason.EDITS_CHANGED in changed_edits
        set_content_settings(service.app_root, review.content_id, ContentSettings())

        original_assess = cast(
            Callable[..., LanguageAssessment],
            getattr(workflow_service, "assess_language"),
        )

        def changed_language(scan: ScanResult) -> LanguageAssessment:
            return original_assess(
                scan,
                segment_hints={scan.segments[0].id: "fr"},
            )

        monkeypatch.setattr(workflow_service, "assess_language", changed_language)
        changed_language_result = session.compare_current(review, frozenset(), basis)
        assert not isinstance(changed_language_result, PrepareRefusal)
        assert StaleReason.LANGUAGE in changed_language_result
    finally:
        service.close()


def test_compare_current_requires_restore_for_active_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        basis = review_basis(review)
        assert isinstance(basis, EditBasis)
        plan = make_plan(session.folder, tmp_path / "install-stage")
        make_installer(service.app_root).apply(session.folder, plan)
        result = session.compare_current(review, frozenset(), basis)
        assert isinstance(result, PrepareRefusal)
        assert result.kind is RefusalKind.RESTORE_FIRST
    finally:
        service.close()


def _changing_ids(review: Review) -> tuple[str, ...]:
    scope = scope_of(review)
    assert not isinstance(scope, PrepareRefusal)
    return scope.changing


def _staged_wavs(service: WorkflowService) -> list[Path]:
    return list((service.app_root / "prepared").rglob("*.wav"))


class _BitchRecognizer(FakeRecognizer):
    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        del samples, cancelled
        return Recognition("bitch", ("bitch",))


class _LongBitchRecognizer(_BitchRecognizer):
    max_clip_seconds = 2.0


class _FixedRangeAligner(FakeAligner):
    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        del samples, cancelled
        return tuple(WordTiming(word, 0.4, 0.6) for word in words)


class _UntimedWhenPositive(FakeAligner):
    """Leaves words untimed only in clips above zero; the other clip is timed."""

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        if float(samples.mean()) > 0:
            return tuple(WordTiming(word) for word in words)
        return super().align(samples, words, cancelled)


def _review_with_untimed_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[WorkflowService, GameSession, Review]:
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    write_wav(folder / "synthetic.wav", data=bytes(32000))
    write_wav(folder / "second.wav", data=bytes([255]) * 32000)
    pipe = speech_pipeline(_BitchRecognizer(), _UntimedWhenPositive())
    monkeypatch.setattr(
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        workflow_service, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    monkeypatch.setattr(
        workflow_service,
        "speech_analysis_signature",
        lambda *_args, **_kwargs: pipe.signature,
    )
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: True)
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service, session = helpers._open(tmp_path)
    review = session.scan()
    assert review.preview is not None
    assert review.stamp is not None
    assert review.speech is not None
    return service, session, review


def test_prepared_install_applies_and_changes_only_reported_ranges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(
        tmp_path, monkeypatch, extra=("second.wav",), program=True
    )
    try:
        originals = {
            name: (session.folder / name).read_bytes()
            for name in ("synthetic.wav", "second.wav")
        }
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            assert session.check_prepared(prepared) == ()
            assert prepared.plan.experimental is True
            assert prepared.plan.scope.lines_scanned == 2
            assert prepared.plan.scope.lines_changed == 2
            assert prepared.plan.scope.partial is False
            assert {line.destination for line in prepared.lines} == set(originals)
            make_installer(service.app_root).apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            for line in prepared.lines:
                before = originals[line.destination]
                after = (session.folder / line.destination).read_bytes()
                assert len(after) == len(before)
                changed = [
                    index
                    for index, (old, new) in enumerate(zip(before, after, strict=True))
                    if old != new
                ]
                assert changed
                data_start = before.index(b"data") + 8
                frame = line.pcm.frame_bytes
                allowed = [
                    (data_start + start * frame, data_start + end * frame)
                    for start, end in line.ranges
                ]
                assert all(
                    any(start <= index < end for start, end in allowed)
                    for index in changed
                )
        finally:
            prepared.close()
    finally:
        service.close()


def test_prepared_opus_install_is_quiet_and_restore_returns_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample_rate = 48000
    duration = 1.6
    time = np.arange(int(sample_rate * duration), dtype=np.float64) / sample_rate
    rng = np.random.default_rng(464)
    samples = (
        6000 * np.sin(2 * np.pi * 330 * time)
        + 2100 * np.sin(2 * np.pi * 660 * time)
        + 1200 * np.sin(2 * np.pi * 990 * time)
        + rng.normal(0, 180, len(time))
    )
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream: Any = container.add_stream("libopus", rate=sample_rate)
    stream.codec_context.layout = "mono"
    frame = av.AudioFrame.from_ndarray(
        np.clip(samples, -32768, 32767).astype(np.int16).reshape(1, -1),
        format="s16",
        layout="mono",
    )
    frame.sample_rate = sample_rate
    frame.pts = 0
    frame.time_base = Fraction(1, sample_rate)
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()

    pipe = speech_pipeline(_LongBitchRecognizer(), _FixedRangeAligner())
    monkeypatch.setattr(
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        workflow_service, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    monkeypatch.setattr(
        workflow_service,
        "speech_analysis_signature",
        lambda *_args, **_kwargs: pipe.signature,
    )
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: True)
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "synthetic.exe").write_bytes(b"synthetic program")
    source = folder / "synthetic.ogg"
    source.write_bytes(output.getvalue())
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service, session = helpers._open(tmp_path)
    original = source.read_bytes()
    try:
        review = session.scan()
        assert review.preview is not None
        assert review.stamp is not None
        assert review.speech is not None
        segment = review.scan.segments[0]
        assert segment.id == "ogg:synthetic.ogg"
        assert review.scan.audio[segment.id].native_encoding == "opus"

        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            assert len(prepared.plan.operations) == 1
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            installed = source.read_bytes()
            assert installed != original
            assert prepared.lines[0].destination == "synthetic.ogg"

            def decode(data: bytes) -> np.ndarray:
                reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
                try:
                    return np.frombuffer(b"".join(reader.blocks()), dtype=np.float32)
                finally:
                    reader.close()

            source_audio = decode(original)
            installed_audio = decode(installed)

            def ogg_packets(data: bytes) -> list[tuple[int, str]]:
                packets: list[tuple[int, str]] = []
                packet = bytearray()
                offset = 0
                while offset < len(data):
                    segment_count = data[offset + 26]
                    lacing_start = offset + 27
                    lacing = data[lacing_start : lacing_start + segment_count]
                    payload_start = lacing_start + segment_count
                    payload_offset = payload_start
                    for size in lacing:
                        packet.extend(data[payload_offset : payload_offset + size])
                        payload_offset += size
                        if size < 255:
                            packets.append(
                                (
                                    len(packet),
                                    f"0x{packet[0]:02x}" if packet else "empty",
                                )
                            )
                            packet.clear()
                    offset = payload_offset
                return packets

            def rms_100ms(audio: np.ndarray) -> str:
                return ",".join(
                    f"{float(np.sqrt(np.mean(audio[start : start + sample_rate // 10] ** 2))):.8g}"
                    for start in range(0, len(audio), sample_rate // 10)
                )

            line_preview = review.preview.line(segment.id)
            assert line_preview.audio is not None
            assert line_preview.audio.instruction is not None
            diag = "\n".join(
                (
                    f"ranges={prepared.lines[0].ranges!r}",
                    f"pcm={prepared.lines[0].pcm!r}",
                    f"cuts={line_preview.audio.instruction.cuts!r}",
                    f"audio_lengths source={len(source_audio)} "
                    f"installed={len(installed_audio)}",
                    f"rms_100ms_source={rms_100ms(source_audio)}",
                    f"rms_100ms_installed={rms_100ms(installed_audio)}",
                    f"ogg_packets_original={ogg_packets(original)!r}",
                    f"ogg_packets_installed={ogg_packets(installed)!r}",
                    f"sha256_original={hashlib.sha256(original).hexdigest()}",
                    f"av_version={av.__version__} "
                    f"processor={platform.processor()!r} "
                    f"machine={platform.machine()!r}",
                )
            )
            raise AssertionError(diag)

            def rms(audio: np.ndarray, start: float, end: float) -> float:
                interval = audio[int(start * sample_rate) : int(end * sample_rate)]
                return float(np.sqrt(np.mean(interval**2)))

            assert rms(source_audio, 0.4, 0.6) > 0.05
            assert rms(installed_audio, 0.4, 0.6) < 0.01
            source_after = rms(source_audio, 1.35, 1.55)
            installed_after = rms(installed_audio, 1.35, 1.55)
            assert source_after > 0.05
            assert installed_after > 0.05
            report = installer.restore(session.folder)
            assert report.complete
            assert source.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_excluded_line_is_not_planned_and_its_file_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(
        tmp_path, monkeypatch, extra=("second.wav",), program=True
    )
    try:
        excluded = next(
            segment.id
            for segment in review.scan.segments
            if segment.id.endswith("second.wav")
        )
        original = (session.folder / "second.wav").read_bytes()
        prepared = session.prepare(review, exclude=frozenset({excluded}))
        assert isinstance(prepared, PreparedInstall)
        try:
            assert prepared.excluded == frozenset({excluded})
            assert prepared.plan.scope.excluded == (excluded,)
            assert prepared.plan.scope.lines_scanned == 2
            assert prepared.plan.scope.lines_changed == 1
            assert prepared.plan.scope.partial is True
            assert [item.destination for item in prepared.plan.operations] == [
                "synthetic.wav"
            ]
            make_installer(service.app_root).apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert (session.folder / "second.wav").read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_untimed_word_blocks_its_line_until_excluded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review_with_untimed_line(tmp_path, monkeypatch)
    try:
        blocked = next(
            segment.id
            for segment in review.scan.segments
            if segment.id.endswith("second.wav")
        )
        refusal = session.prepare(review)
        assert refusal == PrepareRefusal(
            RefusalKind.LINES_BLOCKED,
            lines=(BlockedLine(blocked, (LineBlock.UNALIGNED,)),),
        )
        assert _staged_wavs(service) == []
        staging = service.app_root / "prepared" / "staging"
        assert not staging.exists() or list(staging.iterdir()) == []

        prepared = session.prepare(review, exclude=frozenset({blocked}))
        assert isinstance(prepared, PreparedInstall)
        try:
            assert prepared.excluded == frozenset({blocked})
            assert [item.destination for item in prepared.plan.operations] == [
                "synthetic.wav"
            ]
            assert session.check_prepared(prepared) == ()
        finally:
            prepared.close()
    finally:
        service.close()


def test_failed_line_refuses_and_removes_all_staged_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch, extra=("second.wav",))
    try:
        failing_line = _changing_ids(review)[1]
        real_write = write_censored_wav
        calls: list[Path] = []

        def fail_second(
            source: Path,
            staged: Path,
            instruction: AudioInstruction,
            *,
            fingerprint: SourceFingerprint,
            pcm: PCMFormat,
            cancelled: Callable[[], bool],
        ) -> SourceFingerprint:
            calls.append(staged)
            if len(calls) == 2:
                raise UnsupportedFormat("synthetic second-file failure")
            return real_write(
                source,
                staged,
                instruction,
                fingerprint=fingerprint,
                pcm=pcm,
                cancelled=cancelled,
            )

        monkeypatch.setattr(prepare_module, "write_censored_wav", fail_second)
        refusal = session.prepare(review)
        assert refusal == PrepareRefusal(
            RefusalKind.LINE_FAILED,
            line=failing_line,
            cause=LineFailure.UNSUPPORTED_LAYOUT,
            detail="synthetic second-file failure",
        )
        assert _staged_wavs(service) == []
        assert list((service.app_root / "prepared" / "staging").iterdir()) == []
    finally:
        service.close()


def test_cancelled_preparation_raises_and_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        with pytest.raises(WorkflowCancelled):
            session.prepare(review, cancelled=lambda: True)
        assert _staged_wavs(service) == []
        assert list((service.app_root / "prepared" / "staging").iterdir()) == []
    finally:
        service.close()


def test_insufficient_space_is_refused_before_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:

        def full(*_args: object, **_kwargs: object) -> NoReturn:
            raise InsufficientSpace("synthetic full disk")

        monkeypatch.setattr(prepare_module, "preflight", full)
        assert session.prepare(review) == PrepareRefusal(
            RefusalKind.NOT_ENOUGH_SPACE, detail="synthetic full disk"
        )
        assert _staged_wavs(service) == []
    finally:
        service.close()


def test_audio_change_before_prepare_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        set_content_settings(
            service.app_root,
            review.content_id,
            ContentSettings(audio=AudioOverrides(before_ms=100)),
        )
        assert session.prepare(review) == PrepareRefusal(
            RefusalKind.STALE, stale=(StaleReason.AUDIO_SETTINGS,)
        )
        assert _staged_wavs(service) == []
    finally:
        service.close()


def test_audio_change_after_prepare_is_reported_by_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            set_content_settings(
                service.app_root,
                review.content_id,
                ContentSettings(audio=AudioOverrides(before_ms=100)),
            )
            assert session.check_prepared(prepared) == (StaleReason.AUDIO_SETTINGS,)
        finally:
            prepared.close()
    finally:
        service.close()


def test_game_change_after_prepare_is_reported_by_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            source = session.folder / "synthetic.wav"
            source.write_bytes(source.read_bytes() + b"changed")
            assert session.check_prepared(prepared) == PrepareRefusal(
                RefusalKind.GAME_CHANGED
            )
        finally:
            prepared.close()
    finally:
        service.close()


def test_same_size_game_change_with_kept_times_is_refused_by_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            target = session.folder / "synthetic.wav"
            info = target.stat()
            changed = bytearray(target.read_bytes())
            changed[-1] ^= 0xFF
            target.write_bytes(bytes(changed))
            os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))
            assert target.stat().st_size == info.st_size
            assert target.stat().st_mtime_ns == info.st_mtime_ns
            expected = snapshot(session.folder)
            with pytest.raises(InstallationError, match="changed since scan"):
                make_installer(service.app_root).apply(
                    session.folder,
                    prepared.plan,
                    confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
                )
            assert snapshot(session.folder) == expected
            assert target.read_bytes() == bytes(changed)
        finally:
            prepared.close()
    finally:
        service.close()


def test_close_removes_staged_files_and_can_repeat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch)
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        staged = [item.staged for item in prepared.plan.operations]
        assert staged
        assert all(path.exists() for path in staged)
        prepared.close()
        assert not any(path.exists() for path in staged)
        assert list((service.app_root / "prepared" / "staging").iterdir()) == []
        prepared.close()
    finally:
        service.close()


def test_prepare_after_apply_requires_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _review(tmp_path, monkeypatch, program=True)
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        make_installer(service.app_root).apply(
            session.folder,
            prepared.plan,
            confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
        )
        prepared.close()
        refusal = session.prepare(review)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.RESTORE_FIRST
    finally:
        service.close()
