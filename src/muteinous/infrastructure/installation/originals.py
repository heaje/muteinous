"""Read-only access to verified pre-installation source files."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Callable

from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.installer import Installer
from muteinous.infrastructure.installation.manifest import (
    Manifest,
    ManifestFile,
    parse_manifest,
)
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    fingerprint_file,
)
from muteinous.infrastructure.sources.paths import ScanCancelled, source_path

_ADDED = object()


class OriginalUnavailable(InstallationError):
    """A managed source cannot be proven to contain its original content."""


class OriginalView:
    """Resolve game paths to originals without changing installation state."""

    def __init__(self, root: Path, app_root: Path | None = None) -> None:
        self.root = Path(root).absolute()
        self._root_identity = Path(os.path.realpath(self.root))
        self.app_root = (
            Path(os.path.realpath(app_root)) if app_root is not None else None
        )
        self._manifest_bytes: bytes | None = None
        self._manifest: Manifest | None = None
        self._records: dict[str, ManifestFile] = {}
        self._decisions: dict[str, Path | object] = {}
        self._folder: Path | None = None
        if self.app_root is None:
            return

        installer = Installer(self.app_root)
        folder = self._find_folder(installer)
        self._folder = folder
        manifest_path = folder / "manifest.json"
        try:
            self._manifest_bytes = manifest_path.read_bytes()
        except FileNotFoundError:
            self._check_overlaps()
            return
        except OSError as exc:
            raise InstallationError("Cannot read installation manifest.") from exc
        self._manifest = parse_manifest(self._manifest_bytes)
        try:
            if not os.path.samefile(
                Path(os.path.realpath(self._manifest.game_root)), self._root_identity
            ):
                raise InstallationError("Manifest belongs to a different game root.")
        except OSError as exc:
            raise InstallationError("Cannot verify installation game root.") from exc
        if self._manifest.state in {"applying", "restoring"}:
            raise OriginalUnavailable(
                "Installation is incomplete or in progress; run Restore first."
            )
        self._records = {
            record.destination.casefold(): record for record in self._manifest.files
        }
        self._check_overlaps()

    def _find_folder(self, installer: Installer) -> Path:
        assert self.app_root is not None
        candidate = installer._folder(self.app_root, self._root_identity)
        if (candidate / "manifest.json").exists():
            return candidate
        installations = self.app_root / "installations"
        try:
            candidates = installations.glob("*/manifest.json")
            for manifest_path in candidates:
                try:
                    manifest = installer._read_other_manifest(manifest_path)
                    other = Path(os.path.realpath(manifest.game_root))
                    if os.path.samefile(other, self._root_identity):
                        return manifest_path.parent
                except OSError, InstallationError:
                    continue
        except OSError:
            pass
        return candidate

    def _check_overlaps(self) -> None:
        assert self.app_root is not None
        installations = self.app_root / "installations"
        if not installations.exists():
            return
        installer = Installer(self.app_root)
        try:
            paths = installations.glob("*/manifest.json")
            for path in paths:
                try:
                    manifest = installer._read_other_manifest(path)
                    if manifest.state == "restored":
                        continue
                    other = Path(os.path.realpath(manifest.game_root))
                    if not other.exists():
                        continue
                    if os.path.samefile(other, self._root_identity):
                        continue
                    if (
                        other in self._root_identity.parents
                        or self._root_identity in other.parents
                    ):
                        raise OriginalUnavailable(
                            "Another active installation overlaps this folder; "
                            "open the folder that was installed to."
                        )
                except OriginalUnavailable:
                    raise
                except OSError, InstallationError:
                    continue
        except OSError:
            return

    def _record(self, relative: Path) -> ManifestFile | None:
        record = self._records.get(relative.as_posix().casefold())
        if record is None or relative.as_posix() == record.destination:
            return record
        try:
            if os.path.samefile(
                self.root.joinpath(*relative.parts),
                self.root.joinpath(*record.destination.split("/")),
            ):
                return record
        except OSError:
            pass
        return None

    def _resolve(self, relative: Path) -> Path | object | None:
        record = self._record(relative)
        if record is None or self._manifest is None or self._folder is None:
            return None
        key = record.destination.casefold()
        if key in self._decisions:
            return self._decisions[key]
        target = self.root.joinpath(*record.destination.split("/"))
        failure: OSError | None = None
        try:
            info = target.lstat()
            safe = (
                stat.S_ISREG(info.st_mode)
                and not stat.S_ISLNK(info.st_mode)
                and not (
                    getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                )
            )
            current = fingerprint_file(target) if safe else None
        except (OSError, UnstableSourceError) as exc:
            current = None
            safe = False
            failure = exc
        if record.operation == "replace":
            if safe and current == record.installed:
                assert self.app_root is not None
                installer = Installer(self.app_root)
                installed_root = Path(self._manifest.game_root)
                valid = installer._original_available(
                    self.app_root, installed_root, record
                )
                assert record.original is not None
                original = Installer._original_path(self._folder, record.original)
                if not valid:
                    raise self._unavailable(record)
                decision: Path | object = original
            elif safe and current == record.original:
                decision = None
            elif self._manifest.state == "restored":
                decision = None
            else:
                raise self._unavailable(record, failure)
        elif not safe:
            if isinstance(failure, FileNotFoundError):
                decision = None
            elif self._manifest.state == "restored":
                decision = None
            else:
                raise self._unavailable(record, failure)
        elif current == record.installed:
            decision = _ADDED
        elif self._manifest.state == "restored":
            decision = None
        else:
            raise self._unavailable(record)
        self._decisions[key] = decision
        return decision

    @staticmethod
    def _unavailable(
        record: ManifestFile, cause: OSError | None = None
    ) -> OriginalUnavailable:
        error = OriginalUnavailable(
            f"Cannot verify {record.destination}: it is missing or changed, or its "
            "saved original is damaged. Run Restore (changed files may need to be "
            "left in place) and try again."
        )
        if cause is not None:
            error.__cause__ = cause
        return error

    def path(self, relative: Path, *, directory: bool = False) -> Path:
        selected = self._resolve(relative)
        if selected is _ADDED:
            raise FileNotFoundError(relative)
        if selected is None:
            return source_path(self.root, relative, directory=directory)
        assert isinstance(selected, Path)
        assert self._folder is not None
        try:
            return source_path(
                self._folder / "originals",
                Path(selected.name),
                directory=directory,
            )
        except OSError as exc:
            record = self._record(relative)
            if record is None:
                raise
            raise self._unavailable(record, exc) from exc

    def is_added(self, relative: Path) -> bool:
        return self._resolve(relative) is _ADDED

    def verify(self, cancelled: Callable[[], bool] = lambda: False) -> None:
        for record in self._records.values():
            if cancelled():
                raise ScanCancelled()
            self._resolve(Path(record.destination))
        if cancelled():
            raise ScanCancelled()

    def require_unchanged(self) -> None:
        if self.app_root is None or self._folder is None:
            return
        try:
            current = (self._folder / "manifest.json").read_bytes()
        except FileNotFoundError:
            current = None
        except OSError as exc:
            raise InstallationError("Cannot recheck installation manifest.") from exc
        if current != self._manifest_bytes:
            raise OriginalUnavailable("Installation changed while reading; retry.")

    @property
    def has_managed_files(self) -> bool:
        return bool(self._records)

    @property
    def has_unrestored_installation(self) -> bool:
        """Whether this game has an installation manifest not marked restored."""
        return self._manifest is not None and self._manifest.state != "restored"

    @property
    def managed_destinations(self) -> frozenset[str]:
        """Case-preserving manifest destinations still owned by the installation."""
        if not self.has_unrestored_installation or self._manifest is None:
            return frozenset()
        return frozenset(record.destination for record in self._manifest.files)
