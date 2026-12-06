"""In-process scheduling; providers retain ownership of domain validity and effects."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from threading import Condition, Event, Thread
from uuid import uuid4


class JobState(StrEnum):
    QUEUED = "Queued"
    RUNNING = "Running"
    COMPLETED = "Completed"
    FAILED = "Failed"
    CANCELLED = "Cancelled"
    NEEDS_ATTENTION = "Needs attention"


def _error_detail(error: BaseException) -> str:
    try:
        return f"{type(error).__name__}: {error}"
    except BaseException:
        return type(error).__name__


def _reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


@dataclass(frozen=True, slots=True)
class JobPlan:
    """Resolved execution choices and JSON input (including source/config context)."""

    provider: str
    backend: str
    input_json: str

    def __post_init__(self) -> None:
        if not self.provider or not self.backend:
            raise ValueError("Provider and backend must be resolved")
        if not isinstance(
            json.loads(self.input_json, parse_constant=_reject_constant), dict
        ):
            raise ValueError("Job input must be a JSON object")


@dataclass(frozen=True, slots=True)
class WorkCount:
    completed: int
    total: int | None = None
    reliable: bool = False

    @property
    def percentage(self) -> float | None:
        if (
            self.reliable
            and self.total is not None
            and self.total > 0
            and 0 <= self.completed <= self.total
        ):
            return 100 * (self.completed / self.total)
        return None


@dataclass(frozen=True, slots=True)
class Progress:
    stage: str | None = None
    activity: str | None = None
    stage_count: WorkCount | None = None
    overall_count: WorkCount | None = None


@dataclass(frozen=True, slots=True)
class JobSnapshot:
    job_id: str
    plan: JobPlan
    state: JobState = JobState.QUEUED
    physical_running: bool = False
    detail: str | None = None
    result: object = None
    progress: Progress = field(default_factory=Progress)
    last_progress_at: float | None = None
    last_activity_at: float | None = None
    revision: int = 1


class JobContext:
    """Optional reporting and cooperative cancellation for a single invocation."""

    def __init__(self, queue: JobQueue, job_id: str, cancelled: Event) -> None:
        self._queue = queue
        self._job_id = job_id
        self._cancelled = cancelled

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def wait_cancelled(self, timeout: float | None = None) -> bool:
        return self._cancelled.wait(timeout)

    def report(self, progress: Progress, *, meaningful: bool = False) -> None:
        self._queue._report(self._job_id, progress, meaningful)

    def heartbeat(self) -> None:
        self._queue._report(self._job_id, None, False)


Worker = Callable[[JobPlan, JobContext], object]
PlanValidator = Callable[[JobPlan], str | None]


@dataclass(slots=True)
class _Record:
    snapshot: JobSnapshot
    published_at: float
    published_revision: int = 1
    last_validated_at: float | None = None
    cancelled: Event = field(default_factory=Event)


class JobQueue:
    """One dispatcher, at most one physical job invocation at a time.

    The validator returns None for a usable plan, otherwise a reason. It must be
    quick, read-only and independent of ordinary preference changes.
    It runs outside the scheduler lock, including for plans waiting behind the active job.
    Workers must return only once their physical provider work has actually stopped.
    Callers own result publication and must not commit effects from cancelled jobs.
    """

    def __init__(
        self,
        validate: PlanValidator,
        *,
        progress_interval: float = 0.25,
        revalidate_interval: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not 0 < progress_interval < float("inf"):
            raise ValueError("Progress interval must be finite and positive")
        if not 0 < revalidate_interval < float("inf"):
            raise ValueError("Revalidation interval must be finite and positive")
        self._validate = validate
        self._progress_interval = progress_interval
        self._revalidate_interval = revalidate_interval
        self._clock = clock
        self._condition = Condition()
        self._records: dict[str, _Record] = {}
        self._pending: dict[str, Worker] = {}
        self._active: str | None = None
        self._threads: set[Thread] = set()
        self._generation = 0
        self._execution_revision = 0
        self._closed = False
        self._dispatcher = Thread(
            target=self._schedule, name="muteinous-jobs", daemon=False
        )
        self._dispatcher.start()

    def _wake(self) -> None:
        self._generation += 1
        self._condition.notify_all()

    def _store(
        self, record: _Record, snapshot: JobSnapshot, *, material: bool = True
    ) -> None:
        snapshot = replace(snapshot, revision=record.snapshot.revision + 1)
        record.snapshot = snapshot
        if material:
            record.published_revision = snapshot.revision
            record.published_at = self._clock()

    def submit(self, plan: JobPlan, worker: Worker) -> str:
        with self._condition:
            if self._closed:
                raise RuntimeError("Job queue is closed")
            job_id = str(uuid4())
            self._records[job_id] = _Record(JobSnapshot(job_id, plan), self._clock())
            self._pending[job_id] = worker
            self._wake()
            return job_id

    def snapshot(self, job_id: str) -> JobSnapshot:
        """Return the latest state, regardless of presentation throttling."""
        with self._condition:
            return self._records[job_id].snapshot

    def poll(self, job_id: str, after_revision: int = 0) -> JobSnapshot | None:
        """Return a coalesced presentation update; material changes bypass throttling."""
        with self._condition:
            record = self._records[job_id]
            snapshot = record.snapshot
            if snapshot.revision <= after_revision:
                return None
            now = self._clock()
            if (
                record.published_revision <= after_revision
                and now - record.published_at < self._progress_interval
            ):
                return None
            if record.published_revision < snapshot.revision:
                record.published_revision = snapshot.revision
                record.published_at = now
            return snapshot

    def _report(self, job_id: str, progress: Progress | None, meaningful: bool) -> None:
        with self._condition:
            record = self._records.get(job_id)
            if record is None:
                return
            old = record.snapshot
            if old.state != JobState.RUNNING:
                return
            now = self._clock()
            current = old.progress if progress is None else progress
            self._store(
                record,
                replace(
                    old,
                    progress=current,
                    last_activity_at=now,
                    last_progress_at=now if meaningful else old.last_progress_at,
                ),
                material=current.stage != old.progress.stage,
            )

    def cancel(self, job_id: str) -> bool:
        with self._condition:
            record = self._records[job_id]
            old = record.snapshot
            if old.state not in (JobState.QUEUED, JobState.RUNNING):
                return False
            record.cancelled.set()
            self._pending.pop(job_id, None)
            self._store(
                record,
                replace(old, state=JobState.CANCELLED, detail="Cancelled by request"),
            )
            self._wake()
            return True

    def discard(self, job_id: str) -> bool:
        """Discard a terminal, physically stopped job and release its result."""
        with self._condition:
            record = self._records[job_id]
            if (
                record.snapshot.state
                not in (
                    JobState.COMPLETED,
                    JobState.FAILED,
                    JobState.CANCELLED,
                    JobState.NEEDS_ATTENTION,
                )
                or record.snapshot.physical_running
            ):
                return False
            del self._records[job_id]
            return True

    def _validate_plan(self, plan: JobPlan) -> str | None:
        try:
            return self._validate(plan)
        except BaseException as error:
            return f"Plan validation failed: {_error_detail(error)}"

    def _schedule(self) -> None:
        while True:
            with self._condition:
                if self._closed:
                    return
                generation = self._generation
                execution_revision = self._execution_revision
                plans = [
                    (job_id, self._records[job_id].snapshot.plan)
                    for job_id in self._pending
                ]
                self._threads = {
                    thread for thread in self._threads if thread.is_alive()
                }
            for job_id, plan in plans:
                with self._condition:
                    if self._closed:
                        return
                    if self._execution_revision != execution_revision:
                        break
                    if job_id not in self._pending:
                        continue
                    record = self._records[job_id]
                    eligible = self._active is None
                    last_validated_at = record.last_validated_at
                    should_validate = (
                        eligible
                        or last_validated_at is None
                        or self._clock() - last_validated_at
                        >= self._revalidate_interval
                    )
                    if not should_validate:
                        self._dispatch(job_id, None)
                        self._condition.notify_all()
                        continue
                # Never hold the lock across external validation. If a job
                # stopped meanwhile, restart at the oldest pending job so it
                # is revalidated before any younger job can start.
                reason = self._validate_plan(plan)
                validated_at = self._clock()
                with self._condition:
                    if self._closed:
                        return
                    if self._execution_revision != execution_revision:
                        break
                    if job_id in self._pending:
                        self._records[job_id].last_validated_at = validated_at
                        self._dispatch(job_id, reason)
                    self._condition.notify_all()
            with self._condition:
                self._condition.notify_all()
                timeout = self._next_revalidation_delay()
                self._condition.wait_for(
                    lambda: self._closed or self._generation != generation,
                    timeout=timeout,
                )

    def _next_revalidation_delay(self) -> float | None:
        if not self._pending:
            return None
        validated = [
            self._records[job_id].last_validated_at for job_id in self._pending
        ]
        if any(value is None for value in validated):
            return 0.0
        next_due = min(
            value + self._revalidate_interval
            for value in validated
            if value is not None
        )
        return max(0.0, next_due - self._clock())

    def _dispatch(self, job_id: str, reason: str | None) -> None:
        record = self._records[job_id]
        old = record.snapshot
        if reason is not None:
            self._pending.pop(job_id)
            self._store(
                record, replace(old, state=JobState.NEEDS_ATTENTION, detail=reason)
            )
            return
        if self._active is not None:
            detail = "Waiting for active job"
            if old.detail != detail:
                self._store(record, replace(old, detail=detail))
            return
        worker = self._pending.pop(job_id)
        self._active = job_id
        self._store(
            record,
            replace(old, state=JobState.RUNNING, physical_running=True, detail=None),
        )
        thread = Thread(
            target=self._run,
            args=(job_id, worker),
            name=f"job-{job_id}",
            daemon=False,
        )
        try:
            thread.start()
        except RuntimeError as error:
            self._finish(job_id, JobState.FAILED, None, f"Worker start failed: {error}")
        else:
            self._threads.add(thread)

    def _run(self, job_id: str, worker: Worker) -> None:
        with self._condition:
            record = self._records[job_id]
            plan = record.snapshot.plan
            context = JobContext(self, job_id, record.cancelled)
        state = JobState.COMPLETED
        result: object = None
        detail: str | None = None
        try:
            if not context.cancelled:
                result = worker(plan, context)
        except BaseException as error:
            state = JobState.FAILED
            detail = _error_detail(error)
        with self._condition:
            self._finish(job_id, state, result, detail)

    def _finish(
        self, job_id: str, state: JobState, result: object, detail: str | None
    ) -> None:
        record = self._records[job_id]
        old = record.snapshot
        self._active = None
        self._execution_revision += 1
        if old.state == JobState.CANCELLED:
            self._store(record, replace(old, physical_running=False))
        else:
            self._store(
                record,
                replace(
                    old,
                    state=state,
                    physical_running=False,
                    result=result,
                    detail=detail,
                ),
            )
        self._wake()

    def drain(self, timeout: float | None = None) -> bool:
        """Wait for pending and physical work; a wait timeout never cancels a job."""
        with self._condition:
            return self._condition.wait_for(
                lambda: not self._pending and self._active is None, timeout
            )

    def close(self) -> None:
        """Stop accepting work, cancel jobs and join all physical workers.

        Call from the owning thread, not a worker or validator. A noncooperative
        provider can delay close indefinitely; this is not application shutdown policy.
        """
        with self._condition:
            self._closed = True
            for job_id in tuple(self._pending):
                self.cancel(job_id)
            if self._active is not None:
                self.cancel(self._active)
            self._wake()
        self._dispatcher.join()
        for thread in self._threads:
            thread.join()
