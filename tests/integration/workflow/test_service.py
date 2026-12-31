"""Workflow-service saved-evidence contract checks."""

import gc
import threading
import time
import weakref
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from muteinous.core.filtering.judgment import (
    ContextJudge,
    JudgeRequest,
    JudgmentCancelled,
)
from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.core.filtering.settings import AudioSettings, ContentSettings
from muteinous.core.preview import LinePreview
from muteinous.core.scan import ScanResult
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.core.speech.stages import Recognition
from muteinous.infrastructure.inference.context_judge import (
    JudgeAdapter,
)
from muteinous.infrastructure.inference.models import (
    ModelStore,
    ResolvedModel,
    SetupBlocker,
)
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation.plan import AddFile, InstallPlan, ReplaceFile
from muteinous.infrastructure.installation.scope import InstallScope
from muteinous.infrastructure.installation.survey import stamp_game
from muteinous.infrastructure.persistence.censorship_settings import (
    set_content_settings,
)
from muteinous.infrastructure.persistence.contextual_overrides import load_overrides
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.workflow import service as workflow_service
from muteinous.workflow.choices import ChoiceRequest
from muteinous.workflow.events import (
    FilteringFinished,
    Problem,
    ProblemKind,
    SpeechFinished,
)
from muteinous.workflow.service import (
    GameSession,
    Review,
    WorkflowCancelled,
    WorkflowService,
)
from tests.integration.cli import test_diagnose as shared
from tests.integration.cli import test_diagnose_saved as saved_shared
from tests.integration.installation.helpers import make_installer
from tests.support.context_judge import FakeJudge
from tests.support.scanning import write_wav
from tests.support.speech import FakeRecognizer, speech_pipeline

pytestmark = pytest.mark.portable


@pytest.fixture
def installed_fake_judge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> JudgeAdapter:
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    return factory(tmp_path, monkeypatch)


def _open(tmp_path: Path) -> tuple[WorkflowService, GameSession]:
    service = WorkflowService(tmp_path / "app", tmp_path / "models", tmp_path / "tools")
    return service, service.open(tmp_path / "synthetic-installation")


def _speech(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str = "synthetic words"
) -> object:
    recognizer = saved_shared._setup(tmp_path, monkeypatch, text)
    pipe = speech_pipeline(recognizer)
    monkeypatch.setattr(
        workflow_service,
        "speech_analysis_signature",
        lambda *_args, **_kwargs: pipe.signature,
    )
    return recognizer


def _install_speech(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recognizer: FakeRecognizer,
) -> None:
    pipe = speech_pipeline(recognizer)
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
    folder.mkdir(exist_ok=True)
    write_wav(folder / "synthetic.wav", data=bytes(32000))


def test_review_reuses_scan_results_and_does_not_load_models(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    _speech(tmp_path, monkeypatch, "bitch")
    build = getattr(workflow_service, "build_speech_pipeline")
    builds = 0

    def counted_build(plan: SpeechPlan, store: ModelStore, threads: int = 1) -> object:
        nonlocal builds
        builds += 1
        return build(plan, store, threads=threads)

    monkeypatch.setattr(
        workflow_service,
        "build_speech_pipeline",
        counted_build,
    )
    service, session = _open(tmp_path)
    try:
        first = session.scan()
        assert first.stamp is not None
        expected_sources = sorted(
            {str(asset).split("::", 1)[0] for asset in first.scan.fingerprints}
        )
        assert first.stamp == stamp_game(session.folder, expected_sources)
        build_count = builds
        adapter = installed_fake_judge
        monkeypatch.setattr(
            workflow_service,
            "phi4_mini_adapter",
            lambda: replace(
                adapter, load=lambda *_args: pytest.fail("review loaded judge")
            ),
        )
        view = session.review()
        assert view is not None
        assert view.from_saved and view.pending == ()
        assert view.stamp == first.stamp
        assert view.model_classified == first.model_classified
        assert builds == build_count
        events: list[object] = []
        second = session.scan(observer=events.append)
        assert second.speech is not None
        assert next(e for e in events if isinstance(e, SpeechFinished)).recognized == 0
        assert next(e for e in events if isinstance(e, FilteringFinished)).judged == 0
        source = session.folder / expected_sources[0]
        source.write_bytes(source.read_bytes() + b"changed after scan")
        unchanged_stamp = session.review()
        assert unchanged_stamp is not None
        assert unchanged_stamp.stamp == second.stamp
    finally:
        service.close()


def test_unavailable_game_stamp_does_not_prevent_saved_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _speech(tmp_path, monkeypatch)
    monkeypatch.setattr(
        workflow_service,
        "survey_game",
        lambda _root: (_ for _ in ()).throw(OSError("synthetic survey failure")),
    )
    service, session = _open(tmp_path)
    try:
        events: list[object] = []
        review = session.scan(observer=events.append)
        assert "scan results" in review.saved
        assert review.stamp is None
        assert any(
            isinstance(event, Problem)
            and event.kind is ProblemKind.GAME_STAMP_UNAVAILABLE
            for event in events
        )
        saved = session.review()
        assert saved is not None
        assert saved.stamp is None
    finally:
        service.close()


def test_saved_scan_without_stamp_remains_unstamped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _speech(tmp_path, monkeypatch)
    service, session = _open(tmp_path)
    try:
        scanned = session.scan()
        assert session.persistence is not None
        monkeypatch.setattr(
            session.persistence,
            "load_stamped_scan",
            lambda _configuration: (scanned.scan, None),
        )
        loaded = session.review()
        assert loaded is not None
        assert loaded.stamp is None
    finally:
        service.close()


def test_invalid_saved_stamp_reports_problem_and_keeps_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _speech(tmp_path, monkeypatch)
    service, session = _open(tmp_path)
    try:
        scanned = session.scan()
        assert session.persistence is not None
        monkeypatch.setattr(
            session.persistence,
            "load_stamped_scan",
            lambda _configuration: (scanned.scan, b"invalid stamp"),
        )
        events: list[object] = []
        loaded = session.review(observer=events.append)
        assert loaded is not None
        assert loaded.scan == scanned.scan
        assert loaded.stamp is None
        assert any(
            isinstance(event, Problem)
            and event.kind is ProblemKind.GAME_STAMP_UNAVAILABLE
            for event in events
        )
    finally:
        service.close()


def test_mixed_case_sources_keep_saved_stamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _speech(tmp_path, monkeypatch)
    folder = tmp_path / "synthetic-installation"
    write_wav(folder / "B.wav", data=bytes(32000))
    write_wav(folder / "a.wav", data=bytes(32000))
    service, session = _open(tmp_path)
    try:
        scanned = session.scan()
        loaded = session.review()
        assert loaded is not None
        assert loaded.stamp == scanned.stamp
        assert scanned.stamp is not None
        assert {item.path for item in scanned.stamp.sources} >= {"B.wav", "a.wav"}
    finally:
        service.close()


def test_apply_rescan_preserves_workflow_speech_edits_and_original_preview(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    _speech(tmp_path, monkeypatch, "bitch")
    service, session = _open(tmp_path)
    try:
        before = session.scan()
        assert before.speech is not None
        judged_before = session.judge()
        assert judged_before is not None
        assert judged_before.speech is not None
        assert judged_before.preview is not None
        assert judged_before.scan.segments
        segment = judged_before.scan.segments[0]
        before_line = judged_before.preview.line(segment.id)
        assert {
            segment_id: analysis.transcript
            for segment_id, analysis in before.speech.analyses.items()
        } == {
            segment_id: analysis.transcript
            for segment_id, analysis in judged_before.speech.analyses.items()
        }
        before_audio = _workflow_preview_bytes(
            session, judged_before, before_line, tmp_path / "preview-before"
        )

        game = session.folder
        (game / "game.exe").touch()
        staging = tmp_path / "staging"
        staging.mkdir()
        replacement = staging / "replacement.wav"
        write_wav(replacement, data=bytes([1]) * 32000)
        added = staging / "added.wav"
        write_wav(added, data=bytes([2]) * 32000)
        make_installer(service.app_root).apply(
            game,
            InstallPlan(
                EditBasis(
                    judged_before.content_id,
                    "a" * 64,
                    "b" * 64,
                    "c" * 64,
                    "d" * 64,
                    {},
                ),
                AudioSettings(),
                (
                    ReplaceFile(
                        "synthetic.wav",
                        replacement,
                        fingerprint_file(replacement),
                        fingerprint_file(game / "synthetic.wav"),
                    ),
                    AddFile("mods/added.wav", added, fingerprint_file(added)),
                ),
                False,
                stamp_game(game, ("synthetic.wav",)),
                InstallScope((), 0, 0, 0, (), 0, 0, 0),
            ),
        )

        after = session.scan()
        judged_after = session.judge()
        assert judged_after is not None
        assert judged_after.speech is not None
        assert judged_after.preview is not None
        assert judged_after.scan.segments == judged_before.scan.segments
        assert judged_after.scan.fingerprints == judged_before.scan.fingerprints
        assert after.scan.segments == before.scan.segments
        assert after.scan.fingerprints == before.scan.fingerprints
        assert judged_after.speech.analyses == judged_before.speech.analyses
        assert {
            segment_id: analysis.transcript
            for segment_id, analysis in judged_after.speech.analyses.items()
        } == {
            segment_id: analysis.transcript
            for segment_id, analysis in judged_before.speech.analyses.items()
        }
        assert "mods/added.wav" not in {
            str(asset) for asset in judged_after.scan.fingerprints
        }
        after_line = judged_after.preview.line(segment.id)
        assert after_line.audio == before_line.audio
        after_audio = _workflow_preview_bytes(
            session, judged_after, after_line, tmp_path / "preview-after"
        )
        assert after_audio == before_audio
        assert after.speech is not None
    finally:
        service.close()


def _workflow_preview_bytes(
    session: GameSession, review: Review, line: LinePreview, scratch: Path
) -> bytes:
    assert review.preview is not None
    with review.preview.open_audio(line, session.originals(review, scratch)) as audio:
        return b"".join(audio.blocks)


def test_review_rejects_stale_reader_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _speech(tmp_path, monkeypatch, "bitch")
    service, session = _open(tmp_path)
    try:
        session.scan()
        monkeypatch.setattr(workflow_service, "READER_REVISION", "different-reader")
        events: list[object] = []
        assert session.review(observer=events.append) is None
        assert any(
            isinstance(e, Problem) and e.kind is ProblemKind.SAVED_RESULTS_OUTDATED
            for e in events
        )
    finally:
        service.close()


def test_review_rejects_old_scan_embedded_in_saved_speech(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _speech(tmp_path, monkeypatch)
    service, session = _open(tmp_path)
    try:
        session.scan()
        persistence = session.persistence
        assert persistence is not None
        load_speech = persistence.load_speech

        def old_embedded_scan(
            signature: AnalysisSignature, scan_configuration: str
        ) -> tuple[ScanResult, SpeechScanResult] | None:
            result = load_speech(signature, scan_configuration)
            assert result is not None
            speech_scan, speech = result
            return replace(speech_scan, reader_revision=-1), speech

        monkeypatch.setattr(persistence, "load_speech", old_embedded_scan)
        view = session.review()
        assert view is not None and view.speech is None
    finally:
        service.close()


def test_changed_source_does_not_show_old_transcript_after_failed_planning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _speech(tmp_path, monkeypatch)
    service, session = _open(tmp_path)
    try:
        session.scan()
        write_wav(
            tmp_path / "synthetic-installation" / "synthetic.wav",
            data=bytes([1]) * 32000,
        )
        monkeypatch.setattr(
            workflow_service,
            "plan_speech_analysis",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(
                SetupBlocker("planning failed")
            ),
        )
        session.scan()
        view = session.review()
        assert view is not None
        assert view.speech is not None
        assert view.scan.segments
        segment_id = view.scan.segments[0].id
        assert segment_id not in view.speech.analyses
    finally:
        service.close()


def test_per_content_settings_recalculate_and_judge_saved_speech(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    _speech(tmp_path, monkeypatch, "bitch")
    service, session = _open(tmp_path)
    try:
        session.scan()
        set_content_settings(
            tmp_path / "app",
            session.content_id,
            ContentSettings(regions=frozenset({"us", "ca"})),
        )
        pending = session.review()
        assert pending is not None and pending.pending
        monkeypatch.setattr(
            workflow_service,
            "build_speech_pipeline",
            lambda *_args, **_kwargs: pytest.fail("judge rebuilt speech pipeline"),
        )
        events: list[object] = []
        judged = session.judge(observer=events.append)
        assert judged is not None and judged.speech is not None
        filtering = next(e for e in events if isinstance(e, FilteringFinished))
        assert filtering.judged > 0
        current = session.review()
        assert current is not None and not current.pending
    finally:
        service.close()


def test_set_choices_refuses_review_when_settings_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _speech(tmp_path, monkeypatch, "bitch")
    service, session = _open(tmp_path)
    try:
        session.scan()
        view = session.review()
        assert view is not None
        set_content_settings(
            tmp_path / "app",
            session.content_id,
            ContentSettings(regions=frozenset({"us", "ca"})),
        )

        result = session.set_choices(view, ChoiceRequest(("deadbeef",), (), ()))

        assert result.problems == (
            Problem(ProblemKind.REVIEW_OUTDATED, "settings changed"),
        )
        assert result.saved == ()
        fresh = session.review()
        assert fresh is not None
        assert load_overrides(tmp_path / "app") == ()
        assert not fresh.saved
    finally:
        service.close()


def test_set_choices_refuses_review_after_other_session_rescans_changed_sound(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _speech(tmp_path, monkeypatch, "bitch")
    service, first = _open(tmp_path)
    try:
        first.scan()
        old_review = first.review()
        assert old_review is not None
        folder = tmp_path / "synthetic-installation"
        write_wav(folder / "synthetic.wav", data=bytes([1]) * 32000)

        second = service.open(folder)
        second.scan()

        result = first.set_choices(old_review, ChoiceRequest(("deadbeef",), (), ()))

        assert result.problems == (
            Problem(ProblemKind.REVIEW_OUTDATED, "game files changed"),
        )
        assert result.saved == ()
        assert load_overrides(tmp_path / "app") == ()
    finally:
        service.close()


def test_cancel_recognition_publishes_no_speech_then_later_scan_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()
    cancelled = threading.Event()

    class WaitingRecognizer(FakeRecognizer):
        def recognize(self, samples: object, _cancelled: object) -> Recognition:
            del samples
            started.set()
            if not cancelled.wait(5):
                raise AssertionError("recognition was not cancelled")
            return Recognition("bitch", ("bitch",))

    _install_speech(tmp_path, monkeypatch, WaitingRecognizer())
    service, session = _open(tmp_path)
    try:
        errors: list[BaseException] = []

        def scan() -> None:
            try:
                session.scan(cancelled=cancelled.is_set)
            except BaseException as error:
                errors.append(error)

        worker = threading.Thread(target=scan)
        worker.start()
        assert started.wait(5)
        cancelled.set()
        worker.join(5)
        assert not worker.is_alive()
        assert len(errors) == 1 and isinstance(errors[0], WorkflowCancelled)
        view = session.review()
        assert view is not None and view.speech is None
        assert session.scan().speech is not None
    finally:
        service.close()


def test_cancel_judging_keeps_speech_without_filtering_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    _speech(tmp_path, monkeypatch, "bitch")
    started = threading.Event()
    cancelled = threading.Event()

    class WaitingJudge(FakeJudge):
        def judge(
            self, request: JudgeRequest, is_cancelled: Callable[[], bool]
        ) -> float:
            del request
            started.set()
            end = time.monotonic() + 5
            while not is_cancelled() and time.monotonic() < end:
                time.sleep(0.005)
            if not is_cancelled():
                raise AssertionError("judging was not cancelled")
            raise JudgmentCancelled()

    adapter = installed_fake_judge
    monkeypatch.setattr(
        workflow_service,
        "phi4_mini_adapter",
        lambda: replace(
            adapter,
            load=lambda _resolved: WaitingJudge(0.9, adapter.identity),
        ),
    )
    service, session = _open(tmp_path)
    try:
        errors: list[BaseException] = []

        def scan() -> None:
            try:
                session.scan(cancelled=cancelled.is_set)
            except BaseException as error:
                errors.append(error)

        worker = threading.Thread(target=scan)
        worker.start()
        assert started.wait(5)
        cancelled.set()
        worker.join(5)
        assert not worker.is_alive()
        assert len(errors) == 1 and isinstance(errors[0], WorkflowCancelled)
        view = session.review()
        assert started.is_set()
        assert view is not None and view.speech is not None and view.pending
    finally:
        service.close()


def test_missing_speech_model_reports_not_run_and_saves_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: True)
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    write_wav(folder / "synthetic.wav", data=bytes(32000))
    service, session = _open(tmp_path)
    try:
        events: list[object] = []
        view = session.scan(observer=events.append)
        assert view.speech is None
        assert any(
            isinstance(e, Problem) and e.kind is ProblemKind.SPEECH_NOT_RUN
            for e in events
        )
        assert "scan results" in view.saved
    finally:
        service.close()


def test_missing_judge_keeps_speech_and_reports_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _speech(tmp_path, monkeypatch, "bitch")
    service, session = _open(tmp_path)
    try:
        view = session.scan()
        assert view.judge_available is False
        assert "speech results" in view.saved
        assert "judge decisions" not in view.saved
        current = session.review()
        assert current is not None and current.pending
    finally:
        service.close()


def test_previous_judge_is_released_before_next_pipeline_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    _speech(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    refs: list[weakref.ReferenceType[object]] = []
    builds = 0
    adapter = installed_fake_judge
    original_pipeline = getattr(workflow_service, "build_speech_pipeline")
    signature = speech_pipeline().signature

    def load(_resolved: ResolvedModel) -> ContextJudge:
        from tests.support.context_judge import FakeJudge

        judge = FakeJudge(0.9, adapter.identity)
        refs.append(weakref.ref(judge))
        return judge

    monkeypatch.setattr(
        workflow_service, "phi4_mini_adapter", lambda: replace(adapter, load=load)
    )

    def build(plan: SpeechPlan, store: ModelStore, threads: int = 1) -> object:
        nonlocal builds
        builds += 1
        if refs:
            gc.collect()
            assert refs[-1]() is None
        return original_pipeline(plan, store, threads=threads)

    monkeypatch.setattr(workflow_service, "build_speech_pipeline", build)
    monkeypatch.setattr(
        workflow_service,
        "speech_analysis_signature",
        lambda *_args, **_kwargs: signature,
    )
    service, session = _open(tmp_path)
    try:
        first = session.scan()
        assert first.evaluation is not None
        del first
        first_builds = builds
        write_wav(folder / "synthetic.wav", data=bytes([1]) * 32000)
        session.scan()
        assert builds > first_builds
        assert refs
        assert refs[-1]() is None
    finally:
        service.close()


def test_set_choices_keep_and_reset_model_answer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    _speech(tmp_path, monkeypatch, "bitch")
    service, session = _open(tmp_path)
    try:
        view = session.scan()
        assert (
            view.evaluation is not None and view.evaluation.classification.occurrences
        )
        input_sha = view.evaluation.result.occurrences[0].input_sha256
        assert input_sha is not None
        identifier = input_sha[:12]
        kept = session.set_choices(view, ChoiceRequest((), (identifier,), ()))
        assert kept.application is not None
        current = session.review()
        assert current is not None and current.application == kept.application
        reset = session.set_choices(kept, ChoiceRequest((), (), (identifier,)))
        assert reset.application is not None
        assert reset.application.classified == reset.model_classified
    finally:
        service.close()


def test_judge_reports_filtering_publication_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    _speech(tmp_path, monkeypatch)
    service, session = _open(tmp_path)
    try:
        session.scan()
        persistence = session.persistence
        assert persistence is not None
        monkeypatch.setattr(
            persistence,
            "publish_filtering",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(
                StorageError("synthetic publication failure")
            ),
        )
        events: list[object] = []
        session.judge(observer=events.append)
        assert any(
            isinstance(event, Problem) and event.kind is ProblemKind.FILTERING_NOT_SAVED
            for event in events
        )
    finally:
        service.close()
