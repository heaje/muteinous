"""Controlled Windows drive-type adapter tests."""

from __future__ import annotations

import ctypes
import sys
from unittest.mock import Mock

import pytest

from muteinous.infrastructure.platform import windows_drives


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drive API")
@pytest.mark.parametrize("drive_type", range(7))
def test_network_drive_matches_only_drive_remote(
    monkeypatch: pytest.MonkeyPatch, drive_type: int
) -> None:
    native = Mock(return_value=drive_type)
    loader = Mock(return_value=type("Kernel", (), {"GetDriveTypeW": native})())
    monkeypatch.setattr(ctypes, "WinDLL", loader)

    assert windows_drives.is_network_drive("X:\\") is (drive_type == 4)
    loader.assert_called_once_with("kernel32.dll")
    native.assert_called_once_with("X:\\")
    assert native.argtypes
    assert native.restype
