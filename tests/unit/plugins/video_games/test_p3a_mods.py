import sys
from collections.abc import Iterable
from pathlib import Path

import pytest

from muteinous.plugins.video_games.p3a_mods import (
    ModProblem,
    check_mod_route,
)
from tests.support.p3a import build_p3a

pytestmark = pytest.mark.portable


def setup_game(path: Path, *, mods: bool = True) -> None:
    (path / "p3a_tool.exe").write_bytes(b"")
    if mods:
        (path / "mods").mkdir()


def archive(
    path: Path, entries: Iterable[tuple[str, bytes, int]] = (), version: int = 1200
) -> None:
    path.write_bytes(build_p3a(list(entries), version=version))


def test_route_found_without_mods_folder(tmp_path: Path) -> None:
    setup_game(tmp_path, mods=False)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.destination == "mods/muteinous.p3a"
    assert result.problems == {}


def test_existing_mod_folder_name_is_preserved(tmp_path: Path) -> None:
    setup_game(tmp_path)
    (tmp_path / "mods").rename(tmp_path / "Mods")
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.destination == "Mods/muteinous.p3a"
    assert result.problems == {}


def test_no_tool_returns_no_route(tmp_path: Path) -> None:
    (tmp_path / "mods").mkdir()
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.NO_ROUTE}


def test_archive_in_subfolder_returns_no_route(tmp_path: Path) -> None:
    setup_game(tmp_path)
    (tmp_path / "nested").mkdir()
    archive(tmp_path / "nested" / "base.p3a", [("sound", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("nested/base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.NO_ROUTE}


def test_old_source_version_returns_no_route(tmp_path: Path) -> None:
    setup_game(tmp_path)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)], version=1100)
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.NO_ROUTE}


def test_entry_in_mod_conflicts_only_matching_line(tmp_path: Path) -> None:
    setup_game(tmp_path)
    archive(
        tmp_path / "base.p3a",
        [("sound", b"x", 0), ("other", b"x", 0)],
    )
    archive(tmp_path / "mods" / "extra.p3a", [("SOUND", b"x", 0)])
    result = check_mod_route(
        tmp_path, {"matched": ("base.p3a", "sound"), "clear": ("base.p3a", "other")}
    )
    assert result.problems == {"matched": ModProblem.CONFLICT}


def test_entry_in_second_base_conflicts(tmp_path: Path) -> None:
    setup_game(tmp_path)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    archive(tmp_path / "second.p3a", [("SOUND", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}


if sys.platform != "win32":
    # Creating file symlinks needs extra rights on Windows.
    def test_symlinked_mod_archive_conflicts(tmp_path: Path) -> None:
        setup_game(tmp_path)
        archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
        outside = tmp_path / "outside"
        outside.mkdir()
        target = outside / "other.p3a"
        archive(target, [("sound", b"x", 0)])
        link = tmp_path / "mods" / "other.p3a"
        link.symlink_to(target)

        result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
        assert result.problems == {"line": ModProblem.CONFLICT}


def test_existing_mod_archive_conflicts_unless_managed(tmp_path: Path) -> None:
    setup_game(tmp_path)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    archive(tmp_path / "mods" / "muteinous.p3a", [("other", b"x", 0)])
    lines = {"line": ("base.p3a", "sound")}
    result = check_mod_route(tmp_path, lines)
    assert result.problems == {"line": ModProblem.CONFLICT}
    managed_result = check_mod_route(
        tmp_path, lines, managed=lambda relative: relative == "mods/muteinous.p3a"
    )
    assert managed_result.problems == {}


def test_unreadable_mod_archive_conflicts(tmp_path: Path) -> None:
    setup_game(tmp_path)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    (tmp_path / "mods" / "broken.p3a").write_bytes(b"junk")
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}
