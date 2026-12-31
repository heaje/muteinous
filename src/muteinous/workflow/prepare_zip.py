"""ZIP sound segment identification for preparation."""

from __future__ import annotations


def zip_parts(segment_id: str, native_encoding: str) -> tuple[str, str] | None:
    """Return the archive and entry for a directly stored supported sound."""
    if not segment_id.startswith("zip:"):
        return None
    parts = segment_id[4:].split("::")
    if len(parts) != 2:
        return None
    archive, entry = parts
    supported = (
        native_encoding.startswith("wav-pcm-")
        or native_encoding.startswith("wav-extensible-pcm-")
        or native_encoding in ("wav-ms-adpcm", "wav-ima-adpcm", "opus", "mp3", "vorbis")
    )
    if not supported or (
        native_encoding == "opus" and entry.casefold().endswith(".wem")
    ):
        return None
    return archive, entry
