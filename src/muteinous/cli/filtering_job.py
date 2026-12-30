"""One whole-content filtering evaluation for the diagnostic command."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace

from muteinous.core.filtering.judgment import (
    JudgeIdentity,
    JudgeRequest,
    JudgeSegment,
    JudgeSetupBlocker,
    speech_segment,
)
from muteinous.core.filtering.language import LanguageAssessment
from muteinous.core.filtering.language.isolation import EditGuard
from muteinous.core.filtering.language.outcome import (
    Eligibility,
    SegmentLanguageOutcome,
    TargetDisposition,
)
from muteinous.core.filtering.matching import Matcher, Occurrence
from muteinous.core.filtering.results import (
    FilteringEvaluation,
    FilteringResult,
    evaluate_filtering,
    filtering_signature,
)
from muteinous.core.scan import ScanResult
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.context_judge import ManagedJudgeProvider
from muteinous.infrastructure.jobs.queue import JobContext, JobPlan, JobQueue
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.storage.scan_persistence import Freshness, ScanPersistence

FILTERING_BACKEND = "diagnostic-filtering"


@dataclass(frozen=True)
class FilteringJobResult:
    evaluation: FilteringEvaluation | None
    blocker: JudgeSetupBlocker | None
    judge_calls: int
    publication_error: str | None = None
    failure: str | None = None


class _CountingProvider:
    def __init__(self, provider: ManagedJudgeProvider) -> None:
        self._provider = provider
        self.identity: JudgeIdentity = provider.identity
        self.judge_calls = 0

    def require_judge(self) -> _CountingProvider:
        self._provider.require_judge()
        return self

    def judge(self, request: JudgeRequest, cancelled: Callable[[], bool]) -> float:
        if self.judge_calls == 0:
            print("Progress: judging matched words", file=sys.stderr)
        self.judge_calls += 1
        return self._provider.judge(request, cancelled)


def eligible_occurrences(
    segment: JudgeSegment, language_outcome: SegmentLanguageOutcome
) -> tuple[tuple[Occurrence, ...], set[Occurrence]]:
    eligible = []
    excluded = set()
    for occurrence in segment.occurrences:
        if language_outcome.audio == Eligibility.SKIPPED or (
            occurrence.start is not None
            and occurrence.end is not None
            and language_outcome.classify_audio_target(
                occurrence.start, occurrence.end, EditGuard()
            )
            == TargetDisposition.LANGUAGE_EXCLUDED
        ):
            excluded.add(occurrence)
        else:
            eligible.append(occurrence)
    return tuple(eligible), excluded


def run_filtering_job(
    *,
    provider: ManagedJudgeProvider,
    scan: ScanResult,
    speech: SpeechScanResult,
    matcher: Matcher,
    language: LanguageAssessment,
    persistence: ScanPersistence | None,
    configuration: str | None,
    is_current: Freshness,
) -> FilteringJobResult:
    """Evaluate all currently assessable matches, then optionally publish."""
    signature = filtering_signature(provider.identity, matcher.config)
    expected = None
    storage_failure: str | None = None
    if persistence is not None:
        try:
            expected = persistence.filtering_selection()
        except (StorageError, OSError) as error:
            storage_failure = str(error)
    previous: FilteringResult | None = None
    if persistence is not None and storage_failure is None:
        assert configuration is not None
        try:
            previous = persistence.load_filtering(signature)
        except (StorageError, OSError) as error:
            print(f"Saved filtering results unreadable; recomputing: {error}")
    segments: list[JudgeSegment] = []
    sources = {}
    for scanned in scan.segments:
        analysis = speech.analyses.get(scanned.id)
        if analysis is None:
            continue
        segment = speech_segment(matcher, analysis)
        eligible, _excluded = eligible_occurrences(
            segment, language.outcome(scanned.id)
        )
        segments.append(
            JudgeSegment(
                segment.text,
                eligible,
                segment.speaker,
                segment.preceding,
                segment.following,
            )
        )
        if eligible:
            sources[scanned.id] = {
                asset: scan.fingerprints[asset]
                for asset in scan.dependencies[scanned.id]
            }

    counted = _CountingProvider(provider)

    def worker(_plan: JobPlan, context: JobContext) -> FilteringJobResult:
        try:
            result = evaluate_filtering(
                counted,
                matcher.config,
                scan.content_id,
                segments,
                sources,
                previous=previous,
                cancelled=lambda: context.cancelled,
            )
        except JudgeSetupBlocker as error:
            return FilteringJobResult(None, error, counted.judge_calls)
        return FilteringJobResult(result, None, counted.judge_calls)

    queue = JobQueue(
        lambda plan: (
            None if plan.backend == FILTERING_BACKEND else "Unsupported diagnostic job"
        )
    )
    try:
        job_id = queue.submit(
            JobPlan(
                provider="video-games",
                backend=FILTERING_BACKEND,
                input_json=json.dumps({"content_id": scan.content_id}),
            ),
            worker,
        )
        while not queue.drain(0.2):
            pass
        snapshot = queue.snapshot(job_id)
        if not isinstance(snapshot.result, FilteringJobResult):
            detail = snapshot.detail or "no filtering result was returned"
            return FilteringJobResult(
                None,
                None,
                counted.judge_calls,
                failure=f"{snapshot.state.value}: {detail}",
            )
        outcome = snapshot.result
        if outcome.evaluation is not None and storage_failure is not None:
            outcome = FilteringJobResult(
                outcome.evaluation,
                None,
                outcome.judge_calls,
                publication_error=storage_failure,
            )
        elif outcome.evaluation is not None and persistence is not None:
            try:
                persistence.publish_filtering(
                    replace(snapshot, result=outcome.evaluation),
                    expected=expected,
                    is_current=is_current,
                )
            except (StorageError, OSError) as error:
                outcome = FilteringJobResult(
                    outcome.evaluation,
                    None,
                    outcome.judge_calls,
                    str(error),
                )
        return outcome
    finally:
        queue.close()


def reused_decision_count(evaluation: FilteringEvaluation, judge_calls: int) -> int:
    """Count reused contextual model decisions, excluding new judge calls."""
    contextual = sum(
        item.request is not None for item in evaluation.classification.occurrences
    )
    return max(0, contextual - judge_calls)
