"""Portable filtering bundle publication, restart and invalidation contracts."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest

from muteinous.core.filtering.effective import EffectiveConfiguration, resolve
from muteinous.core.filtering.judgment import (
    JudgeInferenceError,
    JudgeRequest,
    JudgeSegment,
    JudgeSetupBlocker,
    JudgeUnavailability,
    native_text_segment,
)
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.results import (
    FilteringEvaluation,
    FilteringResult,
    evaluate_filtering,
    filtering_signature,
)
from muteinous.core.filtering.settings import GlobalSettings, Preference
from muteinous.infrastructure.jobs.queue import (
    JobContext,
    JobPlan,
    JobQueue,
    JobSnapshot,
    JobState,
)
from muteinous.infrastructure.persistence.censorship_settings import (
    UserConfiguration,
    load_configuration,
    save_configuration,
)
from muteinous.infrastructure.storage._filesystem import StorageError, canonical_json
from muteinous.infrastructure.storage.bundles import ResultStore
from muteinous.infrastructure.storage.filtering_payloads import (
    decode_filtering,
    filtering_value,
)
from muteinous.infrastructure.storage.scan_persistence import ScanPersistence
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_judgment import setup_matcher

pytestmark = pytest.mark.portable


def _persistence(
    root: Path, *, source: str = "original", content: str = "synthetic"
) -> ScanPersistence:
    root.mkdir(parents=True, exist_ok=True)
    return ScanPersistence(
        ResultStore(root, atomic_rename_supported=True), "synthetic", source, content
    )


@contextmanager
def _queue() -> Iterator[JobQueue]:
    queue = JobQueue(lambda _plan: None)
    try:
        yield queue
    finally:
        queue.close()


def _sources(
    fingerprint: str = "v1",
) -> Mapping[str, Mapping[SourceAssetId, SourceFingerprint]]:
    return {"line": {SourceAssetId("asset"): SourceFingerprint(fingerprint)}}


def _segment(matcher: Matcher, text: str = "blorf") -> JudgeSegment:
    return native_text_segment(matcher, SegmentKey("synthetic", "line"), text)


def _job(
    queue: JobQueue,
    provider: FakeJudgeProvider,
    config: EffectiveConfiguration,
    segment: JudgeSegment,
    sources: Mapping[str, Mapping[SourceAssetId, SourceFingerprint]],
    *,
    previous: FilteringResult | None = None,
) -> JobSnapshot:
    def worker(_plan: JobPlan, context: JobContext) -> FilteringEvaluation:
        return evaluate_filtering(
            provider,
            config,
            "synthetic",
            (segment,),
            sources,
            previous=previous,
            cancelled=lambda: context.cancelled,
        )

    job = queue.submit(JobPlan("synthetic", "filtering", "{}"), worker)
    assert queue.drain(5)
    return queue.snapshot(job)


def test_completed_bundle_restarts_with_unresolved_and_retries_only_it(
    tmp_path: Path,
) -> None:
    matcher = setup_matcher()
    calls = 0

    def answer(request: JudgeRequest) -> float:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise JudgeInferenceError("offline")
        return 0.9

    segment = _segment(matcher, "blorf and blorf")
    judge = FakeJudge(answer)
    provider = FakeJudgeProvider(judge)
    with _queue() as queue:
        persistence = _persistence(tmp_path / "store")
        expected = persistence.filtering_selection()
        finished = _job(queue, provider, matcher.config, segment, _sources())
        assert finished.state is JobState.COMPLETED
        assert isinstance(finished.result, FilteringEvaluation)
        persistence.publish_filtering(
            finished, expected=expected, is_current=lambda: True
        )
        saved = finished.result.result
        assert len(saved.unresolved) == 1
    restarted = _persistence(tmp_path / "store")
    signature = filtering_signature(judge.identity, matcher.config)
    loaded = restarted.load_filtering(signature)
    assert loaded == saved
    assert restarted.load_filtering(replace(signature, sha256="0" * 64)) is None
    rejudge = FakeJudge()
    rerun = evaluate_filtering(
        FakeJudgeProvider(rejudge),
        matcher.config,
        "synthetic",
        (segment,),
        _sources(),
        previous=loaded,
    )
    assert len(rejudge.requests) == 1
    assert len(rerun.result.unresolved) == 0
    changed_source_judge = FakeJudge()
    evaluate_filtering(
        FakeJudgeProvider(changed_source_judge),
        matcher.config,
        "synthetic",
        (segment,),
        _sources("v2"),
        previous=loaded,
    )
    assert len(changed_source_judge.requests) == 2


def test_publication_guards_source_context_and_failed_cancelled_jobs(
    tmp_path: Path,
) -> None:
    matcher = setup_matcher()
    provider = FakeJudgeProvider(FakeJudge())
    segment = _segment(matcher)
    with _queue() as queue:
        persistence = _persistence(tmp_path / "store")
        initial = _job(queue, provider, matcher.config, segment, _sources())
        expected = persistence.filtering_selection()
        persistence.publish_filtering(
            initial, expected=expected, is_current=lambda: True
        )
        assert isinstance(initial.result, FilteringEvaluation)
        original = persistence.load_filtering(initial.result.result.signature)
        assert original is not None

        failed_id = queue.submit(
            JobPlan("synthetic", "filtering", "{}"),
            lambda _p, _c: (_ for _ in ()).throw(
                JudgeSetupBlocker(JudgeUnavailability.MISSING)
            ),
        )
        assert queue.drain(5)
        failed = queue.snapshot(failed_id)
        with pytest.raises(StorageError):
            persistence.publish_filtering(
                failed,
                expected=persistence.filtering_selection(),
                is_current=lambda: True,
            )

        started, release = Event(), Event()

        def blocked_worker(_plan: JobPlan, _context: JobContext) -> None:
            started.set()
            release.wait(5)

        cancel_id = queue.submit(
            JobPlan("synthetic", "filtering", "{}"),
            blocked_worker,
        )
        assert started.wait(5)
        assert queue.cancel(cancel_id)
        release.set()
        assert queue.drain(5)
        with pytest.raises(StorageError):
            persistence.publish_filtering(
                queue.snapshot(cancel_id),
                expected=persistence.filtering_selection(),
                is_current=lambda: True,
            )
        assert persistence.load_filtering(original.signature) == original

        current = _job(queue, provider, matcher.config, segment, _sources())
        old_selection = persistence.filtering_selection()
        persistence.publish_filtering(
            current, expected=old_selection, is_current=lambda: True
        )
        with pytest.raises(StorageError):
            persistence.publish_filtering(
                current, expected=old_selection, is_current=lambda: True
            )
        stale = _job(queue, provider, matcher.config, segment, _sources())
        with pytest.raises(StorageError):
            persistence.publish_filtering(
                stale,
                expected=persistence.filtering_selection(),
                is_current=lambda: False,
            )
    assert (
        _persistence(tmp_path / "store", source="other").load_filtering(
            original.signature
        )
        is None
    )


def test_source_invalidation_and_durable_user_settings_are_separate(
    tmp_path: Path,
) -> None:
    matcher = setup_matcher()
    judge = FakeJudge()
    provider = FakeJudgeProvider(judge)
    segment = _segment(matcher)
    store_root = tmp_path / "store"
    persistence = _persistence(store_root)
    settings_root = tmp_path / "user"
    saved_settings = UserConfiguration(GlobalSettings())
    save_configuration(settings_root, saved_settings)
    settings_file = settings_root / "censorship-settings.json"
    before = settings_file.read_bytes()
    first = evaluate_filtering(
        provider, matcher.config, "synthetic", (segment,), _sources()
    )
    with _queue() as queue:
        job = queue.submit(
            JobPlan("synthetic", "filtering", "{}"), lambda _p, _c: first
        )
        assert queue.drain(5)
        persistence.publish_filtering(
            queue.snapshot(job),
            expected=persistence.filtering_selection(),
            is_current=lambda: True,
        )
    assert (
        _persistence(store_root).load_filtering(first.result.signature) == first.result
    )
    assert settings_file.read_bytes() == before
    changed_settings = UserConfiguration(
        replace(
            saved_settings.global_settings,
            entry_preferences={"context": Preference.DISABLE},
        )
    )
    save_configuration(settings_root, changed_settings)
    changed_config = resolve(
        matcher.catalog.as_catalog(), changed_settings.global_settings
    )
    changed_signature = filtering_signature(judge.identity, changed_config)
    restarted = _persistence(store_root)
    assert restarted.load_filtering(changed_signature) is None
    assert settings_file.read_bytes() != before
    assert (
        load_configuration(settings_root, detect_country=lambda: None)
        == changed_settings
    )
    assert restarted.load_filtering(first.result.signature) == first.result


def test_integer_probability_round_trips_as_float_confidence() -> None:
    matcher = setup_matcher()
    result = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(1)),
        matcher.config,
        "synthetic",
        (_segment(matcher),),
        _sources(),
    ).result
    assert decode_filtering(canonical_json(filtering_value(result))) == result


def _wrong_censor_type(value: dict[str, object]) -> None:
    outcomes = value["occurrences"]
    assert isinstance(outcomes, list)
    decision = next(
        item["outcome"] for item in outcomes if item["outcome"]["kind"] == "decision"
    )
    decision["censor"] = "yes"


@pytest.mark.parametrize(
    "mutation",
    [
        lambda value: value.update(content_id=3),
        lambda value: value.update(sources={"line": {"asset": 2}}),
        _wrong_censor_type,
    ],
)
def test_structurally_wrong_filtering_payload_is_rejected(
    mutation: Callable[[dict[str, object]], None],
) -> None:
    result = evaluate_filtering(
        FakeJudgeProvider(FakeJudge()),
        setup_matcher().config,
        "synthetic",
        (_segment(setup_matcher()),),
        _sources(),
    ).result
    value = filtering_value(result)
    mutation(value)
    with pytest.raises(StorageError):
        decode_filtering(canonical_json(value))
