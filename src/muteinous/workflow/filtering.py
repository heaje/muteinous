"""One whole-content filtering evaluation for the diagnostic command."""

from __future__ import annotations

import json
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
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.policy import eligible_occurrences
from muteinous.core.filtering.results import (
    FilteringEvaluation,
    FilteringResult,
    evaluate_filtering,
    filtering_signature,
)
from muteinous.core.scan import ScanResult
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.context_judge import ManagedJudgeProvider
from muteinous.infrastructure.jobs.queue import (
    JobContext,
    JobPlan,
    JobQueue,
    JobSnapshot,
    Progress,
    WorkCount,
)
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.storage.scan_persistence import Freshness, ScanPersistence
from muteinous.workflow.events import Problem, ProblemKind

FILTERING_BACKEND = "filtering"


@dataclass(frozen=True)
class FilteringJobResult:
    evaluation: FilteringEvaluation | None
    blocker: JudgeSetupBlocker | None
    judge_calls: int
    publication_error: str | None = None
    failure: str | None = None
    problems: tuple[Problem, ...] = ()


class _CountingProvider:
    def __init__(self, provider: ManagedJudgeProvider, context: JobContext) -> None:
        self._provider = provider
        self._context = context
        self.identity: JudgeIdentity = provider.identity
        self.judge_calls = 0

    def require_judge(self) -> _CountingProvider:
        self._provider.require_judge()
        return self

    def judge(self, request: JudgeRequest, cancelled: Callable[[], bool]) -> float:
        self.judge_calls += 1
        self._context.report(
            Progress(
                stage="judging matched words", stage_count=WorkCount(self.judge_calls)
            ),
            meaningful=True,
        )
        return self._provider.judge(request, cancelled)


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
    queue: JobQueue,
    wait: Callable[[str], JobSnapshot],
    report: Callable[[Problem], None],
) -> FilteringJobResult:
    """Evaluate all currently assessable matches, then optionally publish."""
    signature = filtering_signature(provider.identity, matcher.config)
    expected = None
    storage_failure: str | None = None
    problems: list[Problem] = []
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
            problem = Problem(ProblemKind.FILTERING_UNREADABLE, str(error))
            problems.append(problem)
            report(problem)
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

    def worker(_plan: JobPlan, context: JobContext) -> FilteringJobResult:
        counted = _CountingProvider(provider, context)
        try:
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
        finally:
            provider.release()

    job_id = queue.submit(
        JobPlan(
            provider="video-games",
            backend=FILTERING_BACKEND,
            input_json=json.dumps({"content_id": scan.content_id}),
        ),
        worker,
    )
    try:
        snapshot = wait(job_id)
        if not isinstance(snapshot.result, FilteringJobResult):
            detail = snapshot.detail or "no filtering result was returned"
            return FilteringJobResult(
                None,
                None,
                0,
                failure=f"{snapshot.state.value}: {detail}",
                problems=tuple(problems),
            )
        outcome = snapshot.result
        if outcome.evaluation is not None and storage_failure is not None:
            outcome = FilteringJobResult(
                outcome.evaluation,
                None,
                outcome.judge_calls,
                publication_error=storage_failure,
                problems=tuple(
                    (
                        *problems,
                        Problem(ProblemKind.FILTERING_NOT_SAVED, storage_failure),
                    )
                ),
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
                    problems=tuple(
                        (
                            *problems,
                            Problem(ProblemKind.FILTERING_NOT_SAVED, str(error)),
                        )
                    ),
                )
        elif problems:
            outcome = FilteringJobResult(
                outcome.evaluation,
                outcome.blocker,
                outcome.judge_calls,
                outcome.publication_error,
                outcome.failure,
                tuple(problems),
            )
        return outcome
    finally:
        snapshot = queue.snapshot(job_id)
        if snapshot.state.value not in {"Queued", "Running"}:
            queue.discard(job_id)


def reused_decision_count(evaluation: FilteringEvaluation, judge_calls: int) -> int:
    """Count reused contextual model decisions, excluding new judge calls."""
    contextual = sum(
        item.request is not None for item in evaluation.classification.occurrences
    )
    return max(0, contextual - judge_calls)
