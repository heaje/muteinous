"""Synthetic launcher metadata and bounded read-only probing contracts."""

from __future__ import annotations

import builtins
import io
import json
import ntpath
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest

from muteinous.infrastructure.platform.environment import OperatingSystem
from muteinous.plugins.video_games import discovery
from muteinous.plugins.video_games.discovery import (
    _registry,
    context,
    probe,
    providers,
    service,
)
from muteinous.plugins.video_games.discovery.providers import epic
from muteinous.plugins.video_games.discovery.providers.base import InstallationProvider
from muteinous.plugins.video_games.discovery.providers.epic import EpicProvider
from muteinous.plugins.video_games.discovery.providers.gog import GOGProvider
from muteinous.plugins.video_games.discovery.providers.steam import SteamProvider


def _vdf_path(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace('"', '\\"')


@pytest.fixture(autouse=True)
def synthetic_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "synthetic-home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    return home


def _default_discovery(os: OperatingSystem) -> discovery.DiscoveryResult:
    return service._discover(
        context.DiscoveryContext(lambda: False, os=os),
        (SteamProvider(), EpicProvider(), GOGProvider()),
    )


def _steam_manifest(library: Path, folder: str, app: int = 1) -> Path:
    steamapps = library / "steamapps"
    steamapps.mkdir(parents=True, exist_ok=True)
    manifest = steamapps / f"appmanifest_{app}.acf"
    manifest.write_text(
        f'"AppState" {{ "appid" "{app}" "name" "Synthetic" "installdir" "{folder}" }}',
        encoding="utf-8",
    )
    return manifest


def _epic_manifest(
    directory: Path, installation: Path, name: str = "Synthetic"
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "synthetic.item"
    manifest.write_text(
        json.dumps({"InstallLocation": str(installation), "DisplayName": name}),
        encoding="utf-8",
    )
    return manifest


def _discover(
    steam_roots: tuple[Path, ...] = (),
    epic: Path | None = None,
    gog: tuple[tuple[object, object], ...] = (),
) -> discovery.DiscoveryResult:
    return service._discover(
        context.DiscoveryContext(lambda: False), _providers(steam_roots, epic, gog)
    )


def _providers(
    steam_roots: tuple[Path, ...] = (),
    epic: Path | None = None,
    gog: tuple[tuple[object, object], ...] = (),
) -> tuple[InstallationProvider, ...]:
    return (
        SteamProvider(lambda state: steam_roots),
        EpicProvider(lambda state: epic),
        GOGProvider(lambda state: gog),
    )


@pytest.mark.portable
def test_launcher_candidates_and_deduplication(tmp_path: Path) -> None:
    steam = tmp_path / "steam"
    other = tmp_path / "other library"
    game = other / "steamapps/common/Synthetic"
    game.mkdir(parents=True)
    primary = steam / "steamapps/common/Primary"
    primary.mkdir(parents=True)
    _steam_manifest(steam, "Primary")
    _steam_manifest(other, "Synthetic")
    config = steam / "config"
    config.mkdir()
    (config / "libraryfolders.vdf").write_text(
        f'"libraryfolders" {{ "0" {{ "path" "{_vdf_path(steam)}" }} '
        f'"1" {{ "path" "{_vdf_path(other)}" "apps" {{ "1" "123" }} }} }}',
        encoding="utf-8",
    )
    epic_dir = tmp_path / "epic"
    _epic_manifest(epic_dir, game)
    gog_game = tmp_path / "gog"
    gog_game.mkdir()
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    result = _discover((steam,), epic_dir, ((str(gog_game), "GOG synthetic"),))

    by_path = {candidate.path: candidate for candidate in result.candidates}
    assert set(by_path) == {primary, game, gog_game}
    assert by_path[game].sources == ("steam", "epic")
    assert by_path[gog_game].sources == ("gog",)
    assert all(c.availability == "available" for c in result.candidates)
    assert not result.issues
    assert not result.truncated
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


@pytest.mark.skipif(sys.platform != "win32", reason="case-insensitive Steam paths")
def test_steam_deduplicates_stale_roots_by_resolved_directory(
    tmp_path: Path,
) -> None:
    steam = tmp_path / "Steam"
    _steam_manifest(steam, "Missing installation")
    differently_spelled = Path(str(steam).swapcase())

    result = _discover((steam, differently_spelled))

    assert len(result.candidates) == 1
    assert result.candidates[0].availability == "missing"


@pytest.mark.portable
def test_absent_store_metadata_is_silent_but_missing_libraries_are_reported(
    tmp_path: Path,
) -> None:
    missing_epic = tmp_path / "missing epic manifests"
    assert not _discover(epic=missing_epic).candidates
    assert not _discover(epic=missing_epic).issues

    missing_steam = tmp_path / "missing steam"
    absent_roots = _discover((missing_steam,))
    assert not absent_roots.candidates
    assert not absent_roots.issues

    steam = tmp_path / "steam"
    game = steam / "steamapps/common/Synthetic"
    game.mkdir(parents=True)
    _steam_manifest(steam, "Synthetic")
    no_vdf = _discover((steam,))
    assert [
        (candidate.path, candidate.availability) for candidate in no_vdf.candidates
    ] == [(game, "available")]
    assert not no_vdf.issues

    other = tmp_path / "other"
    other_game = other / "steamapps/common/Other"
    other_game.mkdir(parents=True)
    _steam_manifest(other, "Other")
    library_file = steam / "config/libraryfolders.vdf"
    library_file.parent.mkdir()
    (tmp_path / "unplugged").mkdir()
    library_file.write_text(
        f'"libraryfolders" {{ "1" "{_vdf_path(other)}" '
        f'"2" "{_vdf_path(tmp_path / "unplugged")}" }}',
        encoding="utf-8",
    )
    (tmp_path / "unplugged").rmdir()

    with_missing_library = _discover((steam,))
    assert {candidate.path for candidate in with_missing_library.candidates} == {
        game,
        other_game,
    }
    assert any("unplugged" in issue for issue in with_missing_library.issues)


@pytest.mark.portable
def test_epic_manifests_path_must_be_an_ordinary_directory(
    tmp_path: Path,
) -> None:
    manifests_file = tmp_path / "manifests"
    manifests_file.write_text("not a directory", encoding="utf-8")

    result = _discover(epic=manifests_file)

    assert not result.candidates
    assert result.issues


@pytest.mark.portable
def test_epic_incomplete_install_is_reported_but_candidate_is_listed(
    tmp_path: Path,
) -> None:
    installation = tmp_path / "installation"
    installation.mkdir()
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    manifest = manifests / "incomplete.item"
    manifest.write_text(
        json.dumps(
            {
                "InstallLocation": str(installation),
                "DisplayName": "Synthetic",
                "bIsIncompleteInstall": True,
            }
        ),
        encoding="utf-8",
    )

    result = _discover(epic=manifests)

    assert result.issues
    assert any(manifest.name in issue for issue in result.issues)
    assert any(
        candidate.path == installation and candidate.availability == "available"
        for candidate in result.candidates
    )


@pytest.mark.portable
def test_epic_current_installation_log_uses_latest_non_child_records(
    tmp_path: Path,
) -> None:
    data = tmp_path / "epic-data"
    data.mkdir()
    replaced = tmp_path / "superseded"
    game_a = tmp_path / "Game A"
    game_b = tmp_path / "Game B"
    child = tmp_path / "Child"
    for path in (replaced, game_a, game_b, child):
        path.mkdir()
    _epic_manifest(data / "Manifests", game_a, name=game_a.name)
    lines = [
        {"version": 1, "entries": 0},
        {"installationId": "a", "dir": str(replaced), "complete": False},
        {"installationId": "a", "dir": str(game_a), "complete": True},
        {"installationId": "b", "dir": str(game_b), "complete": False},
        {
            "installationId": "child",
            "parentInstallationId": "a",
            "dir": str(child),
        },
    ]
    (data / "installations.jsonl").write_text(
        "\n".join(json.dumps(line) for line in lines), encoding="utf-8"
    )

    result = service._discover(
        context.DiscoveryContext(lambda: False),
        (EpicProvider(data_folders=lambda state: (data,)),),
    )

    assert [
        (candidate.path, candidate.name, candidate.sources)
        for candidate in result.candidates
    ] == [
        (game_a, game_a.name, ("epic",)),
        (game_b, game_b.name, ("epic",)),
    ]
    assert len(result.issues) == 1
    assert "incomplete installation" in result.issues[0]


@pytest.mark.portable
def test_epic_installation_log_reports_bad_lines_and_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "epic-data"
    data.mkdir()
    valid = tmp_path / "valid"
    invalid_dir = tmp_path / "not-a-dir"
    valid.mkdir()
    invalid_dir.mkdir()
    log = data / "installations.jsonl"
    log.write_text(
        "\n".join(
            (
                json.dumps(
                    {"installationId": "ok", "dir": str(valid), "complete": True}
                ),
                "{",
                '{"installationId":"dup","dir":"x","dir":"y"}',
                json.dumps({"installationId": "bad-dir", "dir": 42}),
            )
        ),
        encoding="utf-8",
    )
    provider = EpicProvider(data_folders=lambda state: (data,))
    result = service._discover(context.DiscoveryContext(lambda: False), (provider,))
    assert [candidate.path for candidate in result.candidates] == [valid]
    assert len(result.issues) == 3
    assert all(log.name in issue for issue in result.issues)
    assert all("line" in issue for issue in result.issues)

    log.write_bytes(b"x" * 33)
    monkeypatch.setattr(context, "_MAX_METADATA", 32)
    oversize = service._discover(context.DiscoveryContext(lambda: False), (provider,))
    assert oversize.truncated
    assert any("read limit" in issue for issue in oversize.issues)

    log.write_text(
        "\n".join(
            (
                json.dumps(
                    {"installationId": "ok", "dir": str(valid), "complete": True}
                ),
                "{}",
                "{}",
                "{}",
            )
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(context, "_MAX_METADATA", 1024)
    monkeypatch.setattr(context, "_MAX_ENTRIES", 3)
    limited = service._discover(context.DiscoveryContext(lambda: False), (provider,))
    assert limited.truncated
    assert any("budget exhausted" in issue for issue in limited.issues)
    assert [candidate.path for candidate in limited.candidates] == [valid]


@pytest.mark.portable
def test_epic_registered_data_folder_validation_and_default_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "preferred"
    second = tmp_path / "other"
    first.mkdir()
    second.mkdir()
    (first / "installations.jsonl").write_text("{", encoding="utf-8")
    game = tmp_path / "second-game"
    game.mkdir()
    (second / "installations.jsonl").write_text(
        json.dumps({"installationId": "second", "dir": str(game), "complete": True}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        epic,
        "_windows_registry_values",
        lambda state: iter((str(first), str(first), str(second))),
    )
    state = context.DiscoveryContext(lambda: False, os=OperatingSystem.WINDOWS)
    result = service._discover(state, (EpicProvider(),))
    assert [candidate.path for candidate in result.candidates] == [game]
    assert len(result.issues) == 1
    assert "line 1" in result.issues[0]
    assert str(first / "installations.jsonl") in result.issues[0]

    missing = tmp_path / "missing"
    non_directory = tmp_path / "not-a-folder"
    non_directory.write_text("not a directory", encoding="utf-8")
    for registered in (missing, non_directory):
        monkeypatch.setattr(
            epic,
            "_windows_registry_values",
            lambda state, path=registered: iter((str(path),)),
        )
        invalid = service._discover(
            context.DiscoveryContext(lambda: False, os=OperatingSystem.WINDOWS),
            (EpicProvider(),),
        )
        assert not invalid.candidates
        assert len(invalid.issues) == 1

    monkeypatch.setattr(
        epic,
        "_windows_registry_values",
        lambda state: iter(("%SOMEVAR%\\Epic",)),
    )
    unexpanded = service._discover(
        context.DiscoveryContext(lambda: False, os=OperatingSystem.WINDOWS),
        (EpicProvider(),),
    )
    assert not unexpanded.candidates
    assert len(unexpanded.issues) == 1

    monkeypatch.setattr(epic, "_windows_registry_values", lambda state: iter(()))
    monkeypatch.setenv("ProgramData", str(tmp_path / "absent-program-data"))
    fallback = service._discover(
        context.DiscoveryContext(lambda: False, os=OperatingSystem.WINDOWS),
        (EpicProvider(),),
    )
    assert not fallback.candidates
    assert not fallback.issues


@pytest.mark.portable
def test_epic_default_folder_permission_error_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program_data = tmp_path / "program-data"
    default = program_data / "Epic/EpicGamesLauncher/Data"
    monkeypatch.setenv("ProgramData", str(program_data))
    monkeypatch.setattr(epic, "_windows_registry_values", lambda state: iter(()))
    original_lstat = Path.lstat

    def guarded_lstat(path: Path) -> os.stat_result:
        if path == default:
            raise PermissionError("synthetic denied")
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", guarded_lstat)
    result = service._discover(
        context.DiscoveryContext(lambda: False, os=OperatingSystem.WINDOWS),
        (EpicProvider(),),
    )

    assert not result.candidates
    assert len(result.issues) == 1
    assert "synthetic denied" in result.issues[0]


@pytest.mark.portable
def test_epic_installation_log_reparse_point_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "epic-data"
    data.mkdir()
    game = tmp_path / "game"
    game.mkdir()
    log = data / "installations.jsonl"
    log.write_text(
        json.dumps({"installationId": "linked", "dir": str(game), "complete": True}),
        encoding="utf-8",
    )
    original_lstat = Path.lstat
    original_open = Path.open

    def reparse_lstat(path: Path) -> os.stat_result:
        info = original_lstat(path)
        if path == log:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return info

    def guarded_open(path: Path, *args: Any, **kwargs: Any) -> Any:
        assert path != log
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", reparse_lstat)
    monkeypatch.setattr(Path, "open", guarded_open)

    result = service._discover(
        context.DiscoveryContext(lambda: False),
        (EpicProvider(data_folders=lambda state: (data,)),),
    )

    assert not result.candidates
    assert result.issues


@pytest.mark.portable
def test_epic_installation_log_keeps_unicode_line_separator_inside_json_string(
    tmp_path: Path,
) -> None:
    data = tmp_path / "epic-data"
    data.mkdir()
    game = tmp_path / "game"
    game.mkdir()
    line = (
        '{"installationId":"unicode","dir":'
        + json.dumps(str(game))
        + ',"tags":["a\u2028b"],"complete":true}'
    )
    (data / "installations.jsonl").write_text(line, encoding="utf-8")

    result = service._discover(
        context.DiscoveryContext(lambda: False),
        (EpicProvider(data_folders=lambda state: (data,)),),
    )

    assert [candidate.path for candidate in result.candidates] == [game]
    assert not result.issues


@pytest.mark.portable
def test_epic_registry_lookup_order_and_windows_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[object, str, int]] = []
    winreg = SimpleNamespace(
        HKEY_CURRENT_USER="HKCU",
        HKEY_LOCAL_MACHINE="HKLM",
        KEY_READ=0x20019,
        KEY_WOW64_32KEY=0x0200,
        KEY_WOW64_64KEY=0x0100,
    )

    class Key:
        def __enter__(self) -> Key:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    def open_key(hive: object, path: str, reserved: int, access: int) -> Key:
        calls.append(
            (hive, path, access & (winreg.KEY_WOW64_32KEY | winreg.KEY_WOW64_64KEY))
        )
        if hive == "HKCU" and access & winreg.KEY_WOW64_32KEY:
            return Key()
        raise FileNotFoundError

    monkeypatch.setitem(sys.modules, "winreg", winreg)
    monkeypatch.setattr(
        _registry, "_registry_text", lambda state, key, name: str(tmp_path)
    )
    monkeypatch.setattr(winreg, "OpenKey", open_key, raising=False)
    values = list(
        epic._windows_registry_values(context.DiscoveryContext(lambda: False))
    )
    assert values == [str(tmp_path)]
    assert [(hive, view) for hive, _, view in calls] == [
        ("HKCU", winreg.KEY_WOW64_32KEY),
        ("HKCU", winreg.KEY_WOW64_64KEY),
        ("HKLM", winreg.KEY_WOW64_32KEY),
        ("HKLM", winreg.KEY_WOW64_64KEY),
    ]
    assert all(path == r"Software\Epic Games\EpicGamesLauncher" for _, path, _ in calls)


@pytest.mark.portable
def test_platform_neutral_discovery_uses_selected_providers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifests = tmp_path / "manifests"
    _epic_manifest(manifests, tmp_path)

    def selected() -> tuple[InstallationProvider, ...]:
        return (EpicProvider(lambda state: manifests), SteamProvider(), GOGProvider())

    monkeypatch.setattr(providers, "built_in_providers", selected)
    monkeypatch.setattr(service, "CURRENT_OS", OperatingSystem.LINUX)
    result = discovery.discover_installations()
    assert result.candidates == (
        discovery.Candidate(tmp_path, "Synthetic", ("epic",), "available"),
    )
    assert not result.issues
    assert not result.truncated


@pytest.mark.portable
def test_linux_steam_native_and_second_library(synthetic_home: Path) -> None:
    native = synthetic_home / ".local/share/Steam"
    second = synthetic_home / "second-library"
    native_game = native / "steamapps/common/Synthetic"
    second_game = second / "steamapps/common/Second"
    native_game.mkdir(parents=True)
    second_game.mkdir(parents=True)
    _steam_manifest(native, "Synthetic")
    _steam_manifest(second, "Second")
    (native / "config").mkdir()
    (native / "config/libraryfolders.vdf").write_text(
        f'"libraryfolders" {{ "1" "{_vdf_path(second)}" }}', encoding="utf-8"
    )
    before = {p: p.read_bytes() for p in synthetic_home.rglob("*") if p.is_file()}

    result = _default_discovery(OperatingSystem.LINUX)

    assert {candidate.path for candidate in result.candidates} == {
        native_game,
        second_game,
    }
    assert result.issues == ("Epic: automatic discovery unavailable on linux",)
    assert {
        p: p.read_bytes() for p in synthetic_home.rglob("*") if p.is_file()
    } == before


@pytest.mark.portable
def test_flatpak_only_steam_remaps_its_native_library_path(
    synthetic_home: Path,
) -> None:
    flatpak = synthetic_home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"
    game = flatpak / "steamapps/common/Synthetic"
    game.mkdir(parents=True)
    _steam_manifest(flatpak, "Synthetic")
    (flatpak / "config").mkdir()
    (flatpak / "config/libraryfolders.vdf").write_text(
        f'"libraryfolders" {{ "1" "{_vdf_path(synthetic_home / ".local/share/Steam")}" }}',
        encoding="utf-8",
    )

    result = _default_discovery(OperatingSystem.LINUX)

    assert [candidate.path for candidate in result.candidates] == [game]
    assert result.issues == ("Epic: automatic discovery unavailable on linux",)


@pytest.mark.portable
def test_macos_steam_and_epic_formats(synthetic_home: Path) -> None:
    steam = synthetic_home / "Library/Application Support/Steam"
    steam_game = steam / "steamapps/common/Synthetic"
    steam_game.mkdir(parents=True)
    _steam_manifest(steam, "Synthetic")
    legacy = synthetic_home / "Library/Application Support/Epic/EpicGamesLauncher/Data"
    legacy_game = synthetic_home / "legacy-game"
    legacy_game.mkdir()
    _epic_manifest(legacy / "Manifests", legacy_game)
    current = synthetic_home / "Library/Application Support/com.epicgames.eglv2"
    current.mkdir(parents=True)
    current_game = synthetic_home / "current-game"
    current_game.mkdir()
    (current / "installations.jsonl").write_text(
        json.dumps(
            {"installationId": "synthetic", "dir": str(current_game), "complete": True}
        ),
        encoding="utf-8",
    )
    before = {p: p.read_bytes() for p in synthetic_home.rglob("*") if p.is_file()}

    result = _default_discovery(OperatingSystem.MACOS)

    assert {candidate.path for candidate in result.candidates} == {
        steam_game,
        legacy_game,
        current_game,
    }
    assert result.issues == ("GOG: automatic discovery unavailable on darwin",)
    assert {
        p: p.read_bytes() for p in synthetic_home.rglob("*") if p.is_file()
    } == before


@pytest.mark.portable
def test_linux_gog_games_and_platform_availability(synthetic_home: Path) -> None:
    folder = synthetic_home / "GOG Games/Synthetic-folder"
    folder.mkdir(parents=True)
    (folder / "gameinfo").write_text("Synthetic title\nextra", encoding="utf-8")
    (synthetic_home / "GOG Games/no-metadata").mkdir()
    (synthetic_home / "GOG Games/plain-file").write_text("skip", encoding="utf-8")

    linux = _default_discovery(OperatingSystem.LINUX)
    assert [(candidate.path, candidate.name) for candidate in linux.candidates] == [
        (folder, "Synthetic title")
    ]
    assert linux.issues == ("Epic: automatic discovery unavailable on linux",)

    (synthetic_home / "GOG Games").rename(synthetic_home / "removed")
    macos = _default_discovery(OperatingSystem.MACOS)
    assert not macos.candidates
    assert macos.issues == ("GOG: automatic discovery unavailable on darwin",)


@pytest.mark.portable
def test_linux_gog_unreadable_gameinfo_still_lists_folder(
    synthetic_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = synthetic_home / "GOG Games/Synthetic"
    folder.mkdir(parents=True)
    gameinfo = folder / "gameinfo"
    gameinfo.write_text("Synthetic", encoding="utf-8")
    original_read = context.DiscoveryContext.read

    def fail_read(state: context.DiscoveryContext, path: Path) -> str:
        if path == gameinfo:
            raise OSError("synthetic read failure")
        return original_read(state, path)

    monkeypatch.setattr(context.DiscoveryContext, "read", fail_read)
    result = service._discover(
        context.DiscoveryContext(lambda: False, os=OperatingSystem.LINUX),
        (GOGProvider(),),
    )

    assert [(candidate.path, candidate.name) for candidate in result.candidates] == [
        (folder, folder.name)
    ]
    assert len(result.issues) == 1
    assert "synthetic read failure" in result.issues[0]


@pytest.mark.portable
def test_linux_gog_follows_linked_default_folder_and_game(
    synthetic_home: Path, tmp_path: Path
) -> None:
    actual_root = tmp_path / "actual-gog"
    actual_root.mkdir()
    actual_game = tmp_path / "actual-game"
    actual_game.mkdir()
    (actual_game / "gameinfo").write_text("Linked title", encoding="utf-8")
    linked_root = synthetic_home / "GOG Games"
    linked_root.parent.mkdir(exist_ok=True)
    linked_child = actual_root / "Synthetic"
    if os.name == "nt":
        import _winapi

        getattr(_winapi, "CreateJunction")(str(actual_root), str(linked_root))
        getattr(_winapi, "CreateJunction")(str(actual_game), str(linked_child))
    else:
        linked_root.symlink_to(actual_root, target_is_directory=True)
        linked_child.symlink_to(actual_game, target_is_directory=True)

    result = service._discover(
        context.DiscoveryContext(lambda: False, os=OperatingSystem.LINUX),
        (GOGProvider(),),
    )

    assert [(candidate.path, candidate.name) for candidate in result.candidates] == [
        (actual_game, "Linked title")
    ]
    assert not result.issues


@pytest.mark.portable
def test_absent_portable_launchers_are_silent(synthetic_home: Path) -> None:
    for os_value in (OperatingSystem.LINUX, OperatingSystem.MACOS):
        result = _default_discovery(os_value)
        expected = (
            ("Epic: automatic discovery unavailable on linux",)
            if os_value == OperatingSystem.LINUX
            else ("GOG: automatic discovery unavailable on darwin",)
        )
        assert not result.candidates
        assert result.issues == expected


@pytest.mark.portable
def test_linux_steam_symlink_root_is_returned_once_at_real_path(
    synthetic_home: Path,
) -> None:
    real = synthetic_home / ".local/share/Steam"
    game = real / "steamapps/common/Synthetic"
    game.mkdir(parents=True)
    _steam_manifest(real, "Synthetic")
    (synthetic_home / ".steam").mkdir()
    link = synthetic_home / ".steam/steam"
    if os.name == "nt":
        import _winapi

        getattr(_winapi, "CreateJunction")(str(real), str(link))
    else:
        link.symlink_to(real, target_is_directory=True)

    result = service._discover(
        context.DiscoveryContext(lambda: False, os=OperatingSystem.LINUX),
        (SteamProvider(),),
    )

    assert [candidate.path for candidate in result.candidates] == [game]
    assert not result.issues


@pytest.mark.portable
def test_discovery_defaults_to_refusing_network_locations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = context.DiscoveryContext(lambda: False)
    assert state.allow_network is False

    observed: list[bool] = []

    class ObserveNetworkPolicy(InstallationProvider):
        def discover(self, state: context.DiscoveryContext) -> None:
            observed.append(state.allow_network)

    monkeypatch.setattr(
        providers, "built_in_providers", lambda: (ObserveNetworkPolicy(),)
    )
    discovery.discover_installations()
    assert observed == [False]


@pytest.mark.portable
def test_unsupported_platform_reports_discovery_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(service, "CURRENT_OS", OperatingSystem.UNKNOWN)
        result = discovery.discover_installations()
        assert not result.candidates
        assert len(result.issues) == 3
        assert all("unavailable" in issue for issue in result.issues)
        assert not result.truncated
        with pytest.raises(discovery.DiscoveryCancelled):
            discovery.discover_installations(cancelled=lambda: True)
    assert discovery.select_folder(tmp_path).candidates[0].availability == "available"


@pytest.mark.portable
def test_registry_adapter_accounts_for_failures_and_remaining_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = context.DiscoveryContext(lambda: False)
    monkeypatch.setattr(context, "_MAX_TOTAL_METADATA", 10)
    monkeypatch.setattr(_registry, "_MAX_REGISTRY_VALUE", 8)
    outcomes = iter(
        (
            SimpleNamespace(bytes_read=4, text="x", error=None, truncated=False),
            SimpleNamespace(
                bytes_read=0,
                text="",
                error=FileNotFoundError("missing"),
                truncated=False,
            ),
            SimpleNamespace(
                bytes_read=2, text="", error=ValueError("type"), truncated=False
            ),
            SimpleNamespace(
                bytes_read=4, text="", error=ValueError("read limit"), truncated=True
            ),
        )
    )
    limits: list[int] = []

    def read(key: object, name: str, max_bytes: int) -> SimpleNamespace:
        limits.append(max_bytes)
        return next(outcomes)

    monkeypatch.setattr(
        _registry,
        "windows_registry",
        SimpleNamespace(read_registry_text=read),
        raising=False,
    )
    assert _registry._registry_text(state, 0, "valid") == "x"
    with pytest.raises(FileNotFoundError):
        _registry._registry_text(state, 0, "missing")
    with pytest.raises(ValueError, match="type"):
        _registry._registry_text(state, 0, "wrong")
    with pytest.raises(ValueError, match="read limit"):
        _registry._registry_text(state, 0, "oversize")
    assert state.bytes_read == 10
    assert state.truncated
    with pytest.raises(context._LimitReached):
        _registry._registry_text(state, 0, "exhausted")
    assert limits == [8, 6, 6, 4]


@pytest.mark.portable
def test_steam_component_validation_uses_host_path_rules(tmp_path: Path) -> None:
    steam = tmp_path / "steam"
    _steam_manifest(steam, "CON")
    (steam / "steamapps/libraryfolders.vdf").write_text(
        '"libraryfolders" {}', encoding="utf-8"
    )
    if os.name != "nt":
        (steam / "steamapps/common/CON").mkdir(parents=True)

    result = _discover((steam,))
    if os.name == "nt":
        assert not result.candidates
        assert any(
            "invalid Steam installation folder" in issue for issue in result.issues
        )
    else:
        assert len(result.candidates) == 1
        assert result.candidates[0].path == steam / "steamapps/common/CON"
        assert result.candidates[0].availability == "available"
        assert not result.issues


@pytest.mark.portable
def test_legacy_steam_library_and_untrusted_folder(tmp_path: Path) -> None:
    steam = tmp_path / "steam"
    other = tmp_path / "other"
    game = other / "steamapps/common/Synthetic"
    game.mkdir(parents=True)
    _steam_manifest(steam, "../outside")
    _steam_manifest(other, "Synthetic")
    (steam / "steamapps/libraryfolders.vdf").write_text(
        f'"LibraryFolders" {{ // legacy format\n "1" "{_vdf_path(other)}" }}',
        encoding="utf-8",
    )

    result = _discover((steam,))

    assert [c.path for c in result.candidates] == [game]
    assert any("invalid Steam installation folder" in issue for issue in result.issues)


@pytest.mark.portable
def test_manual_folder_and_stale_candidates(tmp_path: Path) -> None:
    selected = discovery.select_folder(tmp_path)
    assert selected.candidates == (
        discovery.Candidate(tmp_path, tmp_path.name, ("manual",), "available"),
    )
    missing = tmp_path / "missing"
    result = _discover(gog=((str(missing), "Missing"), ("relative", "Invalid")))
    assert result.candidates[0].path == missing
    assert result.candidates[0].availability == "missing"
    assert len(result.candidates) == 1
    assert result.issues
    assert discovery.select_folder(missing).candidates[0].availability == "missing"


@pytest.mark.portable
def test_missing_malformed_and_unreadable_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steam = tmp_path / "steam"
    bad_steam = _steam_manifest(steam, "Synthetic")
    bad_steam.write_text('"AppState" { "installdir"', encoding="utf-8")
    epic_dir = tmp_path / "epic"
    unreadable = _epic_manifest(epic_dir, tmp_path)
    malformed = epic_dir / "malformed.item"
    malformed.write_text("{", encoding="utf-8")
    original_open = Path.open

    def guarded_open(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path == unreadable:
            raise PermissionError("synthetic denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    result = _discover((steam,), epic_dir, ((None, "Missing registry path"),))

    assert not result.candidates
    assert any(bad_steam.name in issue for issue in result.issues)
    assert any("synthetic denied" in issue for issue in result.issues)
    assert any(malformed.name in issue for issue in result.issues)
    assert any("invalid installation path" in issue for issue in result.issues)


@pytest.mark.portable
def test_discovery_metadata_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    epic = tmp_path / "epic"
    epic.mkdir()
    (epic / "oversize.item").write_bytes(b"x" * 33)
    monkeypatch.setattr(context, "_MAX_METADATA", 32)
    result = _discover(epic=epic)
    assert not result.candidates
    assert result.truncated
    assert any("read limit" in issue for issue in result.issues)

    for index in range(5):
        (epic / f"{index}.item").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(context, "_MAX_ENTRIES", 2)
    limited = _discover(epic=epic)
    assert limited.truncated
    assert any("budget exhausted" in issue for issue in limited.issues)


@pytest.mark.portable
def test_aggregate_budget_and_ambiguous_epic_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    (manifests / "duplicate.item").write_text(
        '{"InstallLocation": '
        + json.dumps(str(tmp_path))
        + ', "InstallLocation": '
        + json.dumps(str(manifests))
        + "}",
        encoding="utf-8",
    )
    result = _discover(epic=manifests)
    assert not result.candidates
    assert any("ambiguous" in issue for issue in result.issues)
    (manifests / "duplicate.item").unlink()
    for index in range(3):
        (manifests / f"{index}.item").write_text(" " * 8 + "{}", encoding="utf-8")
    monkeypatch.setattr(context, "_MAX_TOTAL_METADATA", 25)
    state = context.DiscoveryContext(lambda: False)
    limited = service._discover(state, _providers(epic=manifests))
    assert limited.truncated
    assert state.bytes_read <= 25
    assert any("read limit" in issue for issue in limited.issues)


@pytest.mark.portable
def test_entry_budget_is_shared_across_providers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    epic_game = tmp_path / "epic_game"
    gog_game = tmp_path / "gog_game"
    excluded = tmp_path / "excluded"
    for game in (epic_game, gog_game, excluded):
        game.mkdir()
    manifests = tmp_path / "manifests"
    _epic_manifest(manifests, epic_game)
    monkeypatch.setattr(context, "_MAX_ENTRIES", 2)

    result = _discover(
        epic=manifests,
        gog=((str(gog_game), "GOG"), (str(excluded), "Excluded")),
    )

    assert [(c.path, c.sources) for c in result.candidates] == [
        (epic_game, ("epic",)),
        (gog_game, ("gog",)),
    ]
    assert result.truncated
    assert any("budget exhausted" in issue for issue in result.issues)


@pytest.mark.portable
def test_traversal_and_invalid_encoding(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    (manifests / "invalid.item").write_bytes(b"\xff")
    result = _discover(
        epic=manifests,
        gog=(
            (str(game / ".." / "game"), "Traversal"),
            (str(game) + "\ud800", "Invalid"),
        ),
    )
    assert not result.candidates
    assert len(result.issues) == 3


@pytest.mark.portable
def test_unc_classifier_is_portable() -> None:
    assert context._is_unc(r"\\server\share\x")
    assert context._is_unc("//server/share/x")
    assert context._is_unc(r"\\?\GLOBALROOT\Device\Mup\srv\share")
    assert context._is_unc("//?/GLOBALROOT/Device/Mup/srv/share")
    assert not context._is_unc(r"\\.\C:\x")
    assert not context._is_unc(r"\\?\C:\x")
    assert not context._is_unc("//?/Z:/a")
    assert not context._is_unc(r"\\?\Volume{x}\a")
    assert context._is_unc(r"\\server\share\x")
    assert not context._is_unc(r"C:\games")
    assert not context._is_unc(r"\\?\Volume{x}\a")
    assert not context._is_unc(r"\\?\C:\a")
    assert not context._is_unc(r"\??\Volume{x}\a")


@pytest.mark.portable
def test_link_target_normalization_is_portable() -> None:
    parent = Path(r"C:\games\link")
    assert context._normalize_link_target(r"..\other", parent) == r"C:\games\other"
    assert (
        context._normalize_link_target(r"\\?\UNC\server\share\game", parent)
        == r"\\server\share\game"
    )
    assert (
        context._normalize_link_target(r"\??\UNC\srv\share\x", parent)
        == r"\\srv\share\x"
    )
    assert context._normalize_link_target(r"\??\D:\a", parent) == r"D:\a"
    assert context._normalize_link_target(r"\\?\C:\a", parent) == r"C:\a"
    volume = context._normalize_link_target(r"\\?\Volume{x}\a", parent)
    assert volume == r"\\?\Volume{x}\a"
    assert context._normalize_link_target(r"\\.\Z:\a", parent) == r"Z:\a"
    assert context._normalize_link_target(r"\??\Volume{xx}\a", parent) == (
        r"\\?\Volume{xx}\a"
    )
    assert context._normalize_link_target("//?/Z:/a", parent) == r"Z:\a"
    assert (
        context._normalize_link_target("/??/UNC/srv/share/x", parent)
        == r"\\srv\share\x"
    )
    assert (
        context._normalize_link_target("//?/GLOBALROOT/Device/Mup/srv/share/x", parent)
        == r"\\?\GLOBALROOT\Device\Mup\srv\share\x"
    )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
def test_automatic_discovery_refuses_simulated_link_to_unc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = tmp_path / "link"
    candidate = link / "game"
    candidate.mkdir(parents=True)
    unc = r"\\synthetic.invalid\share\game"
    original_lstat = os.lstat

    def guarded_lstat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        assert not str(path).startswith("\\\\"), f"filesystem access: {path}"
        info = original_lstat(path, *args, **kwargs)
        if Path(path) == link:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return info

    monkeypatch.setattr(os, "lstat", guarded_lstat)
    monkeypatch.setattr(
        context, "_link_target", lambda path: unc if path == link else None
    )
    original_stat = os.stat
    original_scandir = os.scandir
    original_realpath = os.path.realpath
    original_builtin_open = builtins.open
    original_io_open = io.open

    def guard(value: Any) -> None:
        assert not str(value).startswith("\\\\"), f"filesystem access: {value}"

    def guarded_stat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        guard(path)
        return original_stat(path, *args, **kwargs)

    def guarded_scandir(path: Any) -> Any:
        guard(path)
        return original_scandir(path)

    def guarded_realpath(path: str | os.PathLike[str], *, strict: bool = False) -> str:
        guard(path)
        return original_realpath(path, strict=strict)

    def guarded_builtin_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        guard(file)
        return original_builtin_open(file, *args, **kwargs)

    def guarded_io_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        guard(file)
        return original_io_open(file, *args, **kwargs)

    monkeypatch.setattr(os, "stat", guarded_stat)
    monkeypatch.setattr(os, "scandir", guarded_scandir)
    monkeypatch.setattr(os.path, "realpath", guarded_realpath)
    monkeypatch.setattr(builtins, "open", guarded_builtin_open)
    monkeypatch.setattr(io, "open", guarded_io_open)

    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert not result.candidates
    assert len(result.issues) == 1
    assert "refused as a network location" in result.issues[0]
    assert "use manual folder selection" in result.issues[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
@pytest.mark.parametrize(
    "target",
    (
        "//?/Z:/a",
        "/??/UNC/synthetic.invalid/share/x",
        "//?/GLOBALROOT/Device/Mup/synthetic.invalid/share",
    ),
)
def test_automatic_discovery_refuses_forward_slash_network_link_targets_before_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    link = tmp_path / "link"
    candidate = link / "game"
    candidate.mkdir(parents=True)
    original_lstat = os.lstat
    original_stat = os.stat

    def guard(path: Any) -> None:
        normalized = str(path).replace("/", "\\").casefold()
        assert not (
            normalized.startswith("\\\\")
            or normalized.startswith("\\??\\")
            or normalized.startswith("\\\\?\\")
            or normalized.startswith("z:\\")
        ), f"network-target filesystem access: {path}"

    def guarded_lstat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        guard(path)
        info = original_lstat(path, *args, **kwargs)
        if Path(path) == link:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return info

    def guarded_stat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        guard(path)
        return original_stat(path, *args, **kwargs)

    from muteinous.infrastructure.platform import windows_drives

    monkeypatch.setattr(
        windows_drives,
        "is_network_drive",
        lambda root: root == "Z:\\",
    )
    monkeypatch.setattr(os, "lstat", guarded_lstat)
    monkeypatch.setattr(os, "stat", guarded_stat)
    monkeypatch.setattr(
        context,
        "_link_target",
        lambda path: target if path == link else None,
    )

    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert not result.candidates
    assert len(result.issues) == 1
    assert "refused as a network location" in result.issues[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
def test_device_namespace_mapped_drive_link_is_refused_before_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from muteinous.infrastructure.platform import windows_drives

    link = tmp_path / "link"
    candidate = link / "game"
    candidate.mkdir(parents=True)
    original_lstat = os.lstat
    original_stat = os.stat

    def guard(path: Any) -> None:
        assert not str(path).startswith("\\\\.\\"), f"filesystem access: {path}"

    def guarded_lstat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        guard(path)
        info = original_lstat(path, *args, **kwargs)
        if Path(path) == link:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return info

    def guarded_stat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        guard(path)
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", guarded_lstat)
    monkeypatch.setattr(os, "stat", guarded_stat)
    monkeypatch.setattr(windows_drives, "is_network_drive", lambda root: root == "Z:\\")
    monkeypatch.setattr(
        context,
        "_link_target",
        lambda path: r"\\.\Z:\games" if path == link else None,
    )

    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert not result.candidates
    assert len(result.issues) == 1
    assert "refused as a network location" in result.issues[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
def test_link_to_network_drive_is_refused_but_local_target_is_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from muteinous.infrastructure.platform import windows_drives

    link = tmp_path / "link"
    candidate = link / "game"
    candidate.mkdir(parents=True)
    local_target = tmp_path / "local-target"
    (local_target / "game").mkdir(parents=True)
    original_lstat = os.lstat

    def guarded_lstat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        info = original_lstat(path, *args, **kwargs)
        if Path(path) == link:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return info

    monkeypatch.setattr(os, "lstat", guarded_lstat)
    monkeypatch.setattr(
        context,
        "_link_target",
        lambda path: r"Z:\games" if path == link else None,
    )
    monkeypatch.setattr(windows_drives, "is_network_drive", lambda root: root == "Z:\\")

    refused = _discover(gog=((str(candidate), "Synthetic"),))
    assert not refused.candidates
    assert len(refused.issues) == 1
    assert "refused as a network location" in refused.issues[0]

    monkeypatch.setattr(
        context,
        "_link_target",
        lambda path: str(local_target) if path == link else None,
    )
    allowed = _discover(gog=((str(candidate), "Synthetic"),))
    assert [item.availability for item in allowed.candidates] == ["available"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
def test_link_redirect_chain_is_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = tmp_path / "link"
    candidate = link / "game"
    candidate.mkdir(parents=True)
    original_lstat = os.lstat

    def lstat_with_links(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if Path(path).name.startswith("redirect-"):
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400),
            )
        info = original_lstat(path, *args, **kwargs)
        if Path(path) == link:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return info

    def next_link(path: Path) -> str | None:
        if path == link:
            return str(tmp_path / "redirect-0")
        name = path.name
        if name.startswith("redirect-"):
            return str(tmp_path / f"redirect-{int(name.removeprefix('redirect-')) + 1}")
        return None

    monkeypatch.setattr(os, "lstat", lstat_with_links)
    monkeypatch.setattr(context, "_link_target", next_link)

    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert not result.candidates
    assert len(result.issues) == 1
    assert "too many links" in result.issues[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
def test_drive_form_link_redirect_rechecks_second_hop_before_network_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = tmp_path / "link"
    candidate = link / "one" / "two" / "game"
    candidate.mkdir(parents=True)
    second_link = Path(r"D:\synthetic\root\one")
    unc = r"\\synthetic.invalid\share\x"
    original_lstat = os.lstat

    def guarded_lstat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        assert not str(path).startswith("\\\\"), f"filesystem access: {path}"
        if Path(path) == link or Path(path) == second_link:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400),
            )
        if str(path).startswith(r"D:\synthetic"):
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0),
            )
        return original_lstat(path, *args, **kwargs)

    from muteinous.infrastructure.platform import windows_drives

    monkeypatch.setattr(windows_drives, "is_network_drive", lambda root: False)
    monkeypatch.setattr(os, "lstat", guarded_lstat)

    def target(path: Path) -> str | None:
        if path == link:
            return r"\??\D:\synthetic\root"
        if path == second_link:
            return unc
        return None

    monkeypatch.setattr(context, "_link_target", target)
    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert not result.candidates
    assert len(result.issues) == 1
    assert "refused as a network location" in result.issues[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
def test_unreadable_ancestor_link_does_not_hide_deeper_network_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ancestor = tmp_path / "ancestor"
    deeper = ancestor / "deeper"
    candidate = deeper / "game"
    candidate.mkdir(parents=True)
    original_lstat = os.lstat

    def lstat_with_link(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if Path(path) in (ancestor, deeper):
            info = original_lstat(path, *args, **kwargs)
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return original_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", lstat_with_link)
    monkeypatch.setattr(
        context,
        "_link_target",
        lambda path: (
            None
            if path == ancestor
            else r"\\synthetic.invalid\share\x"
            if path == deeper
            else None
        ),
    )
    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert not result.candidates
    assert len(result.issues) == 1
    assert "refused as a network location" in result.issues[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
def test_ancestor_lstat_error_refuses_without_traversing_deeper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ancestor = tmp_path / "ancestor"
    deeper = ancestor / "deeper"
    candidate = deeper / "game"
    candidate.mkdir(parents=True)
    original_lstat = os.lstat
    traversed_below_ancestor: list[Path] = []

    def lstat_with_error_and_link(
        path: Any, *args: Any, **kwargs: Any
    ) -> os.stat_result:
        checked = Path(path)
        if checked == ancestor:
            raise PermissionError("synthetic inaccessible ancestor")
        if checked.is_relative_to(ancestor):
            traversed_below_ancestor.append(checked)
        if checked == deeper:
            info = original_lstat(path, *args, **kwargs)
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return original_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", lstat_with_error_and_link)
    monkeypatch.setattr(
        context,
        "_link_target",
        lambda path: r"\\synthetic.invalid\share\x" if path == deeper else None,
    )
    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert not result.candidates
    assert len(result.issues) == 1
    assert "could not safely inspect" in result.issues[0]
    assert "inaccessible ancestor" in result.issues[0]
    assert traversed_below_ancestor == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
@pytest.mark.parametrize(
    ("extended_target", "walked_target"),
    (
        (r"\\?\Volume{x}\root", r"\\?\Volume{x}\root"),
        (r"\\?\C:\root", r"C:\root"),
    ),
)
def test_local_extended_target_and_deeper_relative_link_are_allowed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    extended_target: str,
    walked_target: str,
) -> None:
    link = tmp_path / "link"
    deeper = link / "one"
    candidate = deeper / "two" / "game"
    candidate.mkdir(parents=True)
    original_lstat = os.lstat
    deeper_prefix = ntpath.join(walked_target, "one")
    reached_deeper: list[Path] = []

    def lstat_with_links(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        value = str(path)
        if Path(path) == link or value == deeper_prefix:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400),
            )
        if value.startswith("\\\\?\\") or value.startswith("C:\\root"):
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0),
            )
        return original_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", lstat_with_links)

    def link_target(path: Path) -> str | None:
        if path == link:
            return extended_target
        if str(path) == deeper_prefix:
            reached_deeper.append(path)
            return r"relative\child"
        return None

    monkeypatch.setattr(context, "_link_target", link_target)
    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert [item.availability for item in result.candidates] == ["available"]
    assert not result.issues
    assert reached_deeper == [Path(deeper_prefix)]


@pytest.mark.portable
@pytest.mark.parametrize("drive", ("C:", "Z:"))
def test_root_relative_link_target_uses_parent_drive(drive: str) -> None:
    parent = Path(f"{drive}\\games\\link")

    assert context._normalize_link_target(r"\games\x", parent) == (f"{drive}\\games\\x")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reparse points")
def test_redirect_preserves_two_component_remainder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = tmp_path / "link"
    candidate = link / "one" / "two" / "game"
    candidate.mkdir(parents=True)
    target = tmp_path / "redirect-target"
    second_link = target / "one"
    (second_link / "two").mkdir(parents=True)
    original_lstat = os.lstat

    def guarded_lstat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        assert not str(path).startswith("\\\\"), f"filesystem access: {path}"
        if Path(path) in (link, second_link):
            info = original_lstat(path, *args, **kwargs)
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return original_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", guarded_lstat)
    monkeypatch.setattr(
        context,
        "_link_target",
        lambda path: (
            str(target)
            if path == link
            else r"\\synthetic.invalid\share\x"
            if path == second_link
            else None
        ),
    )
    result = _discover(gog=((str(candidate), "Synthetic"),))

    assert not result.candidates
    assert len(result.issues) == 1
    assert "refused as a network location" in result.issues[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows manual selection")
def test_manual_selection_does_not_walk_simulated_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = tmp_path / "link"
    link.mkdir()
    original_lstat = os.lstat

    def lstat_as_reparse(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        info = original_lstat(path, *args, **kwargs)
        if Path(path) == link:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        return info

    monkeypatch.setattr(os, "lstat", lstat_as_reparse)

    def forbidden_link_target(path: Path) -> str:
        raise AssertionError(f"unexpected link walk: {path}")

    monkeypatch.setattr(context, "_link_target", forbidden_link_target)

    result = discovery.select_folder(link)

    assert result.candidates[0].availability == "available"
    assert not result.issues


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drive API")
def test_mapped_network_drive_is_refused_before_candidate_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from muteinous.infrastructure.platform import windows_drives

    game = tmp_path / "game"
    game.mkdir()
    roots: list[str] = []

    def remote(root: str) -> bool:
        roots.append(root)
        return True

    monkeypatch.setattr(windows_drives, "is_network_drive", remote)
    refused = _discover(gog=((str(game), "GOG"),))
    assert not refused.candidates
    assert len(refused.issues) == 1
    assert roots == [game.drive + "\\"]

    monkeypatch.setattr(windows_drives, "is_network_drive", lambda root: False)
    allowed = _discover(gog=((str(game), "GOG"),))
    assert [candidate.path for candidate in allowed.candidates] == [game]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows UNC paths")
def test_manual_selection_allows_unc_without_network_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = Path(r"\\synthetic.invalid\share\game")
    monkeypatch.setattr(
        context,
        "_candidate",
        lambda selected, name, source: (
            discovery.Candidate(selected, name, (source,), "missing"),
            None,
        ),
    )

    result = discovery.select_folder(path)

    assert result.candidates == (
        discovery.Candidate(path, "game", ("manual",), "missing"),
    )
    assert not result.issues


@pytest.mark.skipif(sys.platform != "win32", reason="Windows network locations")
@pytest.mark.parametrize(
    "source",
    (
        "gog",
        "epic-manifest",
        "epic-log",
        "steam-library",
        "steam-root",
        "epic-data",
        "programdata",
    ),
)
def test_automatic_discovery_refuses_unc_without_filesystem_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    unc = r"\\synthetic.invalid\share\game"
    local = tmp_path / "metadata"
    local.mkdir()
    provider: InstallationProvider
    if source == "gog":
        provider = GOGProvider(lambda state: ((unc, "GOG"),))
    elif source == "epic-manifest":
        _epic_manifest(local, Path(unc))
        provider = EpicProvider(lambda state: local)
    elif source == "epic-log":
        (local / "installations.jsonl").write_text(
            json.dumps({"installationId": "x", "dir": unc, "complete": True}),
            encoding="utf-8",
        )
        provider = EpicProvider(data_folders=lambda state: (local,))
    elif source == "steam-library":
        (local / "steamapps").mkdir()
        (local / "config").mkdir()
        (local / "config/libraryfolders.vdf").write_text(
            f'"libraryfolders" {{ "1" "{_vdf_path(Path(unc))}" }}',
            encoding="utf-8",
        )
        provider = SteamProvider(lambda state: (local,))
    elif source == "steam-root":
        provider = SteamProvider(lambda state: (Path(unc),))
    elif source == "programdata":
        monkeypatch.setenv("ProgramData", r"\\synthetic.invalid\share\data")
        monkeypatch.setattr(epic, "_windows_registry_values", lambda state: iter(()))
        provider = EpicProvider()
    else:
        provider = EpicProvider(data_folders=lambda state: (Path(unc),))

    def check_path(value: object) -> None:
        assert not str(value).startswith("\\\\"), f"filesystem access: {value}"

    for name in ("stat", "lstat", "scandir"):
        original = getattr(os, name)

        def guarded(
            value: object,
            *args: Any,
            _original: Any = original,
            **kwargs: Any,
        ) -> Any:
            check_path(value)
            return _original(value, *args, **kwargs)

        monkeypatch.setattr(os, name, guarded)
    original_realpath = os.path.realpath

    def guarded_realpath(value: str | os.PathLike[str], *, strict: bool = False) -> str:
        check_path(value)
        return original_realpath(value, strict=strict)

    monkeypatch.setattr(os.path, "realpath", guarded_realpath)
    original_builtin_open = builtins.open
    original_io_open = io.open

    def guarded_builtin_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        check_path(file)
        return original_builtin_open(file, *args, **kwargs)

    def guarded_io_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        check_path(file)
        return original_io_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded_builtin_open)
    monkeypatch.setattr(io, "open", guarded_io_open)
    result = service._discover(context.DiscoveryContext(lambda: False), (provider,))
    assert not result.candidates
    assert len(result.issues) == 1
    assert "refused as a network location" in result.issues[0]


@pytest.mark.portable
def test_discovery_does_not_open_installation_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    asset = game / "asset.ast"
    asset.write_bytes(b"STRM" + b"x" * 128)
    epic = tmp_path / "epic"
    _epic_manifest(epic, game)
    original_open = Path.open

    def guarded_open(path: Path, *args: Any, **kwargs: Any) -> Any:
        assert not path.is_relative_to(game)
        return original_open(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", guarded_open)
        result = _discover(epic=epic)
        assert result.candidates[0].path == game
        assert discovery.select_folder(game).candidates[0].path == game
    assert asset.read_bytes() == b"STRM" + b"x" * 128


@pytest.mark.portable
def test_probe_signature_is_provisional_and_reads_only_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "native.bin"
    source.write_bytes(b"STRM" + b"x" * 128)
    fake = tmp_path / "fake.ast"
    fake.write_bytes(b"nope")
    deep = tmp_path / "one/two/three"
    deep.mkdir(parents=True)
    outside_sample = deep / "other.ast"
    outside_sample.write_bytes(b"STRM")
    candidate = discovery.select_folder(tmp_path).candidates[0]
    original_open = Path.open
    reads: list[int] = []

    class Reader:
        def __init__(self, stream: Any) -> None:
            self.stream = stream

        def __enter__(self) -> Reader:
            return self

        def __exit__(self, *args: Any) -> None:
            self.stream.close()

        def read(self, size: int) -> bytes:
            reads.append(size)
            data: bytes = self.stream.read(size)
            return data

    def tracked_open(path: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Reader:
        assert path != outside_sample
        assert mode == "rb"
        assert kwargs.get("buffering") == 0
        return Reader(original_open(path, mode, *args, **kwargs))

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", tracked_open)
        probe = discovery.probe_installation(candidate)
    assert probe.ast_signature
    assert probe.truncated
    assert reads and all(size == 4 for size in reads)
    assert source.read_bytes() == b"STRM" + b"x" * 128
    assert fake.read_bytes() == b"nope"
    assert outside_sample.read_bytes() == b"STRM"


@pytest.mark.portable
def test_probe_reports_unreadable_and_disappeared_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asset = tmp_path / "asset.bin"
    asset.write_bytes(b"STRM")
    candidate = discovery.select_folder(tmp_path).candidates[0]
    original_open = Path.open

    def guarded_open(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path == asset:
            raise PermissionError("synthetic denied")
        return original_open(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", guarded_open)
        result = discovery.probe_installation(candidate)
    assert not result.ast_signature
    assert result.truncated
    assert result.issues
    asset.unlink()
    moved = tmp_path / "moved"
    moved.mkdir()
    candidate = discovery.select_folder(moved).candidates[0]
    moved.rmdir()
    result = discovery.probe_installation(candidate)
    assert result.truncated
    assert result.issues


@pytest.mark.portable
def test_probe_skips_reparse_points_and_special_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    linked = game / "linked"
    linked.mkdir()
    (linked / "hidden.ast").write_bytes(b"STRM")
    special = game / "special"
    special.write_bytes(b"STRM")
    candidate = discovery.select_folder(game).candidates[0]
    original_lstat = Path.lstat

    def observed_lstat(path: Path) -> os.stat_result:
        info = original_lstat(path)
        if path == linked:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400),
            )
        if path == special:
            return cast(
                os.stat_result,
                SimpleNamespace(st_mode=stat.S_IFIFO, st_file_attributes=0),
            )
        return info

    monkeypatch.setattr(Path, "lstat", observed_lstat)
    result = discovery.probe_installation(candidate)
    assert result.truncated
    assert not result.ast_signature
    assert result.entries_examined == 2


@pytest.mark.portable
def test_probe_entry_budget_and_no_extension_based_capability(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for index in range(8):
        (tmp_path / f"{index}.ast").write_bytes(b"nope")
    candidate = discovery.select_folder(tmp_path).candidates[0]
    monkeypatch.setattr(probe, "_MAX_PROBE_ENTRIES", 3)
    result = discovery.probe_installation(candidate)
    assert result.entries_examined == 3
    assert result.truncated
    assert not result.ast_signature


@pytest.mark.portable
def test_cancellation_during_discovery_and_probe(tmp_path: Path) -> None:
    for index in range(5):
        (tmp_path / f"{index}.item").write_text("{}", encoding="utf-8")
    candidate = discovery.select_folder(tmp_path).candidates[0]
    checks = 0

    def cancelled() -> bool:
        nonlocal checks
        checks += 1
        return checks > 3

    with pytest.raises(discovery.DiscoveryCancelled):
        service._discover(
            context.DiscoveryContext(cancelled), _providers(epic=tmp_path)
        )
    checks = 0
    with pytest.raises(discovery.DiscoveryCancelled):
        discovery.probe_installation(candidate, cancelled=cancelled)
    with pytest.raises(discovery.DiscoveryCancelled):
        discovery.select_folder(tmp_path, cancelled=lambda: True)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry boundary")
@pytest.mark.parametrize("is_64bit", [False, True], ids=["32-bit", "64-bit"])
def test_windows_discovery_registry_and_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, is_64bit: bool
) -> None:
    import winreg

    if is_64bit:
        view = winreg.KEY_WOW64_64KEY
        steam_hive = winreg.HKEY_LOCAL_MACHINE
        steam_value = "InstallPath"
        gog_hive = winreg.HKEY_CURRENT_USER
    else:
        view = winreg.KEY_WOW64_32KEY
        steam_hive = winreg.HKEY_CURRENT_USER
        steam_value = "SteamPath"
        gog_hive = winreg.HKEY_LOCAL_MACHINE

    steam = tmp_path / "steam"
    steam_game = steam / "steamapps/common/Synthetic"
    steam_game.mkdir(parents=True)
    _steam_manifest(steam, "Synthetic")
    (steam / "steamapps/libraryfolders.vdf").write_text(
        '"libraryfolders" {}', encoding="utf-8"
    )
    epic_game = tmp_path / "epic"
    epic_game.mkdir()
    epic_dir = tmp_path / "Epic/EpicGamesLauncher/Data/Manifests"
    _epic_manifest(epic_dir, epic_game)
    gog_game = tmp_path / "gog"
    gog_game.mkdir()

    class Key:
        def __init__(self, kind: str) -> None:
            self.kind = kind

        def __enter__(self) -> Key:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

    def open_key(hive: object, name: str, reserved: int, access: int) -> Key:
        assert not access & (winreg.KEY_SET_VALUE | winreg.KEY_CREATE_SUB_KEY)
        if not access & view:
            raise FileNotFoundError(name)
        if hive == steam_hive and name == r"Software\Valve\Steam":
            return Key("steam")
        if hive == gog_hive and name == r"Software\GOG.com\Games":
            return Key("gog")
        if isinstance(hive, Key) and hive.kind == "gog" and name == "1":
            return Key("game")
        raise FileNotFoundError(name)

    def query_value(state: context.DiscoveryContext, key: Key, name: str) -> str:
        values = {
            ("steam", steam_value): str(steam),
            ("game", "path"): str(gog_game),
            ("game", "gameName"): "Synthetic GOG",
        }
        return values[key.kind, name]

    monkeypatch.setattr(winreg, "OpenKey", open_key)
    monkeypatch.setattr(_registry, "_registry_text", query_value)
    monkeypatch.setattr(winreg, "QueryInfoKey", lambda key: (1, 0, 0))
    monkeypatch.setattr(winreg, "EnumKey", lambda key, index: "1")
    monkeypatch.setenv("ProgramData", str(tmp_path))
    monkeypatch.delenv("ProgramFiles", raising=False)
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)

    result = discovery.discover_installations()

    assert {c.path: c.sources for c in result.candidates} == {
        steam_game: ("steam",),
        epic_game: ("epic",),
        gog_game: ("gog",),
    }
    assert not result.issues


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry boundary")
def test_steam_program_files_fallback_with_absent_other_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import winreg

    def missing_key(*args: Any, **kwargs: Any) -> None:
        raise FileNotFoundError("synthetic absent registry key")

    monkeypatch.setattr(winreg, "OpenKey", missing_key)
    steam = tmp_path / "program files x86/Steam"
    game = steam / "steamapps/common/Synthetic"
    game.mkdir(parents=True)
    _steam_manifest(steam, "Synthetic")
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path / "program files x86"))
    monkeypatch.delenv("ProgramFiles", raising=False)
    monkeypatch.setenv("ProgramData", str(tmp_path / "program data"))

    result = discovery.discover_installations()

    assert [
        (candidate.path, candidate.sources, candidate.availability)
        for candidate in result.candidates
    ] == [(game, ("steam",), "available")]
    assert not result.issues


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry boundary")
@pytest.mark.parametrize(
    ("status", "kind", "data", "expected_error", "charged", "truncated"),
    [
        (0, 1, "Synthetic \u03b1\x00".encode("utf-16-le"), None, 24, False),
        (234, 1, b"", ValueError, 64, True),
        (2, 1, b"", FileNotFoundError, 0, False),
        (5, 1, b"", OSError, 64, False),
        (0, 3, b"data", ValueError, 4, False),
        (0, 1, b"\x00", UnicodeError, 1, False),
        (0, 1, b"a\x00\x00\x00b\x00", ValueError, 6, False),
    ],
)
def test_registry_reader_bounds_simulated_native_values(
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    kind: int,
    data: bytes,
    expected_error: type[Exception] | None,
    charged: int,
    truncated: bool,
) -> None:
    import ctypes
    from ctypes import wintypes

    from muteinous.infrastructure.platform import windows_registry

    # Replace the native API before invoking the real reader. No registry
    # handles are opened, and no keys or values are created or changed.
    def query(
        key: Any,
        name: str,
        reserved: Any,
        value_type: Any,
        buffer: Any,
        size: Any,
    ) -> int:
        assert name == "fixture"
        size_field = ctypes.cast(size, ctypes.POINTER(wintypes.DWORD)).contents
        assert size_field.value == ctypes.sizeof(buffer) == 64
        if status == 234:
            # Report a much larger required buffer; the reader must not retry.
            size_field.value = 4096
        elif status == 0:
            kind_field = ctypes.cast(value_type, ctypes.POINTER(wintypes.DWORD))
            kind_field.contents.value = kind
            ctypes.memmove(buffer, data, len(data))
            size_field.value = len(data)
        return status

    native_query = Mock(side_effect=query)
    loader = Mock(return_value=SimpleNamespace(RegQueryValueExW=native_query))
    monkeypatch.setattr(ctypes, "WinDLL", loader)
    result = windows_registry.read_registry_text(0, "fixture", 64)

    loader.assert_called_once_with("advapi32.dll")
    native_query.assert_called_once()
    assert result.bytes_read == charged
    assert result.truncated is truncated
    if expected_error is None:
        assert result.error is None
        assert result.text == "Synthetic \u03b1"
    else:
        assert isinstance(result.error, expected_error)
        assert not result.text
