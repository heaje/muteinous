"""Shared content-first archive entry classification."""

from __future__ import annotations

from collections.abc import Sequence

from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.containers.vpk import SIGNATURE_BYTES


def suffix(name: str) -> str:
    basename = next(
        (part for part in reversed(name.split("/")) if part not in ("", ".")), ""
    )
    if "." not in basename.lstrip("."):
        return ""
    dot = basename.rfind(".")
    return basename[dot:].casefold()


def claim(inner: Sequence[AudioFormat], name: str, head: bytes) -> AudioFormat | None:
    for fmt in inner:
        if fmt.matches_head(head):
            return fmt
    ext = suffix(name)
    return next((fmt for fmt in inner if ext in fmt.suffixes), None)


def nested_archive(name: str, head: bytes) -> bool:
    ext = suffix(name)
    return ext in {".zip", ".vpk"} or head.startswith(
        (b"PK\x03\x04", b"PK\x05\x06", SIGNATURE_BYTES)
    )
