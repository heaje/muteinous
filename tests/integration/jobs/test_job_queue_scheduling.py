"""Deterministic integration tests for the in-process job queue."""

from __future__ import annotations

from collections.abc import Callable
from threading import Event

import pytest

from muteinous.infrastructure.jobs.queue import JobPlan, JobQueue, JobState
from tests.support.job_queue import (
    ControlledWorker,
    FakeClock,
    eventually,
    plan,
)

pytestmark = pytest.mark.portable


def test_fifo_serial_execution_across_backends(
    workers: Callable[..., ControlledWorker],
) -> None:
    queue = JobQueue(lambda _: None)
    owner, older, younger = (workers() for _ in range(3))
    try:
        first = queue.submit(plan("gpu"), owner)
        assert owner.entered.wait(5)
        second = queue.submit(plan("cpu"), older)
        third = queue.submit(plan("other"), younger)
        eventually(lambda: queue.snapshot(second).detail == "Waiting for active job")
        eventually(lambda: queue.snapshot(third).detail == "Waiting for active job")
        assert queue.snapshot(second).state == JobState.QUEUED
        assert queue.snapshot(third).state == JobState.QUEUED
        assert not older.entered.is_set() and not younger.entered.is_set()
        assert queue.snapshot(first).physical_running
        owner.release.set()
        assert older.entered.wait(5)
        assert not queue.snapshot(first).physical_running
        assert queue.snapshot(third).state == JobState.QUEUED
        assert not younger.entered.is_set()
        older.release.set()
        assert younger.entered.wait(5)
        assert not queue.snapshot(second).physical_running
        younger.release.set()
        assert queue.drain(5)
        assert all(
            queue.snapshot(job).state == JobState.COMPLETED
            for job in (first, second, third)
        )
        assert [w.calls for w in (owner, older, younger)] == [1, 1, 1]
    finally:
        for worker in (owner, older, younger):
            worker.release.set()
        queue.close()


def test_failure_releases_queue_without_retry(
    workers: Callable[..., ControlledWorker],
) -> None:
    queue = JobQueue(lambda _: None)
    first, second = workers(fail=True), workers()
    try:
        a = queue.submit(plan("cpu"), first)
        assert first.entered.wait(5)
        running = queue.snapshot(a)
        b = queue.submit(plan("gpu"), second)
        eventually(lambda: queue.snapshot(b).detail == "Waiting for active job")
        first.release.set()
        assert second.entered.wait(5)
        failed = queue.poll(a, running.revision)
        assert failed is not None and failed.state == JobState.FAILED
        assert "controlled failure" in (failed.detail or "")
        assert not failed.physical_running
        second.release.set()
        assert queue.drain(5)
        assert queue.snapshot(b).state == JobState.COMPLETED
        assert first.calls == second.calls == 1
    finally:
        first.release.set()
        second.release.set()
        queue.close()


def test_stale_busy_plan_needs_attention_without_fallback(
    workers: Callable[..., ControlledWorker],
) -> None:
    stale = Event()
    clock = FakeClock()

    def validate(submitted: JobPlan) -> str | None:
        if stale.is_set() and submitted.input_json == '{"source":"old"}':
            return "Source changed"
        return None

    queue = JobQueue(validate, revalidate_interval=1.0, clock=clock)
    owner, obsolete, valid = (workers() for _ in range(3))
    try:
        queue.submit(plan("gpu"), owner)
        assert owner.entered.wait(5)
        old = queue.submit(plan("gpu", source="old"), obsolete)
        fixed_plan = plan("gpu", source="fixed")
        good = queue.submit(fixed_plan, valid)
        eventually(lambda: queue.snapshot(old).detail == "Waiting for active job")
        stale.set()
        clock.now += 1.1
        queue.submit(plan("other"), lambda submitted, context: None)
        eventually(lambda: queue.snapshot(old).state == JobState.NEEDS_ATTENTION)
        assert "Source changed" in (queue.snapshot(old).detail or "")
        eventually(lambda: queue.snapshot(good).detail == "Waiting for active job")
        assert queue.snapshot(good).plan == fixed_plan
        assert queue.snapshot(good).state == JobState.QUEUED
        owner.release.set()
        assert valid.entered.wait(5)
        valid.release.set()
        assert queue.drain(5)
        assert obsolete.calls == 0
        assert queue.snapshot(good).result == fixed_plan.input_json
    finally:
        for worker in (owner, obsolete, valid):
            worker.release.set()
        queue.close()


def test_busy_plan_becomes_stale_on_timer_without_other_wakes(
    workers: Callable[..., ControlledWorker],
) -> None:
    stale = Event()
    stale_revalidated = Event()

    def validate(submitted: JobPlan) -> str | None:
        if submitted.input_json == '{"source":"waiting"}' and stale.is_set():
            stale_revalidated.set()
            return "Source changed"
        return None

    queue = JobQueue(validate, revalidate_interval=0.05)
    owner, waiting = workers(), workers()
    try:
        queue.submit(plan("cpu", source="owner"), owner)
        assert owner.entered.wait(5)
        waiting_id = queue.submit(plan("cpu", source="waiting"), waiting)
        eventually(
            lambda: queue.snapshot(waiting_id).detail == "Waiting for active job"
        )
        assert queue.snapshot(waiting_id).state == JobState.QUEUED

        stale.set()
        # No queue operation after this flag change may wake the dispatcher.
        assert stale_revalidated.wait(5)
        eventually(lambda: queue.snapshot(waiting_id).state == JobState.NEEDS_ATTENTION)
        assert "Source changed" in (queue.snapshot(waiting_id).detail or "")
        owner.release.set()
        assert queue.drain(5)
        assert queue.snapshot(waiting_id).state == JobState.NEEDS_ATTENTION
        assert waiting.calls == 0
    finally:
        owner.release.set()
        waiting.release.set()
        queue.close()


def test_eligible_plan_is_validated_immediately_before_dispatch(
    workers: Callable[..., ControlledWorker],
) -> None:
    stale = Event()

    def validate(submitted: JobPlan) -> str | None:
        if submitted.input_json == '{"source":"waiting"}' and stale.is_set():
            return "Source changed before dispatch"
        return None

    # The long interval means only dispatch-time validation can notice the change.
    queue = JobQueue(validate, revalidate_interval=3600)
    owner, waiting = workers(), workers()
    try:
        queue.submit(plan("cpu", source="owner"), owner)
        assert owner.entered.wait(5)
        waiting_id = queue.submit(plan("cpu", source="waiting"), waiting)
        eventually(
            lambda: queue.snapshot(waiting_id).detail == "Waiting for active job"
        )
        assert queue.snapshot(waiting_id).state == JobState.QUEUED

        stale.set()
        owner.release.set()
        assert queue.drain(5)
        snapshot = queue.snapshot(waiting_id)
        assert snapshot.state == JobState.NEEDS_ATTENTION
        assert "Source changed before dispatch" in (snapshot.detail or "")
        assert waiting.calls == 0
    finally:
        owner.release.set()
        waiting.release.set()
        queue.close()


def test_busy_wait_does_not_expire_after_large_clock_advance(
    workers: Callable[..., ControlledWorker],
) -> None:
    clock = FakeClock()
    queue = JobQueue(lambda _: None, clock=clock)
    owner, waiting = workers(), workers()
    try:
        owner_id = queue.submit(plan("provider", source="owner"), owner)
        assert owner.entered.wait(5)
        waiting_id = queue.submit(plan("provider", source="waiting"), waiting)
        eventually(
            lambda: queue.snapshot(waiting_id).detail == "Waiting for active job"
        )

        clock.now += 365 * 24 * 60 * 60
        # A new submission wakes the dispatcher without bypassing the waiter.
        canary = queue.submit(plan("other"), lambda submitted, context: None)
        eventually(lambda: queue.snapshot(canary).detail == "Waiting for active job")
        assert queue.snapshot(owner_id).state == JobState.RUNNING
        waiting_snapshot = queue.snapshot(waiting_id)
        assert waiting_snapshot.state == JobState.QUEUED
        assert waiting_snapshot.detail == "Waiting for active job"

        owner.release.set()
        assert waiting.entered.wait(5)
        waiting.release.set()
        assert queue.drain(5)
        assert waiting.calls == 1
        assert queue.snapshot(waiting_id).state == JobState.COMPLETED
        assert queue.snapshot(owner_id).state == JobState.COMPLETED
    finally:
        owner.release.set()
        waiting.release.set()
        queue.close()


def test_physical_release_during_validation_restarts_fifo(
    workers: Callable[..., ControlledWorker],
) -> None:
    checking, release_check = Event(), Event()

    def validate(submitted: JobPlan) -> str | None:
        if submitted.input_json == '{"source":"younger"}':
            checking.set()
            assert release_check.wait(10)
        return None

    queue = JobQueue(validate)
    owner, older, younger = (workers() for _ in range(3))
    try:
        a = queue.submit(plan("cpu"), owner)
        assert owner.entered.wait(5)
        b = queue.submit(plan("cpu"), older)
        eventually(lambda: queue.snapshot(b).detail == "Waiting for active job")
        c = queue.submit(plan("cpu", source="younger"), younger)
        assert checking.wait(5)
        owner.release.set()
        eventually(lambda: queue.snapshot(a).state == JobState.COMPLETED)
        release_check.set()
        assert older.entered.wait(5)
        assert queue.snapshot(c).state == JobState.QUEUED
        older.release.set()
        assert younger.entered.wait(5)
        younger.release.set()
        assert queue.drain(5)
    finally:
        release_check.set()
        for worker in (owner, older, younger):
            worker.release.set()
        queue.close()


def test_preference_changes_apply_only_to_new_submissions(
    workers: Callable[..., ControlledWorker],
) -> None:
    queue = JobQueue(lambda _: None)
    owner, old_worker, new_worker = (workers() for _ in range(3))
    try:
        queue.submit(plan("gpu"), owner)
        assert owner.entered.wait(5)
        preference = "gpu"
        old_plan = JobPlan("fake", preference, '{"config":"old"}')
        old = queue.submit(old_plan, old_worker)
        eventually(lambda: queue.snapshot(old).detail == "Waiting for active job")
        preference = "cpu"
        new_plan = JobPlan("fake", preference, '{"config":"new"}')
        new = queue.submit(new_plan, new_worker)
        eventually(lambda: queue.snapshot(new).detail == "Waiting for active job")
        assert queue.snapshot(old).plan == old_plan
        assert queue.snapshot(old).state == JobState.QUEUED
        assert queue.snapshot(new).plan == new_plan
        assert not new_worker.entered.is_set()
        owner.release.set()
        assert old_worker.entered.wait(5)
        assert not new_worker.entered.is_set()
        old_worker.release.set()
        assert new_worker.entered.wait(5)
        new_worker.release.set()
        assert queue.drain(5)
        assert queue.snapshot(old).result == old_plan.input_json
        assert queue.snapshot(new).result == new_plan.input_json
    finally:
        for worker in (owner, old_worker, new_worker):
            worker.release.set()
        queue.close()
