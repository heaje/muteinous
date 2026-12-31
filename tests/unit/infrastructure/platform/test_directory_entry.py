from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace

import pytest

from muteinous.infrastructure.platform import directory_entry

pytestmark = pytest.mark.portable


def test_matching_names_returns_exact_and_casefold_matches(tmp_path: Path) -> None:
    (tmp_path / "Stored.Name").write_bytes(b"x")

    assert directory_entry.matching_names(tmp_path, "Stored.Name") == ["Stored.Name"]
    assert directory_entry.matching_names(tmp_path, "stored.name") == ["Stored.Name"]
    assert directory_entry.matching_names(tmp_path, "missing.name") == []


@pytest.mark.parametrize("query_result", [True, None])
def test_case_sensitive_or_failed_query_falls_back_to_listing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    query_result: bool | None,
) -> None:
    (tmp_path / "Stored.Name").write_bytes(b"x")
    monkeypatch.setattr(directory_entry, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(
        directory_entry, "_case_sensitive_directory", lambda directory: query_result
    )

    assert directory_entry.matching_names(tmp_path, "stored.name") == ["Stored.Name"]


def test_windows_short_alias_returns_long_stored_name(tmp_path: Path) -> None:
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_short_path = kernel32.GetShortPathNameW
        get_short_path.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        get_short_path.restype = wintypes.DWORD
        stored = tmp_path / "long distinct filename.bin"
        stored.write_bytes(b"x")
        buffer = ctypes.create_unicode_buffer(32768)
        length = get_short_path(str(stored), buffer, len(buffer))
        if length and length < len(buffer):
            alias = Path(buffer.value).name
            if alias.casefold() != stored.name.casefold():
                assert directory_entry.matching_names(tmp_path, alias) == [stored.name]
