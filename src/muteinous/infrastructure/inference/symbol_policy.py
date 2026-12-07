"""Shared policy for symbols whose spoken form may be omitted by normalization."""

from __future__ import annotations

import unicodedata


def is_spoken_symbol(char: str) -> bool:
    """Whether dropping this edge character might omit spoken content."""
    return unicodedata.category(char).startswith("S") or char in "#%&@*"
