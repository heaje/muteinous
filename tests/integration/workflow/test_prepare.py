"""Pure preparation-scope contract checks."""

import io
import os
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
from muteinous.plugins.video_games.formats.audio.mp3 import MP3_FORMAT
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.audio.wav_writer import write_censored_wav
from muteinous.plugins.video_games.formats.containers.pak import (
    copy_entry,
    read_directory,
)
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
from tests.support.pak import PakFixtureEntry, build_pak
from tests.support.scanning import write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.upk import build_upk, synthetic_ogg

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


def _open_ogg_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, original: bytes
) -> tuple[WorkflowService, GameSession, Path]:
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
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "synthetic.exe").write_bytes(b"synthetic program")
    source = folder / "synthetic.ogg"
    source.write_bytes(original)
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service, session = helpers._open(tmp_path)
    return service, session, source


def _decode_ogg(data: bytes) -> np.ndarray:
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        return np.frombuffer(b"".join(reader.blocks()), dtype=np.float32)
    finally:
        reader.close()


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
        for encoding in ("wav-ms-adpcm", "wav-ima-adpcm"):
            metadata = dict(review.scan.audio)
            metadata[sid] = replace(metadata[sid], native_encoding=encoding)
            supported = replace(review, scan=replace(review.scan, audio=metadata))
            accepted = scope_of(supported)
            assert not isinstance(accepted, PrepareRefusal)
            assert sid in accepted.changing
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


class _EarlyRangeAligner(FakeAligner):
    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        del samples, cancelled
        return tuple(WordTiming(word, 0.0, 0.1) for word in words)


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
    samples *= ((time >= 0.2) & (time < 0.78)) | ((time >= 1.0) & (time < 1.6))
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

    service, session, source = _open_ogg_session(
        tmp_path, monkeypatch, output.getvalue()
    )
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

            source_audio = _decode_ogg(original)
            installed_audio = _decode_ogg(installed)

            line_preview = review.preview.line(segment.id)
            assert line_preview.audio is not None
            assert line_preview.audio.instruction is not None
            instruction = line_preview.audio.instruction
            assert len(prepared.lines[0].ranges) == len(instruction.cuts)

            def rms(audio: np.ndarray, start: int, end: int) -> float:
                interval = audio[start:end]
                return float(np.sqrt(np.mean(interval**2)))

            for cut in instruction.cuts:
                start = int(cut.word_start * sample_rate)
                end = int(cut.word_end * sample_rate)
                assert rms(source_audio, start, end) > 0.05
                assert rms(installed_audio, start, end) < 0.01

            edge_allowance = sample_rate * 15 // 1000
            block_size = sample_rate // 50
            for start in range(0, len(source_audio) - block_size + 1, block_size):
                end = start + block_size
                if any(
                    start < cut_end + edge_allowance
                    and end > cut_start - edge_allowance
                    for cut_start, cut_end in prepared.lines[0].ranges
                ):
                    continue
                source_block = source_audio[start:end]
                installed_block = installed_audio[start:end]
                source_level = rms(source_block, 0, len(source_block))
                if source_level < 0.01:
                    continue
                installed_level = rms(installed_block, 0, len(installed_block))
                assert 0.5 <= installed_level / source_level <= 2.0
                noise = source_block - installed_block
                snr = 10 * np.log10(
                    np.mean(source_block**2) / max(np.mean(noise**2), 1e-20)
                )
                assert snr > 10
            report = installer.restore(session.folder)
            assert report.complete
            assert source.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_prepared_vorbis_install_is_quiet_and_restore_returns_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = synthetic_ogg(frames=48000 * 2)
    service, session, source = _open_ogg_session(tmp_path, monkeypatch, original)
    try:
        review = session.scan()
        assert review.preview is not None
        assert review.stamp is not None
        assert review.speech is not None
        segment = review.scan.segments[0]
        assert segment.id == "ogg:synthetic.ogg"
        assert review.scan.audio[segment.id].native_encoding == "vorbis"

        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            installed = source.read_bytes()
            assert installed != original
            assert prepared.lines[0].destination == "synthetic.ogg"
            source_audio = _decode_ogg(original).reshape(-1, 2)
            installed_audio = _decode_ogg(installed).reshape(-1, 2)
            assert source_audio.shape == installed_audio.shape
            ranges = prepared.lines[0].ranges
            for start, end in ranges:
                assert np.any(source_audio[start:end] != 0)
                assert np.all(installed_audio[start:end] == 0)

            unaffected = np.ones(len(source_audio), dtype=bool)
            frame_indices = np.arange(len(source_audio))
            for start, end in ranges:
                unaffected &= (frame_indices < start - 2048) | (
                    frame_indices >= end + 2048
                )
            assert np.any(unaffected)
            assert np.array_equal(source_audio[unaffected], installed_audio[unaffected])
            report = installer.restore(session.folder)
            assert report.complete
            assert source.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def _open_upk_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, package: bytes
) -> tuple[WorkflowService, GameSession, Path]:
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
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "synthetic.exe").write_bytes(b"synthetic program")
    source = folder / "synthetic.upk"
    source.write_bytes(package)
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    monkeypatch.setattr(
        workflow_service, "phi4_mini_adapter", lambda: factory(tmp_path, monkeypatch)
    )
    service, session = helpers._open(tmp_path)
    return service, session, source


def test_prepared_upk_install_is_quiet_and_restore_returns_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = build_upk(synthetic_ogg(frames=48000 * 2))
    service, session, source = _open_upk_session(tmp_path, monkeypatch, original)
    try:
        review = session.scan()
        assert review.preview is not None and review.stamp is not None
        assert review.speech is not None
        segment = review.scan.segments[0]
        assert segment.id.startswith("upk:synthetic.upk::")
        assert review.scan.audio[segment.id].native_encoding == "vorbis"
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            installed = source.read_bytes()
            assert len(installed) == len(original)
            assert installed != original
            offset = original.index(b"OggS")
            decoded = _decode_ogg(
                installed[offset : offset + len(synthetic_ogg(frames=96000))]
            ).reshape(-1, 2)
            for start, end in prepared.lines[0].ranges:
                assert np.all(decoded[start:end] == 0)
            report = installer.restore(session.folder)
            assert report.complete
            assert source.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_compressed_upk_sound_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = build_upk(synthetic_ogg(frames=48000 * 2), compression="zlib")
    service, session, _source = _open_upk_session(tmp_path, monkeypatch, package)
    try:
        review = session.scan()
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert scope.changing == ()
        assert len(scope.blocked) == 1
        assert scope.blocked[0].reasons == (LineBlock.COMPRESSED_PACKAGE,)
    finally:
        service.close()


def _open_pak_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    package: bytes,
    *,
    signed: bool = False,
) -> tuple[WorkflowService, GameSession, Path]:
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
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "synthetic.exe").write_bytes(b"synthetic program")
    source = folder / "synthetic.pak"
    source.write_bytes(package)
    if signed:
        (folder / "synthetic.sig").write_bytes(b"signature")
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    monkeypatch.setattr(
        workflow_service, "phi4_mini_adapter", lambda: factory(tmp_path, monkeypatch)
    )
    service, session = helpers._open(tmp_path)
    return service, session, source


def test_prepared_pak_mod_install_and_restore_preserve_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_ogg = synthetic_ogg(frames=48000 * 2)
    original = build_pak((PakFixtureEntry("Sounds/synthetic.ogg", original_ogg),))
    service, session, source = _open_pak_session(tmp_path, monkeypatch, original)
    mod = source.with_name("synthetic_muteinous_999_P.pak")
    try:
        review = session.scan()
        assert review.preview is not None and review.stamp is not None
        assert review.speech is not None
        segment = review.scan.segments[0]
        assert segment.id == "pak:synthetic.pak::Sounds/synthetic.ogg"
        assert review.scan.audio[segment.id].native_encoding == "vorbis"
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert source.read_bytes() == original
            assert mod.is_file()
            directory = read_directory(io.BytesIO(mod.read_bytes()), mod.stat().st_size)
            item = next(
                entry
                for entry in directory.entries
                if entry.path == "Sounds/synthetic.ogg"
            )
            staged_audio = io.BytesIO()
            copy_entry(
                io.BytesIO(mod.read_bytes()), directory, item, staged_audio.write
            )
            decoded = _decode_ogg(staged_audio.getvalue()).reshape(-1, 2)
            for start, end in prepared.lines[0].ranges:
                assert np.all(decoded[start:end] == 0)
            report = installer.restore(session.folder)
            assert report.complete
            assert source.read_bytes() == original
            assert not mod.exists()
        finally:
            prepared.close()
    finally:
        service.close()


def test_signed_pak_sound_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = build_pak((PakFixtureEntry("Sounds/synthetic.ogg", synthetic_ogg()),))
    service, session, _source = _open_pak_session(
        tmp_path, monkeypatch, package, signed=True
    )
    try:
        review = session.scan()
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert scope.changing == ()
        assert len(scope.blocked) == 1
        assert scope.blocked[0].reasons == (LineBlock.SIGNED_PAK,)
    finally:
        service.close()


def test_prepared_lines_include_identical_sound_in_multiple_paks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ogg = synthetic_ogg(frames=48000 * 2)
    package = build_pak((PakFixtureEntry("Sounds/shared.ogg", ogg),))
    service, session, _source = _open_pak_session(tmp_path, monkeypatch, package)
    (session.folder / "patch.pak").write_bytes(package)
    try:
        review = session.scan()
        ids = {segment.id for segment in review.scan.segments}
        expected = {
            "pak:synthetic.pak::Sounds/shared.ogg",
            "pak:patch.pak::Sounds/shared.ogg",
        }
        assert expected <= ids
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            prepared_ids = {line.segment_id for line in prepared.lines}
            assert expected <= prepared_ids
            destination = prepared.lines[0].destination
            assert {line.destination for line in prepared.lines} == {destination}
            assert destination == "patch_muteinous_999_P.pak"
        finally:
            prepared.close()
    finally:
        service.close()


@pytest.mark.parametrize(
    ("codec", "container_format", "rate"),
    (
        ("adpcm_ms", "wav", 22050),
        ("adpcm_ima_wav", "wav", 22050),
        ("libmp3lame", "mp3", 44100),
    ),
)
def test_prepared_lossy_audio_install_is_quiet_and_restore_returns_original(
    codec: str,
    container_format: str,
    rate: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    duration = 1.6
    frame_samples = 1152 if codec == "libmp3lame" else 1024
    sample_count = int(rate * duration) // frame_samples * frame_samples
    time = np.arange(sample_count, dtype=np.float64) / rate
    samples = 9000 * np.sin(2 * np.pi * 330 * time) + 2400 * np.sin(
        2 * np.pi * 660 * time
    )
    output = io.BytesIO()
    container = av.open(output, mode="w", format=container_format)
    stream: Any = container.add_stream(codec, rate=rate)
    stream.layout = "mono"
    if codec == "libmp3lame":
        stream.bit_rate = 128000
        frame_format = "fltp"
    else:
        stream.codec_context.options = {"block_size": "512"}
        frame_format = "s16p" if codec == "adpcm_ima_wav" else "s16"
    for offset in range(0, sample_count, frame_samples):
        section = samples[offset : offset + frame_samples]
        if frame_format == "fltp":
            array = (section / 32768).astype(np.float32).reshape(1, -1)
        else:
            array = np.clip(section, -32768, 32767).astype(np.int16).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(array, format=frame_format, layout="mono")
        frame.sample_rate = rate
        frame.pts = offset
        frame.time_base = Fraction(1, rate)
        for packet in stream.encode(frame):
            container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()

    pipe = speech_pipeline(_LongBitchRecognizer(), _EarlyRangeAligner())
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
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "synthetic.exe").write_bytes(b"synthetic program")
    suffix = ".mp3" if codec == "libmp3lame" else ".wav"
    source = folder / f"synthetic{suffix}"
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
        assert (
            segment.id
            == f"{'mp3' if codec == 'libmp3lame' else 'wav'}:synthetic{suffix}"
        )
        expected_encoding = (
            "mp3"
            if codec == "libmp3lame"
            else ("wav-ms-adpcm" if codec == "adpcm_ms" else "wav-ima-adpcm")
        )
        assert review.scan.audio[segment.id].native_encoding == expected_encoding
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            assert len(prepared.plan.operations) == 1
            staged = prepared.plan.operations[0].staged
            assert staged.suffix == suffix
            assert staged.stat().st_size == len(original)

            def decode(data: bytes) -> np.ndarray:
                reader = (MP3_FORMAT if codec == "libmp3lame" else WAV_FORMAT).open(
                    io.BytesIO(data), len(data)
                )
                try:
                    dtype = "<f4" if codec == "libmp3lame" else "<i2"
                    return np.concatenate(
                        [
                            np.frombuffer(block, dtype=dtype).reshape(-1, 1)
                            for block in reader.blocks()
                        ]
                    )
                finally:
                    reader.close()

            before, after = decode(original), decode(staged.read_bytes())
            pcm = review.scan.audio[segment.id].pcm
            assert len(before) == len(after) == pcm.frames
            line_audio = review.preview.line(segment.id).audio
            assert line_audio is not None and line_audio.instruction is not None
            cut = line_audio.instruction.cuts[0]
            start = int(cut.word_start * rate)
            end = int(np.ceil(cut.word_end * rate))
            if codec != "libmp3lame":
                before = before.astype(np.float32) / 32768
                after = after.astype(np.float32) / 32768
            before_rms = float(np.sqrt(np.mean(before[start:end] ** 2)))
            after_rms = float(np.sqrt(np.mean(after[start:end] ** 2)))
            assert before_rms > 0.05
            assert after_rms < 0.05 * before_rms

            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert source.stat().st_size == len(original)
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
                RefusalKind.GAME_CHANGED, paths=("synthetic.wav",)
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
