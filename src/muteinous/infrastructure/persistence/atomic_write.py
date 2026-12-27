"""Atomic text-file replacement for persistence stores."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from pathlib import Path


def write_text_atomically(
    path: Path, text: str, *, write_error: Callable[[OSError], Exception]
) -> None:
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = stream.name
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise write_error(exc) from exc
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)
