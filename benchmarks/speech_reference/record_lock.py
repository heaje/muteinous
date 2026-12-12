"""Coordination with the interface's managed state-root writer lock.

Unmarked historical directories are standalone and deliberately require no
lockfile; writers outside this interface are not coordinated.
"""
from __future__ import annotations

import json
import os
import re
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Iterable, Iterator

@contextmanager
def _existing_lock(path: Path) -> Iterator[None]:
    """Acquire an existing interface lock without modifying its contents."""
    with path.open("r+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _managed_root(value: Path) -> Path | None:
    path = Path(value).resolve()
    if path.name == "annotations" and re.fullmatch(r"session-\d+", path.parent.name):
        candidate = path.parent.parent
    elif path.name == "judgments" and re.fullmatch(r"run-\d+", path.parent.name) and re.fullmatch(
        r"session-\d+", path.parent.parent.name
    ):
        candidate = path.parent.parent.parent
    else:
        return None
    count, lock = candidate / "session-count.json", candidate / ".writer.lock"
    if not count.exists() and not lock.exists():
        return None
    if not lock.is_file():
        raise OSError(f"managed state lock is missing or invalid: {lock}")
    if not count.is_file():
        raise OSError(f"managed state marker is missing or invalid: {count}")
    try:
        metadata = json.loads(count.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise OSError("invalid managed state count") from error
    if (
        not isinstance(metadata, dict)
        or type(metadata.get("count")) is not int or metadata["count"] < 1
        or not isinstance(metadata.get("state_id"), str)
        or not re.fullmatch(r"[0-9a-f]{32}", metadata["state_id"])
    ):
        raise OSError("invalid managed state identity")
    return candidate


@contextmanager
def record_locks(directories: Iterable[Path]) -> Iterator[None]:
    """Lock recognized managed roots, while leaving standalone records untouched."""
    paths = sorted({Path(path).resolve() for path in directories}, key=lambda p: str(p).casefold())
    discovered = {path: _managed_root(path) for path in paths}
    roots = sorted({root for root in discovered.values() if root is not None},
                   key=lambda p: str(p).casefold())
    with ExitStack() as stack:
        for root in roots:
            lock = root / ".writer.lock"
            stack.enter_context(_existing_lock(lock))
            # Revalidate every path/root association while all locks are held.
            for path in paths:
                if _managed_root(path) != discovered[path]:
                    raise OSError("managed state root changed during lock acquisition")
        yield


@contextmanager
def record_lock(directory: Path) -> Iterator[None]:
    with record_locks([directory]):
        yield
