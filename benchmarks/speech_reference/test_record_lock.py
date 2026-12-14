"""Deterministic cross-process contracts for speech-reference record locks."""
from __future__ import annotations

import multiprocessing
import json
import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import record_lock
from interface import writer_lock


def _hold(directory: str, ready, release) -> None:
    with record_lock.record_lock(Path(directory)):
        ready.set()
        if not release.wait(15):
            raise RuntimeError("test did not release lock holder")


def _hold_writer(root: str, ready, release) -> None:
    with writer_lock(Path(root)):
        ready.set()
        if not release.wait(15):
            raise RuntimeError("test did not release lock holder")


def _attempt(directory: str, result) -> None:
    try:
        with record_lock.record_lock(Path(directory)):
            result.put("acquired")
    except OSError:
        result.put("blocked")


def _exit_while_holding(directory: str, ready, exit_now) -> None:
    with record_lock.record_lock(Path(directory)):
        ready.set()
        if not exit_now.wait(15):
            raise RuntimeError("test did not signal holder exit")
        os._exit(0)


def _stop(process, release) -> None:
    release.set()
    process.join(10)
    if process.is_alive():
        process.terminate()
        process.join(10)


class RecordLockTests(unittest.TestCase):
    def _managed(self, root):
        annotations = root / "session-1" / "annotations"
        annotations.mkdir(parents=True)
        (root / "session-count.json").write_text(json.dumps({
            "state_id": "0123456789abcdef0123456789abcdef", "count": 1,
        }))
        (root / ".writer.lock").write_bytes(b"\0")
        return annotations

    def test_separate_process_cannot_acquire_held_lock_and_acquires_after_release(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            annotations = self._managed(Path(temp))
            ready, release = context.Event(), context.Event()
            result = context.Queue()
            holder = context.Process(target=_hold, args=(str(annotations), ready, release))
            holder.start()
            try:
                self.assertTrue(ready.wait(10))
                contender = context.Process(target=_attempt, args=(str(annotations), result))
                contender.start()
                contender.join(10)
                self.assertFalse(contender.is_alive())
                self.assertEqual(result.get(timeout=2), "blocked")
            finally:
                _stop(holder, release)
            self.assertEqual(holder.exitcode, 0)
            with record_lock.record_lock(annotations):
                pass

    def test_directory_locks_sort_and_deduplicate(self):
        entered = []

        class TrackingLock:
            def __init__(self, path, **kwargs):
                self.path = path

            def __enter__(self):
                entered.append(self.path)

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first, second = root / "a", root / "b"
            for path in (first, second):
                (path / "session-1" / "annotations").mkdir(parents=True)
                (path / "session-count.json").write_text(json.dumps({
                    "state_id": "0123456789abcdef0123456789abcdef", "count": 1,
                }))
                (path / ".writer.lock").write_bytes(b"\0")
            with patch.object(record_lock, "_existing_lock", side_effect=TrackingLock):
                with record_lock.record_locks([
                    second / "session-1" / "annotations",
                    first / "session-1" / "annotations",
                    first / "session-1" / "annotations",
                ]):
                    self.assertEqual(entered, sorted(
                        {first.resolve() / ".writer.lock", second.resolve() / ".writer.lock"},
                        key=lambda p: str(p).casefold(),
                    ))

    def test_failure_acquiring_later_directory_releases_first(self):
        released = []

        class TrackingLock:
            def __init__(self, path, **kwargs):
                self.path = path

            def __enter__(self):
                if self.path.parent.name == "b":
                    raise OSError("controlled acquisition failure")

            def __exit__(self, *args):
                released.append(self.path.parent.name)
                return False

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for path in (root / "a", root / "b"):
                (path / "session-1" / "annotations").mkdir(parents=True)
                (path / "session-count.json").write_text(json.dumps({
                    "state_id": "0123456789abcdef0123456789abcdef", "count": 1,
                }))
                (path / ".writer.lock").write_bytes(b"\0")
            with patch.object(record_lock, "_existing_lock", side_effect=TrackingLock):
                with self.assertRaises(OSError):
                    with record_lock.record_locks([
                        root / "b" / "session-1" / "annotations",
                        root / "a" / "session-1" / "annotations",
                    ]):
                        self.fail("body entered without all locks")
        self.assertEqual(released, ["a"])

    def test_abrupt_process_exit_releases_managed_root_lock(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            annotations = self._managed(root / "held")
            control = self._managed(root / "control")
            ready, exit_now = context.Event(), context.Event()
            holder = context.Process(
                target=_exit_while_holding, args=(str(annotations), ready, exit_now)
            )
            holder.start()
            try:
                self.assertTrue(ready.wait(10))
                self.assertTrue(holder.is_alive())
                with self.assertRaises(OSError):
                    with record_lock.record_lock(annotations):
                        self.fail("record lock accepted while holder process held it")
                # Control: an unheld managed root with the same fixture still acquires,
                # so the refusal above is contention on the held root.
                with record_lock.record_lock(control):
                    pass
                exit_now.set()
                holder.join(10)
                self.assertFalse(holder.is_alive())
            finally:
                _stop(holder, exit_now)
            self.assertEqual(holder.exitcode, 0)
            with record_lock.record_lock(annotations):
                pass

    def test_later_managed_root_contention_unwinds_first_lock(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first, second = self._managed(root / "a"), self._managed(root / "b")
            ready, release = context.Event(), context.Event()
            holder = context.Process(
                target=_hold, args=(str(second), ready, release)
            )
            holder.start()
            try:
                self.assertTrue(ready.wait(10))
                result = context.Queue()
                with self.assertRaises(OSError):
                    with record_lock.record_locks([first, second]):
                        self.fail("body entered while second root was held")
                contender = context.Process(
                    target=_attempt, args=(str(first), result)
                )
                contender.start()
                contender.join(10)
                self.assertFalse(contender.is_alive())
                self.assertEqual(result.get(timeout=2), "acquired")
            finally:
                _stop(holder, release)
            self.assertEqual(holder.exitcode, 0)

    def test_missing_managed_lock_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            annotations = self._managed(Path(temp))
            (annotations.parent.parent / ".writer.lock").unlink()
            with self.assertRaises(OSError):
                with record_lock.record_lock(annotations):
                    self.fail("managed root without its lock was accepted")

    def test_missing_count_marker_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            annotations = self._managed(Path(temp))
            (annotations.parent.parent / "session-count.json").unlink()
            with self.assertRaises(OSError):
                with record_lock.record_lock(annotations):
                    self.fail("managed root without its count marker was accepted")

    def test_association_change_after_acquisition_fails_closed_and_unwinds(self):
        context = multiprocessing.get_context("spawn")
        real_managed_root = record_lock._managed_root
        real_existing_lock = record_lock._existing_lock
        held: list[Path] = []
        exercised: list[bool] = []

        @contextmanager
        def tracked_lock(path):
            with real_existing_lock(path):
                held.append(path)
                try:
                    yield
                finally:
                    held.pop()

        def associate(path):
            # Discovery sees the real association. Revalidation, while a root lock
            # is held, sees a different real managed root for the same path.
            if not held:
                return real_managed_root(path)
            exercised.append(True)
            return real_managed_root(other_annotations)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            annotations = self._managed(root / "held")
            other_annotations = self._managed(root / "other")
            with patch.object(record_lock, "_managed_root", side_effect=associate), \
                    patch.object(record_lock, "_existing_lock", side_effect=tracked_lock):
                with self.assertRaises(OSError):
                    with record_lock.record_locks([annotations]):
                        self.fail("body entered after managed association changed")
            self.assertTrue(exercised)
            result = context.Queue()
            contender = context.Process(target=_attempt, args=(str(annotations), result))
            contender.start()
            try:
                contender.join(10)
                self.assertFalse(contender.is_alive())
                self.assertEqual(result.get(timeout=2), "acquired")
            finally:
                if contender.is_alive():
                    contender.terminate()
                    contender.join(10)

    def test_writer_lock_holder_refuses_record_lock_until_release(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            annotations = self._managed(root)
            ready, release = context.Event(), context.Event()
            holder = context.Process(target=_hold_writer, args=(str(root), ready, release))
            holder.start()
            try:
                self.assertTrue(ready.wait(10))
                with self.assertRaises(OSError):
                    with record_lock.record_lock(annotations):
                        self.fail("record lock accepted while writer lock was held")
            finally:
                _stop(holder, release)
            self.assertEqual(holder.exitcode, 0)
            with record_lock.record_lock(annotations):
                pass

    def test_record_lock_holder_refuses_writer_lock_until_release(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            annotations = self._managed(root)
            ready, release = context.Event(), context.Event()
            holder = context.Process(target=_hold, args=(str(annotations), ready, release))
            holder.start()
            try:
                self.assertTrue(ready.wait(10))
                with self.assertRaises(OSError):
                    with writer_lock(root):
                        self.fail("writer lock accepted while record lock was held")
            finally:
                _stop(holder, release)
            self.assertEqual(holder.exitcode, 0)
            with writer_lock(root):
                pass


if __name__ == "__main__":
    unittest.main()
