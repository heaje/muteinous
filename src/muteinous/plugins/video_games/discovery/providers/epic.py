"""Epic Games Launcher manifest discovery."""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import override

from muteinous.infrastructure.platform.environment import OperatingSystem

from .. import _registry, context
from .base import InstallationProvider


def _json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("ambiguous JSON metadata key")
        result[key] = value
    return result


def _windows_registry_values(
    state: context.DiscoveryContext,
) -> Iterator[str]:
    """Read Epic AppDataPath from the four supported registry views."""
    import winreg

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            state.step()
            try:
                with winreg.OpenKey(
                    hive,
                    r"Software\Epic Games\EpicGamesLauncher",
                    0,
                    winreg.KEY_READ | view,
                ) as key:
                    try:
                        yield _registry._registry_text(state, key, "AppDataPath")
                    except FileNotFoundError:
                        pass
                    except (OSError, ValueError) as error:
                        state.issue("Epic registry", str(error))
            except FileNotFoundError:
                pass
            except OSError as error:
                state.issue("Epic registry", str(error))


class EpicProvider(InstallationProvider):
    """Discover Epic installations from launcher-owned metadata."""

    def __init__(
        self,
        directory: Callable[[context.DiscoveryContext], Path | None] | None = None,
        data_folders: Callable[[context.DiscoveryContext], Iterable[Path]]
        | None = None,
    ) -> None:
        self._directory = directory
        self._data_folders = data_folders

    @override
    def discover(self, state: context.DiscoveryContext) -> None:
        # The original injection continues to mean a Manifests directory, not a
        # launcher data folder; existing callers therefore never gain registry
        # or installations.jsonl behavior implicitly.
        if self._directory is not None:
            directory = self._directory(state)
            if directory is not None:
                self._manifests(state, directory)
            return

        folders = self._data_folders
        if folders is None:
            if state.os == OperatingSystem.MACOS:
                folders = self._macos_data_folders
            elif state.os == OperatingSystem.WINDOWS:
                folders = self._windows_data_folders
            else:
                state.issue("Epic", f"automatic discovery unavailable on {state.os}")
                return
        for folder in folders(state):
            state.step()
            sources = self._ordinary_data_folder(state, folder)
            if sources is None:
                continue
            has_manifests, has_log = sources
            if has_manifests:
                self._manifests(state, folder / "Manifests")
            if has_log:
                self._installations(state, folder / "installations.jsonl")

    @staticmethod
    def _manifests(state: context.DiscoveryContext, directory: Path) -> None:
        try:
            info = directory.lstat()
        except FileNotFoundError, NotADirectoryError:
            return
        except OSError as error:
            state.issue(directory, str(error))
            return
        if not context._ordinary(info) or not stat.S_ISDIR(info.st_mode):
            state.issue(directory, "metadata directory is not an ordinary directory")
            return
        for path in state.files(directory):
            if path.suffix.lower() != ".item":
                continue
            try:
                data = context._object(
                    json.loads(state.read(path), object_pairs_hook=_json_object)
                )
                if data.get("bIsIncompleteInstall") is True:
                    state.issue(path, "launcher reports incomplete installation")
                state.add(data.get("InstallLocation"), data.get("DisplayName"), "epic")
            except (OSError, ValueError, RecursionError) as error:
                state.issue(path, str(error))

    @staticmethod
    def _installations(state: context.DiscoveryContext, path: Path) -> None:
        try:
            lines = state.read(path).split("\n")
        except (OSError, ValueError, RecursionError) as error:
            state.issue(path, str(error))
            return
        latest: dict[str, tuple[int, dict[str, object]]] = {}
        for number, line in enumerate(lines, 1):
            try:
                state.step()
            except context._LimitReached:
                state.truncated = True
                state.issue(path, "discovery entry budget exhausted")
                break
            line = line.removesuffix("\r")
            if not line.strip():
                continue
            try:
                entry = context._object(
                    json.loads(line, object_pairs_hook=_json_object)
                )
            except ValueError, RecursionError:
                state.issue(path, f"invalid metadata on line {number}")
                continue
            identifier = entry.get("installationId")
            if isinstance(identifier, str):
                latest[identifier] = (number, entry)
        for number, entry in latest.values():
            parent = entry.get("parentInstallationId")
            if isinstance(parent, str) and parent:
                continue
            location = entry.get("dir")
            if not isinstance(location, str):
                if "dir" in entry:
                    state.issue(
                        path,
                        f"invalid metadata on line {number}: invalid installation path",
                    )
                continue
            if entry.get("complete") is not True:
                state.issue(path, "launcher reports incomplete installation")
            state.add(location, None, "epic")

    @staticmethod
    def _ordinary_data_folder(
        state: context.DiscoveryContext, folder: Path
    ) -> tuple[bool, bool] | None:
        if not context._valid_path(folder):
            state.issue(folder, "invalid Epic data folder")
            return None
        if not state.allows_location(folder):
            return None
        try:
            info = folder.lstat()
        except FileNotFoundError, NotADirectoryError:
            state.issue(folder, "registered Epic data folder is missing or unusable")
            return None
        except OSError as error:
            state.issue(folder, str(error))
            return None
        if not context._ordinary(info) or not stat.S_ISDIR(info.st_mode):
            state.issue(folder, "Epic data folder is not an ordinary directory")
            return None
        has_manifests, has_log = EpicProvider._data_sources(folder)
        if not has_manifests and not has_log:
            state.issue(folder, "registered Epic data folder has no usable metadata")
            return None
        return has_manifests, has_log

    @staticmethod
    def _data_sources(folder: Path) -> tuple[bool, bool]:
        """Identify ordinary legacy and current metadata sources in a data folder."""
        sources: list[bool] = []
        for path, expected in (
            (folder / "Manifests", stat.S_ISDIR),
            (folder / "installations.jsonl", stat.S_ISREG),
        ):
            try:
                info = path.lstat()
            except OSError:
                sources.append(False)
                continue
            sources.append(context._ordinary(info) and expected(info.st_mode))
        return sources[0], sources[1]

    @staticmethod
    def _usable_default_folder(state: context.DiscoveryContext, folder: Path) -> bool:
        if not context._valid_path(folder) or not state.allows_location(folder):
            return False
        try:
            info = folder.lstat()
        except FileNotFoundError, NotADirectoryError:
            return False
        except OSError as error:
            state.issue(folder, str(error))
            return False
        return (
            context._ordinary(info)
            and stat.S_ISDIR(info.st_mode)
            and any(EpicProvider._data_sources(folder))
        )

    @staticmethod
    def _windows_data_folders(state: context.DiscoveryContext) -> Iterator[Path]:
        values = _windows_registry_values(state)
        found = False
        seen: set[str] = set()
        for value in values:
            found = True
            folder = Path(value)
            key = os.path.normcase(os.path.normpath(str(folder)))
            if key not in seen:
                seen.add(key)
                yield folder
        if found:
            return
        program_data = os.environ.get("ProgramData")
        default_folder = (
            Path(program_data) / "Epic/EpicGamesLauncher/Data" if program_data else None
        )
        if default_folder is not None:
            # Missing legacy default is expected when the launcher is absent.
            if EpicProvider._usable_default_folder(state, default_folder):
                yield default_folder

    @staticmethod
    def _macos_data_folders(state: context.DiscoveryContext) -> Iterator[Path]:
        home = Path.home()
        for folder in (
            home / "Library/Application Support/Epic/EpicGamesLauncher/Data",
            home / "Library/Application Support/com.epicgames.eglv2",
        ):
            if EpicProvider._usable_default_folder(state, folder):
                yield folder
