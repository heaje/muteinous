"""Shared primitives for pinned HTTPS artifact downloads."""

from __future__ import annotations

import hashlib
import urllib.parse
import urllib.request
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any, BinaryIO


class InstallState(Enum):
    READY = "ready"
    UNSELECTED = "unselected"
    ABSENT = "absent"
    DAMAGED = "damaged"
    UNSUPPORTED = "unsupported"


def fetch_https(
    url: str,
    output: BinaryIO,
    cancelled: Callable[[], bool],
    progress: Callable[[int, Any], None] | None,
    *,
    cancelled_error: Callable[[], Exception],
    non_https_error: Callable[[], Exception],
) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "muteinous"})
    with urllib.request.urlopen(request, timeout=60) as response:
        if urllib.parse.urlsplit(response.geturl()).scheme.lower() != "https":
            raise non_https_error()
        received = 0
        while True:
            if cancelled():
                raise cancelled_error()
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            output.write(chunk)
            received += len(chunk)
            if progress is not None:
                progress(received, response.headers)


class BoundedOutput:
    def __init__(
        self,
        output: BinaryIO,
        limit: int,
        exceeded_error: Callable[[], Exception],
    ) -> None:
        self._output = output
        self._limit = limit
        self._exceeded_error = exceeded_error
        self._written = 0

    def write(self, data: bytes) -> int:
        if self._written + len(data) > self._limit:
            raise self._exceeded_error()
        written = self._output.write(data)
        self._written += written
        return written


def hash_file(path: Path) -> tuple[int, str]:
    hasher = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            hasher.update(chunk)
    return size, hasher.hexdigest()
