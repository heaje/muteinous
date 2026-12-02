"""Bounded subprocess execution with cancellation and operation timeouts."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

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
