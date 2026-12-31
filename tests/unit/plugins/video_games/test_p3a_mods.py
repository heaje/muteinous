import os
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest

import muteinous.plugins.video_games.p3a_mods as p3a_mods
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


def test_no_tool_rewrites(tmp_path: Path) -> None:
    (tmp_path / "mods").mkdir()
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {}
    assert result.rewrites == frozenset({"line"})


def test_archive_in_subfolder_rewrites(tmp_path: Path) -> None:
    setup_game(tmp_path)
    (tmp_path / "nested").mkdir()
    archive(tmp_path / "nested" / "base.p3a", [("sound", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("nested/base.p3a", "sound")})
    assert result.problems == {}
    assert result.rewrites == frozenset({"line"})


def test_old_source_version_rewrites(tmp_path: Path) -> None:
    setup_game(tmp_path)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)], version=1100)
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {}
    assert result.rewrites == frozenset({"line"})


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


@pytest.mark.parametrize("where", ["root", "mods"])
def test_mod_route_conflicts_with_loose_file(tmp_path: Path, where: str) -> None:
    setup_game(tmp_path)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    loose = tmp_path / "sound" if where == "root" else tmp_path / "mods" / "sound"
    loose.write_bytes(b"x")

    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})

    assert result.destination == "mods/muteinous.p3a"
    assert result.problems == {"line": ModProblem.CONFLICT}


def test_mod_route_conflicts_with_subfolder_archive(tmp_path: Path) -> None:
    setup_game(tmp_path)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    (tmp_path / "nested").mkdir()
    archive(tmp_path / "nested" / "other.p3a", [("sound", b"x", 0)])

    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})

    assert result.destination == "mods/muteinous.p3a"
    assert result.problems == {"line": ModProblem.CONFLICT}


def test_rewrite_conflicts_with_duplicate_and_other_archive(tmp_path: Path) -> None:
    (tmp_path / "nested").mkdir()
    archive(tmp_path / "nested" / "base.p3a", [("sound", b"x", 0), ("SOUND", b"x", 0)])
    archive(tmp_path / "other.p3a", [("sound", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("nested/base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}


@pytest.mark.parametrize("where", ["root", "mods", "source-parent"])
def test_rewrite_conflicts_with_loose_file(tmp_path: Path, where: str) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "mods").mkdir()
    archive(tmp_path / "nested" / "base.p3a", [("sound", b"x", 0)])
    loose = {
        "root": tmp_path / "sound",
        "mods": tmp_path / "mods" / "sound",
        "source-parent": tmp_path / "nested" / "sound",
    }[where]
    loose.write_bytes(b"x")
    result = check_mod_route(tmp_path, {"line": ("nested/base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}


def test_rewrite_conflicts_with_mod_archive_and_unreadable_archive(
    tmp_path: Path,
) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "mods").mkdir()
    archive(tmp_path / "nested" / "base.p3a", [("sound", b"x", 0)])
    (tmp_path / "mods" / "broken.p3a").write_bytes(b"junk")
    result = check_mod_route(tmp_path, {"line": ("nested/base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}


def test_rewrite_conflicts_with_readable_mod_archive(tmp_path: Path) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "mods").mkdir()
    archive(tmp_path / "nested" / "base.p3a", [("sound", b"x", 0)])
    archive(tmp_path / "mods" / "extra.p3a", [("sound", b"x", 0)])
    result = check_mod_route(tmp_path, {"line": ("nested/base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}


def test_rewrite_conflicts_if_directory_is_unlistable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "nested").mkdir()
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    original = os.scandir

    def scandir(path: str | os.PathLike[str]) -> Iterator[os.DirEntry[str]]:
        if Path(path).name == "nested":
            raise PermissionError
        return original(path)

    monkeypatch.setattr(os, "scandir", scandir)
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}


def test_rewrite_conflicts_if_directory_is_linked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "nested").mkdir()
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    monkeypatch.setattr(
        p3a_mods,
        "_is_link_or_reparse",
        lambda entry: Path(entry.path).name == "nested",
    )
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}


if sys.platform == "linux":

    def test_rewrite_conflicts_with_case_variant_archive(tmp_path: Path) -> None:
        (tmp_path / "nested").mkdir()
        archive(tmp_path / "nested" / "Voice.p3a", [("sound", b"x", 0)])
        archive(tmp_path / "nested" / "voice.p3a", [("sound", b"x", 0)])
        result = check_mod_route(tmp_path, {"line": ("nested/Voice.p3a", "sound")})
        assert result.problems == {"line": ModProblem.CONFLICT}


if sys.platform != "win32":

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


def test_rewrite_ignores_managed_added_file(tmp_path: Path) -> None:
    (tmp_path / "nested").mkdir()
    archive(tmp_path / "nested" / "base.p3a", [("sound", b"x", 0)])
    archive(tmp_path / "added.p3a", [("sound", b"x", 0)])
    result = check_mod_route(
        tmp_path,
        {"line": ("nested/base.p3a", "sound")},
        managed=lambda relative: relative == "added.p3a",
    )
    assert result.rewrites == frozenset({"line"})


def test_mixed_mod_route_and_rewrite(tmp_path: Path) -> None:
    setup_game(tmp_path)
    (tmp_path / "nested").mkdir()
    archive(tmp_path / "base.p3a", [("root sound", b"x", 0)])
    archive(tmp_path / "nested" / "other.p3a", [("nested sound", b"x", 0)])
    result = check_mod_route(
        tmp_path,
        {
            "root": ("base.p3a", "root sound"),
            "nested": ("nested/other.p3a", "nested sound"),
        },
    )
    assert result.destination == "mods/muteinous.p3a"
    assert result.problems == {}
    assert result.rewrites == frozenset({"nested"})


def test_missing_rewrite_source_is_unusable(tmp_path: Path) -> None:
    result = check_mod_route(tmp_path, {"line": ("missing.p3a", "sound")})
    assert result.problems == {"line": ModProblem.UNUSABLE}


def test_unreadable_mod_archive_conflicts(tmp_path: Path) -> None:
    setup_game(tmp_path)
    archive(tmp_path / "base.p3a", [("sound", b"x", 0)])
    (tmp_path / "mods" / "broken.p3a").write_bytes(b"junk")
    result = check_mod_route(tmp_path, {"line": ("base.p3a", "sound")})
    assert result.problems == {"line": ModProblem.CONFLICT}
