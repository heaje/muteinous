"""Application data root selection across supported operating systems."""

from pathlib import Path

import pytest

from muteinous.infrastructure.platform import app_root
from muteinous.infrastructure.platform.environment import OperatingSystem

pytestmark = pytest.mark.portable


@pytest.mark.parametrize(
    ("system", "environment", "expected"),
    [
        (
            OperatingSystem.WINDOWS,
            "LOCALAPPDATA",
            Path.home() / "local" / "Muteinous",
        ),
        (
            OperatingSystem.MACOS,
            None,
            Path.home() / "Library" / "Application Support" / "Muteinous",
        ),
        (OperatingSystem.LINUX, "XDG_DATA_HOME", Path.home() / "xdg" / "muteinous"),
    ],
)
def test_default_root_platform_branches(
    monkeypatch: pytest.MonkeyPatch,
    system: OperatingSystem,
    environment: str | None,
    expected: Path,
) -> None:
    monkeypatch.setattr(app_root, "CURRENT_OS", system)
    monkeypatch.setenv("LOCALAPPDATA", str(Path.home() / "local"))
    monkeypatch.setenv("XDG_DATA_HOME", str(Path.home() / "xdg"))
    assert app_root.default_app_root() == expected


@pytest.mark.parametrize("value", ["", "relative"])
@pytest.mark.parametrize(
    ("system", "fallback"),
    [
        (
            OperatingSystem.WINDOWS,
            Path.home() / "AppData" / "Local" / "Muteinous",
        ),
        (OperatingSystem.LINUX, Path.home() / ".local" / "share" / "muteinous"),
    ],
)
def test_ignores_empty_or_relative_environment(
    monkeypatch: pytest.MonkeyPatch,
    system: OperatingSystem,
    fallback: Path,
    value: str,
) -> None:
    monkeypatch.setattr(app_root, "CURRENT_OS", system)
    monkeypatch.setenv("LOCALAPPDATA", value)
    monkeypatch.setenv("XDG_DATA_HOME", value)
    assert app_root.default_app_root() == fallback
