"""Read the operating system's regional setting as a country code."""

from __future__ import annotations

import ctypes
import os
import re
from collections.abc import Mapping

from muteinous.infrastructure.platform.environment import CURRENT_OS, OperatingSystem

_LOCALE = re.compile(r"[a-z]{2,3}_([A-Z]{2})(?:[.@].*)?", re.ASCII)


def _windows_country_code() -> str | None:
    """Read the Windows "Country or region" setting."""
    try:
        buffer = ctypes.create_unicode_buffer(16)
        if not ctypes.windll.kernel32.GetUserDefaultGeoName(buffer, len(buffer)):
            return None
    except AttributeError, OSError:
        return None
    return buffer.value or None


def _locale_country_code(environment: Mapping[str, str]) -> str | None:
    value = environment.get("LC_ALL") or environment.get("LANG") or ""
    match = _LOCALE.fullmatch(value)
    return match.group(1) if match else None


def detect_country_code() -> str | None:
    """Return the OS regional country code, or None when it is unavailable.

    Windows uses the user's "Country or region" setting. Other systems use the
    territory of the ``LC_ALL`` or ``LANG`` locale variable.
    """
    if CURRENT_OS is OperatingSystem.WINDOWS:
        return _windows_country_code()
    return _locale_country_code(os.environ)
