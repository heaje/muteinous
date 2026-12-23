"""OS regional-setting detection contracts."""

from __future__ import annotations

import ctypes
import re
from types import SimpleNamespace
from typing import Any

import pytest

from muteinous.infrastructure.platform import region
from muteinous.infrastructure.platform.environment import CURRENT_OS, OperatingSystem


@pytest.mark.portable
@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({"LANG": "en_GB.UTF-8"}, "GB"),
        ({"LANG": "en_IE@euro"}, "IE"),
        ({"LANG": "en_ZA"}, "ZA"),
        ({"LANG": "en_US.UTF-8", "LC_ALL": "en_AU.UTF-8"}, "AU"),
        ({"LANG": "en_CA.UTF-8", "LC_ALL": ""}, "CA"),
        ({"LANG": "en_CA.UTF-8", "LC_ALL": "C"}, None),
        ({"LANG": "C.UTF-8"}, None),
        ({"LANG": "en"}, None),
        ({}, None),
    ],
)
def test_locale_territory_outside_windows(
    monkeypatch: pytest.MonkeyPatch,
    environment: dict[str, str],
    expected: str | None,
) -> None:
    monkeypatch.setattr(region, "CURRENT_OS", OperatingSystem.LINUX)
    for name in ("LC_ALL", "LANG"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    assert region.detect_country_code() == expected


@pytest.mark.portable
@pytest.mark.parametrize(("name", "expected"), [("NZ", "NZ"), (None, None)])
def test_windows_country_or_region_setting(
    monkeypatch: pytest.MonkeyPatch, name: str | None, expected: str | None
) -> None:
    def get_geo_name(buffer: Any, size: int) -> int:
        if name is None:
            return 0
        buffer.value = name
        return len(name) + 1

    kernel32 = SimpleNamespace(GetUserDefaultGeoName=get_geo_name)
    monkeypatch.setattr(region, "CURRENT_OS", OperatingSystem.WINDOWS)
    monkeypatch.setattr(
        ctypes, "windll", SimpleNamespace(kernel32=kernel32), raising=False
    )
    # The locale must not stand in for the Windows setting.
    monkeypatch.setenv("LANG", "en_ZA.UTF-8")
    assert region.detect_country_code() == expected


@pytest.mark.portable
def test_host_detection_returns_a_country_code_or_nothing() -> None:
    code = region.detect_country_code()
    if CURRENT_OS is OperatingSystem.WINDOWS:
        assert code is not None
    assert code is None or re.fullmatch(r"[A-Z]{2}|[0-9]{3}", code)
