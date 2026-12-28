from pathlib import Path

import pytest

from muteinous.core.filtering.judgment import ModelDecision, native_text_segment
from muteinous.core.filtering.overrides import apply_overrides, contextual_override
from muteinous.core.filtering.results import evaluate_filtering
from muteinous.infrastructure.jobs.queue import JobPlan, JobQueue
from muteinous.infrastructure.persistence.contextual_overrides import (
    load_overrides,
    set_override,
)
from muteinous.infrastructure.storage.bundles import ResultStore
from muteinous.infrastructure.storage.scan_persistence import ScanPersistence
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_judgment import setup_matcher

pytestmark = pytest.mark.portable


def test_restart_keeps_override_separate_from_filtering_bundle(tmp_path: Path) -> None:
    matcher = setup_matcher()
    source = {"line": {SourceAssetId("asset"): SourceFingerprint("source")}}
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), source
    )
    record = contextual_override(
        evaluation.result, evaluation.result.occurrences[0], censor=False
    )
    root = tmp_path / "store"
    root.mkdir()
    persistence = ScanPersistence(
        ResultStore(root, atomic_rename_supported=True),
        "synthetic",
        "source",
        "content",
    )
    queue = JobQueue(lambda _plan: None)
    try:
        job_id = queue.submit(
            JobPlan("synthetic", "filtering", "{}"), lambda _plan, _ctx: evaluation
        )
        assert queue.drain(5)
        persistence.publish_filtering(
            queue.snapshot(job_id),
            expected=persistence.filtering_selection(),
            is_current=lambda: True,
        )
    finally:
        queue.close()
    set_override(tmp_path / "user", record)
    restarted = ScanPersistence(
        ResultStore(root, atomic_rename_supported=True),
        "synthetic",
        "source",
        "content",
    )
    loaded = restarted.load_filtering(evaluation.result.signature)
    assert loaded == evaluation.result
    rerun = evaluate_filtering(
        FakeJudgeProvider(FakeJudge()),
        matcher.config,
        "content",
        (segment,),
        source,
        previous=loaded,
    )
    application = apply_overrides(rerun, load_overrides(tmp_path / "user"))
    effective = application.occurrences[0].effective.outcome
    original = loaded.occurrences[0].outcome
    assert isinstance(effective, ModelDecision) and effective.censor is False
    assert isinstance(original, ModelDecision) and original.censor is True
