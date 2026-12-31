"""Pure preparation-scope contract checks."""

from dataclasses import replace
from pathlib import Path
from typing import Callable, cast

import pytest

from muteinous.core.filtering.audio_edits import (
    AudioPlanStatus,
    BlockedTarget,
    BlockReason,
)
from muteinous.core.filtering.language import CoverageStatus
from muteinous.core.preview import LinePreview, PreviewService
from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    BlockedLine,
    LineBlock,
    PrepareRefusal,
    RefusalKind,
    WarningKind,
    scope_of,
)
from muteinous.workflow.service import Review, WorkflowService
from tests.integration.cli import test_diagnose as shared
from tests.integration.workflow import test_service as helpers

pytestmark = pytest.mark.portable


def _review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[WorkflowService, Review]:
    helpers._speech(tmp_path, monkeypatch, "bitch")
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
    return service, review


def test_ready_line_is_listed_as_changing_and_missing_stamp_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, review = _review(tmp_path, monkeypatch)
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
    service, review = _review(tmp_path, monkeypatch)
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
    service, review = _review(tmp_path, monkeypatch)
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
