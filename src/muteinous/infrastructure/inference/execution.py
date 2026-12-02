"""Bounded subprocess execution with cancellation and operation timeouts."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Iterator

Cancelled = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    exit_code: int | None
    cancelled: bool
    timed_out: bool
    launch_error: str | None
    stdout: bytes
    stderr: bytes
    stdout_truncated: bool
    stderr_truncated: bool


@dataclass(frozen=True, slots=True)
class StreamExecutionOutcome:
    exit_code: int | None
    cancelled: bool
    timed_out: bool
    launch_error: str | None
    stderr: bytes
    stderr_truncated: bool


class _Capture:
    def __init__(self, stream: IO[bytes], cap: int) -> None:
        self.data = bytearray()
        self.truncated = False
        self.stream = stream
        self.cap = cap

    def read(self) -> None:
        while chunk := self.stream.read(65536):
            remaining = self.cap - len(self.data)
            if remaining > 0:
                self.data.extend(chunk[:remaining])
            if len(chunk) > remaining:
                self.truncated = True


class _StreamingProcess:
    def __init__(
        self,
        process: subprocess.Popen[bytes],
        *,
        cancelled: Cancelled,
        block_size: int,
        timeout: float | None,
        stderr_limit: int,
    ) -> None:
        assert process.stdout is not None and process.stderr is not None
        self.process = process
        self.stdout = process.stdout
        self.stderr = _Capture(process.stderr, stderr_limit)
        self.block_size = block_size
        self.started = time.monotonic()
        self.cancelled_check = cancelled
        self.stop_event = threading.Event()
        self.finished = False
        self.stdout_exhausted = False
        self.cancelled = False
        self.timed_out = False
        self.outcome: StreamExecutionOutcome | None = None
        self.stderr_reader = threading.Thread(target=self.stderr.read, daemon=True)
        self.watchdog = threading.Thread(
            target=self._watch,
            args=(timeout,),
            daemon=True,
        )
        self.stderr_reader.start()
        self.watchdog.start()

    def _watch(self, timeout: float | None) -> None:
        while not self.stop_event.wait(0.02) and self.process.poll() is None:
            if self.cancelled_check():
                self.cancelled = True
                _stop_process_tree(self.process)
                return
            if timeout is not None and time.monotonic() - self.started >= timeout:
                self.timed_out = True
                _stop_process_tree(self.process)
                return

    def blocks(self) -> Iterator[bytes]:
        exhausted = False
        try:
            while block := self.stdout.read(self.block_size):
                yield block
            exhausted = True
            self.stdout_exhausted = True
        finally:
            self.stdout_exhausted = exhausted
            self.close()

    def close(self) -> None:
        if self.finished:
            return
        # Closing before stdout reaches EOF is an explicit early stop.
        if self.process.poll() is None and not self.stdout_exhausted:
            _stop_process_tree(self.process)
        self.stop_event.set()
        self.process.wait()
        self.watchdog.join()
        self.stdout.close()
        self.stderr_reader.join()
        self.outcome = StreamExecutionOutcome(
            self.process.returncode,
            self.cancelled,
            self.timed_out,
            None,
            bytes(self.stderr.data),
            self.stderr.truncated,
        )
        self.finished = True


@contextmanager
def stream_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    cancelled: Cancelled = lambda: False,
    block_size: int,
    timeout: float | None = None,
    stderr_limit: int = 1024 * 1024,
) -> Iterator[_StreamingProcess | _FailedStreamingProcess]:
    """Yield bounded stdout blocks while draining and capping stderr."""
    if (
        not argv
        or not all(isinstance(part, str) and part for part in argv)
        or type(block_size) is not int
        or block_size <= 0
        or type(stderr_limit) is not int
        or stderr_limit < 0
        or (timeout is not None and (timeout <= 0 or not float(timeout) < float("inf")))
    ):
        raise ValueError("Invalid process execution arguments")
    try:
        if os.name == "nt":
            process = subprocess.Popen(
                list(argv),
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        else:
            process = subprocess.Popen(
                list(argv),
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                start_new_session=True,
            )
    except OSError as exc:
        yield _FailedStreamingProcess(str(exc))
        return
    runner = _StreamingProcess(
        process,
        cancelled=cancelled,
        block_size=block_size,
        timeout=timeout,
        stderr_limit=stderr_limit,
    )
    try:
        yield runner
    finally:
        runner.close()


class _FailedStreamingProcess:
    def __init__(self, error: str) -> None:
        self.outcome = StreamExecutionOutcome(None, False, False, error, b"", False)

    def blocks(self) -> Iterator[bytes]:
        return iter(())

    def close(self) -> None:
        pass


def run_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    cancelled: Cancelled = lambda: False,
    timeout: float | None = None,
    output_limit: int = 1024 * 1024,
) -> ExecutionOutcome:
    """Run argv without a shell and return only bounded captured output."""
    if (
        not argv
        or not all(isinstance(part, str) and part for part in argv)
        or type(output_limit) is not int
        or output_limit < 0
        or (timeout is not None and (timeout <= 0 or not float(timeout) < float("inf")))
    ):
        raise ValueError("Invalid process execution arguments")
    try:
        if os.name == "nt":
            process = subprocess.Popen(
                list(argv),
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        else:
            process = subprocess.Popen(
                list(argv),
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                start_new_session=True,
            )
    except OSError as exc:
        return ExecutionOutcome(None, False, False, str(exc), b"", b"", False, False)

    assert process.stdout is not None and process.stderr is not None
    stdout = _Capture(process.stdout, output_limit)
    stderr = _Capture(process.stderr, output_limit)
    readers = (
        threading.Thread(target=stdout.read, daemon=True),
        threading.Thread(target=stderr.read, daemon=True),
    )
    for reader in readers:
        reader.start()

    started = time.monotonic()
    was_cancelled = False
    timed_out = False
    while process.poll() is None:
        if cancelled():
            was_cancelled = True
            _stop_process_tree(process)
            break
        if timeout is not None and time.monotonic() - started >= timeout:
            timed_out = True
            _stop_process_tree(process)
            break
        time.sleep(0.02)
    exit_code = process.wait()
    for reader in readers:
        reader.join()
    return ExecutionOutcome(
        exit_code,
        was_cancelled,
        timed_out,
        None,
        bytes(stdout.data),
        bytes(stderr.data),
        stdout.truncated,
        stderr.truncated,
    )


def _stop_process_tree(process: subprocess.Popen[bytes]) -> None:
    """Terminate process group/tree and wait for the direct child.

    Windows uses ``taskkill /T`` where available. If that utility is unavailable,
    direct-child termination is the fallback and detached descendants may remain.
    """
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=5,
                shell=False,
            )
        except OSError, subprocess.TimeoutExpired:
            process.terminate()
    else:
        killpg = getattr(os, "killpg")
        try:
            killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            try:
                killpg(process.pid, getattr(signal, "SIGKILL"))
            except ProcessLookupError:
                pass
    if process.poll() is None:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
