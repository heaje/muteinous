"""Apply and inspect managed installations without discarding recovery data."""

from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import stat
from collections.abc import Collection
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import replace as dataclass_replace
from enum import StrEnum
from pathlib import Path
from typing import Callable, Iterator

from muteinous.core.filtering.settings import AudioSettings
from muteinous.infrastructure.installation.errors import (
    ConfirmationRequired,
    InstallationBusy,
    InstallationError,
    InstallBlocked,
    RestoreBlocked,
)
from muteinous.infrastructure.installation.files import copy_verified
from muteinous.infrastructure.installation.guards import (
    GameSystem,
    RunningGuard,
    WindowsGameSystem,
    access_blocks,
    assess_apply,
    assess_restore,
    installation_warning,
)
from muteinous.infrastructure.installation.manifest import (
    Manifest,
    ManifestFile,
    load_manifest,
    write_manifest,
)
from muteinous.infrastructure.installation.paths import (
    Destination,
    validate_root,
    walk_destination,
)
from muteinous.infrastructure.installation.plan import (
    AddFile,
    InstallPlan,
    ReplaceFile,
    validate_plan,
)
from muteinous.infrastructure.installation.results import (
    BlockKind,
    ConfirmationKind,
    GuardReport,
    GuardWarning,
)
from muteinous.infrastructure.installation.survey import StampedFile
from muteinous.infrastructure.platform import durable_files
from muteinous.infrastructure.platform.file_lock import lock_exclusive
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.storage._filesystem import (
    InsufficientSpace,
    StorageError,
    checked_directory,
    checked_stat,
)
from muteinous.infrastructure.storage.space import (
    SpaceRequirement,
    preflight,
    translate_write_error,
)
from muteinous.models.source import SourceFingerprint


class FileState(StrEnum):
    ORIGINAL = "ORIGINAL"
    INSTALLED = "INSTALLED"
    CHANGED = "CHANGED"
    MISSING = "MISSING"


class InstallationState(StrEnum):
    NONE = "NONE"
    INSTALLED = "INSTALLED"
    INCOMPLETE = "INCOMPLETE"
    RESTORED = "RESTORED"


@dataclass(frozen=True)
class FileStatus:
    destination: str
    operation: str
    state: FileState
    original_available: bool


@dataclass(frozen=True)
class InstallationStatus:
    state: InstallationState
    experimental: bool = False
    files: tuple[FileStatus, ...] = ()
    content_id: str | None = None
    audio: AudioSettings | None = None
    manifest: Manifest | None = None
    warnings: tuple[GuardWarning, ...] = ()


@dataclass(frozen=True)
class RestoreReport:
    status: InstallationStatus
    left_unchanged: tuple[str, ...]
    complete: bool


@dataclass
class _FilesystemState:
    destination: str | None = None
    game_changes_started: bool = False


class Installer:
    def __init__(
        self,
        app_root: Path,
        *,
        system: GameSystem | None = None,
        recheck_seconds: float = 1.0,
    ) -> None:
        self.app_root = app_root
        self.system = system or WindowsGameSystem()
        self.recheck_seconds = recheck_seconds

    @contextmanager
    def _lock(self, app_root: Path) -> Iterator[Path]:
        installations = app_root / "installations"
        try:
            installations.mkdir(parents=True, exist_ok=True)
            checked_directory(installations, root=app_root)
            lock_path = installations / "lock"
            stream = lock_path.open("a+b")
        except OSError as exc:
            raise InstallationError(
                f"Cannot establish installation lock: {exc}"
            ) from exc
        with stream:
            if lock_path.stat().st_size == 0:
                stream.write(b"\0")
                stream.flush()
            try:
                lock_exclusive(stream)
            except OSError as exc:
                raise InstallationBusy(
                    "Another installation operation is active."
                ) from exc
            yield installations

    @contextmanager
    def _filesystem(self) -> Iterator[_FilesystemState]:
        state = _FilesystemState()
        try:
            yield state
        except (
            InstallationError,
            InsufficientSpace,
            PermissionError,
            OSError,
            StorageError,
        ) as exc:
            if isinstance(exc, InstallBlocked) and state.game_changes_started:
                exc.recovery_needed = True
            suffix = " Run Restore to recover." if state.game_changes_started else ""
            if isinstance(exc, (InstallationError, InsufficientSpace)):
                if suffix and "Run Restore to recover." not in str(exc):
                    exc.args = (f"{exc}{suffix}",)
                raise
            if isinstance(exc, OSError):
                try:
                    translate_write_error(exc)
                except InsufficientSpace as space_error:
                    if suffix:
                        space_error.args = (f"{space_error}{suffix}",)
                    raise
                except OSError:
                    pass
            destination = (
                f" {state.destination}" if state.destination is not None else ""
            )
            if isinstance(exc, PermissionError):
                message = (
                    f"The folder or file{destination} needs administrator rights "
                    f"or is in use.{suffix}"
                )
            else:
                message = f"Filesystem operation{destination} failed: {exc}.{suffix}"
            raise InstallationError(message) from exc

    @staticmethod
    def _key(root: Path) -> str:
        return hashlib.sha256(
            os.path.normcase(os.fspath(root)).encode("utf-8", "surrogatepass")
        ).hexdigest()[:32]

    def _folder(self, app_root: Path, root: Path) -> Path:
        return app_root / "installations" / self._key(root)

    def _manifest_path(self, app_root: Path, root: Path) -> Path:
        return self._folder(app_root, root) / "manifest.json"

    def _load(self, app_root: Path, root: Path) -> Manifest | None:
        manifest = load_manifest(self._manifest_path(app_root, root))
        if manifest is not None and os.path.normcase(
            manifest.game_root
        ) != os.path.normcase(os.fspath(root)):
            raise InstallationError("Manifest belongs to a different game root.")
        return manifest

    def _prepare_folder(self, app_root: Path, root: Path) -> Path:
        folder = self._folder(app_root, root)
        folder.mkdir(parents=True, exist_ok=True)
        checked_directory(folder, root=app_root)
        return folder

    @staticmethod
    def _check_staged(root: Path, operation: ReplaceFile | AddFile) -> int:
        staged = operation.staged
        if not staged.is_absolute():
            raise InstallationError(
                f"Staged file must be absolute: {operation.destination}"
            )
        info = staged.lstat()
        resolved = staged.resolve(strict=True)
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or info.st_nlink != 1
        ):
            raise InstallationError(
                f"Staged file is not an ordinary unlinked file: {operation.destination}"
            )
        if resolved == root or root in resolved.parents:
            raise InstallationError(
                f"Staged file is inside the game folder: {operation.destination}"
            )
        actual = fingerprint_file(staged)
        if actual != operation.staged_fingerprint:
            raise InstallationError(
                f"Staged fingerprint changed for {operation.destination}."
            )
        return info.st_size

    @staticmethod
    def _check_destination(
        root: Path, operation: ReplaceFile | AddFile
    ) -> tuple[Destination, int]:
        target = walk_destination(root, operation.destination)
        if isinstance(operation, AddFile):
            if target.exists:
                raise InstallationError(
                    f"Add destination already exists: {operation.destination}"
                )
            return target, 0
        if not target.exists:
            raise InstallationError(
                f"Replacement destination is missing: {operation.destination}"
            )
        info = target.path.lstat()
        if not info.st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH):
            raise PermissionError(operation.destination)
        with target.path.open("r+b"):
            pass
        actual = fingerprint_file(target.path)
        if actual != operation.original_fingerprint:
            raise InstallationError(
                f"Original changed since scan: {operation.destination}"
            )
        return target, info.st_size

    def _refuse_copied_installed_file(
        self, installations: Path, plan: InstallPlan
    ) -> None:
        replaced = [
            operation
            for operation in plan.operations
            if isinstance(operation, ReplaceFile)
        ]
        if not replaced:
            return
        installed_files: set[tuple[str, SourceFingerprint]] = set()
        for pattern in ("*/manifest.json", "*/history/*.json"):
            for manifest_path in installations.glob(pattern):
                manifest = self._read_other_manifest(manifest_path)
                installed_files.update(
                    (
                        record.destination.rsplit("/", 1)[-1].casefold(),
                        record.installed,
                    )
                    for record in manifest.files
                )
        for operation in replaced:
            name = operation.destination.rsplit("/", 1)[-1].casefold()
            if (name, operation.original_fingerprint) in installed_files:
                raise InstallationError(
                    f"{operation.destination} contains previously installed Muteinous bytes."
                )

    @staticmethod
    def _read_other_manifest(path: Path) -> Manifest:
        manifest = load_manifest(path)
        if manifest is None:
            raise InstallationError(
                f"Installation ownership record disappeared: {path}"
            )
        return manifest

    @staticmethod
    def _original_path(folder: Path, fingerprint: SourceFingerprint) -> Path:
        return folder / "originals" / str(fingerprint).split(":", 1)[1]

    def _saved_original_is_valid(self, folder: Path, operation: ReplaceFile) -> bool:
        path = self._original_path(folder, operation.original_fingerprint)
        if not os.path.lexists(path):
            return False
        try:
            info = checked_stat(path, directory=False)
            if info.st_nlink != 1:
                raise StorageError(f"Unexpected hard link: {path}")
            return fingerprint_file(path) == operation.original_fingerprint
        except OSError, StorageError:
            return False

    def _preflight(
        self,
        root: Path,
        folder: Path,
        plan: InstallPlan,
        staged_sizes: dict[str, int],
    ) -> None:
        unsaved: dict[str, int] = {}
        for operation in plan.operations:
            if isinstance(operation, ReplaceFile) and not self._saved_original_is_valid(
                folder, operation
            ):
                unsaved[str(operation.original_fingerprint)] = self._validated_size_for(
                    operation, root
                )
        original_bytes = sum(unsaved.values())
        staged_bytes = sum(staged_sizes.values())
        requirements = []
        if original_bytes:
            requirements.append(SpaceRequirement(folder, original_bytes + 1024 * 1024))
        if staged_bytes:
            requirements.append(SpaceRequirement(root, staged_bytes))
        if requirements:
            preflight(requirements)

    @staticmethod
    def _validated_size_for(operation: ReplaceFile, root: Path) -> int:
        target = walk_destination(root, operation.destination)
        if not target.exists:
            raise InstallationError(
                f"Replacement destination is missing: {operation.destination}"
            )
        return target.path.stat().st_size

    def _save_originals(self, root: Path, folder: Path, plan: InstallPlan) -> None:
        originals = folder / "originals"
        originals.mkdir(exist_ok=True)
        checked_directory(originals, root=folder.parent.parent)
        for operation in plan.operations:
            if not isinstance(operation, ReplaceFile):
                continue
            saved = self._original_path(folder, operation.original_fingerprint)
            if self._saved_original_is_valid(folder, operation):
                continue
            if os.path.lexists(saved):
                checked_stat(saved, directory=False)
            source = walk_destination(root, operation.destination)
            if not source.exists:
                raise InstallationError(
                    f"Original disappeared before backup: {operation.destination}"
                )
            temp = originals / f".{saved.name}-{secrets.token_hex(8)}.tmp"
            copy_verified(source.path, temp, operation.original_fingerprint)
            durable_files.replace(temp, saved)

    @staticmethod
    def _sync_recovery_directories(
        root: Path, app_root: Path, installations: Path, folder: Path
    ) -> None:
        originals = folder / "originals"
        for directory in (
            originals,
            folder,
            installations,
            app_root,
            app_root.parent,
        ):
            durable_files.sync_directory(directory)

    @staticmethod
    def _created_directories(root: Path, plan: InstallPlan) -> tuple[str, ...]:
        missing: set[str] = set()
        for operation in plan.operations:
            if not isinstance(operation, AddFile):
                continue
            parts = operation.destination.split("/")
            current = root
            for part in parts[:-1]:
                current = current / part
                relative = current.relative_to(root).as_posix()
                if not current.exists():
                    missing.add(relative)
        return tuple(sorted(missing, key=lambda value: (value.count("/"), value)))

    @staticmethod
    def _manifest_for_plan(
        root: Path,
        folder: Path,
        plan: InstallPlan,
        staged_sizes: dict[str, int],
        token: str,
        created: tuple[str, ...],
        programs: tuple[StampedFile, ...],
    ) -> Manifest:
        files = []
        managed_destinations = {
            operation.destination.casefold() for operation in plan.operations
        }
        for operation in plan.operations:
            original = (
                operation.original_fingerprint
                if isinstance(operation, ReplaceFile)
                else None
            )
            original_size = (
                (folder / "originals" / str(original).split(":", 1)[1]).stat().st_size
                if original is not None
                else None
            )
            files.append(
                ManifestFile(
                    operation.destination,
                    "replace" if isinstance(operation, ReplaceFile) else "add",
                    original,
                    original_size,
                    operation.staged_fingerprint,
                    staged_sizes[operation.destination],
                )
            )
        return Manifest(
            game_root=os.fspath(root),
            content_id=plan.basis.content_id,
            state="applying",
            experimental=plan.experimental,
            audio=plan.audio,
            audio_settings=plan.basis.audio_settings or "",
            language_rules=plan.basis.language_rules,
            language_outcome=plan.basis.language_outcome,
            edit_outcome=plan.basis.edits or "",
            sources={str(key): value for key, value in plan.basis.sources.items()},
            token=token,
            files=tuple(files),
            created_directories=created,
            left_unchanged=(),
            scope=plan.scope,
            program_files=tuple(
                item
                for item in programs
                if item.path.casefold() not in managed_destinations
            ),
        )

    @staticmethod
    def _store_history(folder: Path, manifest: Manifest) -> None:
        history = folder / "history"
        history.mkdir(exist_ok=True)
        checked_directory(history, root=folder.parent.parent)
        write_manifest(history / f"{manifest.token}.json", manifest)

    def _stage_game_temporaries(
        self, root: Path, plan: InstallPlan, token: str
    ) -> tuple[Path, ...]:
        temporary_paths = []
        for index, operation in enumerate(plan.operations):
            target = walk_destination(root, operation.destination)
            temporary = self._game_temp_path(root, token, index, operation.destination)
            copy_verified(
                operation.staged,
                temporary,
                operation.staged_fingerprint,
            )
            if isinstance(operation, ReplaceFile):
                shutil.copymode(target.path, temporary)
            temporary_paths.append(temporary)
        return tuple(temporary_paths)

    @staticmethod
    def _game_temp_path(root: Path, token: str, index: int, destination: str) -> Path:
        target = root.joinpath(*destination.split("/"))
        return target.parent / f".mtn-{token}-{index}.tmp"

    def _prepare_game_folder(
        self,
        root: Path,
        manifest: Manifest,
    ) -> None:
        for relative in manifest.created_directories:
            walk_destination(root, f"{relative}/.mtn-directory-probe")
            directory = root.joinpath(*relative.split("/"))
            if not directory.exists():
                durable_files.make_directory(directory)

    def _commit(
        self,
        root: Path,
        plan: InstallPlan,
        temporary_paths: tuple[Path, ...],
        guard: Callable[[], None],
    ) -> None:
        for operation, temporary in zip(plan.operations, temporary_paths, strict=True):
            guard()
            target = walk_destination(root, operation.destination)
            if isinstance(operation, ReplaceFile):
                if (
                    not target.exists
                    or fingerprint_file(target.path) != operation.original_fingerprint
                ):
                    raise InstallationError(
                        f"Destination changed before replacement: {operation.destination}"
                    )
                durable_files.replace(temporary, target.path)
            else:
                if target.exists:
                    raise InstallationError(
                        f"Add destination appeared during apply: {operation.destination}"
                    )
                durable_files.rename_new(temporary, target.path)

    def _finish_manifest(self, root: Path, manifest: Manifest) -> Manifest:
        for record in manifest.files:
            target = walk_destination(root, record.destination)
            if not target.exists or fingerprint_file(target.path) != record.installed:
                raise InstallationError(
                    f"Installed fingerprint mismatch: {record.destination}"
                )
        return dataclass_replace(manifest, state="installed")

    def apply(
        self,
        game_root: Path,
        plan: InstallPlan,
        *,
        confirmed: Collection[ConfirmationKind] = (),
    ) -> InstallationStatus:
        validate_plan(plan)
        root, app_root = validate_root(game_root, self.app_root)
        with self._filesystem() as filesystem:
            with self._lock(app_root) as installations:
                existing = self._load(app_root, root)
                if existing is not None and existing.state != "restored":
                    raise InstallationError(
                        "An installation already exists; restore first."
                    )
                assessment = assess_apply(root, self.system, plan, previous=existing)
                report = assessment.report
                if report.blocks:
                    raise InstallBlocked(report)
                if report.missing(confirmed):
                    raise ConfirmationRequired(report)
                guard = RunningGuard(
                    root, self.system, assessment.programs, self.recheck_seconds
                )
                staged_sizes = {}
                for operation in plan.operations:
                    filesystem.destination = operation.destination
                    staged_sizes[operation.destination] = self._check_staged(
                        root, operation
                    )
                for operation in plan.operations:
                    filesystem.destination = operation.destination
                    self._check_destination(root, operation)
                self._refuse_copied_installed_file(installations, plan)
                folder = self._prepare_folder(app_root, root)
                self._preflight(root, folder, plan, staged_sizes)
                guard.now()
                self._save_originals(root, folder, plan)
                self._sync_recovery_directories(root, app_root, installations, folder)

                token = secrets.token_hex(8)
                created = self._created_directories(root, plan)
                manifest = self._manifest_for_plan(
                    root,
                    folder,
                    plan,
                    staged_sizes,
                    token,
                    created,
                    assessment.programs,
                )
                manifest_path = self._manifest_path(app_root, root)
                if existing is not None:
                    self._store_history(folder, existing)
                guard.now()
                write_manifest(manifest_path, manifest)

                filesystem.game_changes_started = True
                guard()
                self._prepare_game_folder(root, manifest)
                temporary_paths = self._stage_game_temporaries(root, plan, token)
                self._commit(root, plan, temporary_paths, guard)
                installed = self._finish_manifest(root, manifest)
                write_manifest(manifest_path, installed)
                return self._status(root, app_root, installed)

    def check_apply(self, game_root: Path, plan: InstallPlan) -> GuardReport:
        validate_plan(plan)
        try:
            root, app_root = validate_root(game_root, self.app_root)
        except InstallBlocked as exc:
            return exc.report
        with self._filesystem():
            with self._lock(app_root):
                previous = self._load(app_root, root)
                if previous is not None and previous.state != "restored":
                    raise InstallationError(
                        "An installation already exists; restore first."
                    )
                return assess_apply(root, self.system, plan, previous=previous).report

    def check_restore(self, game_root: Path) -> GuardReport:
        try:
            root, app_root = validate_root(game_root, self.app_root)
        except InstallBlocked as exc:
            return exc.report
        with self._filesystem():
            with self._lock(app_root):
                manifest = self._load(app_root, root)
                if manifest is None:
                    raise InstallationError("No installation manifest exists.")
                assessment = assess_restore(root, self.system, manifest)
                if any(
                    block.kind is BlockKind.FOLDER_UNREADABLE
                    for block in assessment.report.blocks
                ):
                    return assessment.report
                statuses = self._classify(root, app_root, manifest)
                destinations = tuple(
                    record.destination
                    for record, status in zip(manifest.files, statuses, strict=True)
                    if status.state is FileState.INSTALLED and status.original_available
                )
                blocks = access_blocks(root, self.system, destinations)
                warning = installation_warning(
                    root,
                    manifest,
                    tuple(
                        item.destination
                        for item in statuses
                        if item.state in {FileState.CHANGED, FileState.MISSING}
                    ),
                )
                return GuardReport(
                    (*assessment.report.blocks, *blocks),
                    warnings=(warning,) if warning else (),
                )

    def _original_available(
        self, app_root: Path, root: Path, record: ManifestFile
    ) -> bool:
        if record.operation == "add":
            return True
        original = self._original_path(
            self._folder(app_root, root), record.original or SourceFingerprint("")
        )
        try:
            info = checked_stat(original, directory=False)
            return info.st_nlink == 1 and fingerprint_file(original) == record.original
        except OSError, StorageError:
            return False

    def _classify(
        self, root: Path, app_root: Path, manifest: Manifest
    ) -> tuple[FileStatus, ...]:
        statuses = []
        for record in manifest.files:
            try:
                target = walk_destination(root, record.destination)
                if not target.exists:
                    state = (
                        FileState.MISSING
                        if record.operation == "replace"
                        else FileState.ORIGINAL
                    )
                else:
                    current = fingerprint_file(target.path)
                    if current == record.installed:
                        state = FileState.INSTALLED
                    elif record.operation == "replace" and current == record.original:
                        state = FileState.ORIGINAL
                    else:
                        state = FileState.CHANGED
            except InstallationError:
                state = FileState.CHANGED
            statuses.append(
                FileStatus(
                    record.destination,
                    record.operation,
                    state,
                    self._original_available(app_root, root, record),
                )
            )
        return tuple(statuses)

    @staticmethod
    def _safe_parent(root: Path, destination: str) -> None:
        parts = destination.split("/")
        probe = "/".join((*parts[:-1], ".mtn-restore-safety-probe"))
        walk_destination(root, probe)

    def _remove_owned_temporaries(
        self,
        root: Path,
        manifest: Manifest,
        guard: Callable[[], None],
    ) -> None:
        for index, record in enumerate(manifest.files):
            temporary = self._game_temp_path(
                root, manifest.token, index, record.destination
            )
            if not os.path.lexists(temporary):
                continue
            self._safe_parent(root, record.destination)
            guard()
            self._safe_parent(root, record.destination)
            info = temporary.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise InstallationError(
                    f"Unsafe installation temporary: {record.destination}"
                )
            durable_files.remove(temporary)

    @staticmethod
    def _writable_target(root: Path, record: ManifestFile) -> Destination:
        target = walk_destination(root, record.destination)
        if not target.exists:
            raise InstallationError(
                f"Cannot restore missing destination: {record.destination}"
            )
        info = target.path.lstat()
        if not info.st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH):
            raise PermissionError(record.destination)
        with target.path.open("r+b"):
            pass
        return target

    def _restore_installed_file(
        self,
        root: Path,
        folder: Path,
        manifest: Manifest,
        index: int,
        record: ManifestFile,
        guard: Callable[[], None],
    ) -> None:
        guard()
        target = walk_destination(root, record.destination)
        if not target.exists or fingerprint_file(target.path) != record.installed:
            raise InstallationError(
                f"Destination changed before restore: {record.destination}"
            )
        if record.operation == "add":
            guard()
            target = walk_destination(root, record.destination)
            if not target.exists or fingerprint_file(target.path) != record.installed:
                raise InstallationError(
                    f"Destination changed before removal: {record.destination}"
                )
            durable_files.remove(target.path)
            return

        saved = self._original_path(folder, record.original or SourceFingerprint(""))
        temporary = self._game_temp_path(
            root, manifest.token, index, record.destination
        )
        copy_verified(saved, temporary, record.original or SourceFingerprint(""))
        shutil.copymode(target.path, temporary)
        guard()
        target = walk_destination(root, record.destination)
        if not target.exists or fingerprint_file(target.path) != record.installed:
            raise InstallationError(
                f"Destination changed before restore: {record.destination}"
            )
        durable_files.replace(temporary, target.path)

    def _remove_created_directories(
        self, root: Path, manifest: Manifest, guard: Callable[[], None]
    ) -> None:
        def safe_empty_directory(relative: str) -> Path | None:
            current = root
            device = root.lstat().st_dev
            parts = relative.split("/")
            for index, part in enumerate(parts):
                current = current / part
                try:
                    info = current.lstat()
                except FileNotFoundError:
                    return None
                if (
                    not stat.S_ISDIR(info.st_mode)
                    or stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    or info.st_dev != device
                ):
                    return None
                if index == len(parts) - 1:
                    if next(current.iterdir(), None) is not None:
                        return None
            return current

        for relative in sorted(
            manifest.created_directories,
            key=lambda value: (value.count("/"), value),
            reverse=True,
        ):
            directory = safe_empty_directory(relative)
            if directory is None:
                continue
            guard()
            directory = safe_empty_directory(relative)
            if directory is None:
                continue
            durable_files.remove_directory(directory)

    def _restore_locked(
        self,
        root: Path,
        app_root: Path,
        manifest: Manifest,
        guard: RunningGuard,
        leave_changed_files: bool,
        filesystem: _FilesystemState,
    ) -> RestoreReport:
        folder = self._folder(app_root, root)
        self._remove_owned_temporaries(root, manifest, guard)
        statuses = self._classify(root, app_root, manifest)
        status = self._status(root, app_root, manifest, statuses)
        if manifest.state == "restored" and not any(
            item.state is FileState.INSTALLED for item in statuses
        ):
            return RestoreReport(status, manifest.left_unchanged, True)

        blocking = tuple(
            item
            for item in statuses
            if item.state in {FileState.CHANGED, FileState.MISSING}
            or (item.state is FileState.INSTALLED and not item.original_available)
        )
        changed_or_missing = tuple(
            item.destination
            for item in statuses
            if item.state in {FileState.CHANGED, FileState.MISSING}
        )
        if blocking and not leave_changed_files:
            raise RestoreBlocked(RestoreReport(status, changed_or_missing, False))

        to_restore = [
            (index, record, file_status)
            for index, (record, file_status) in enumerate(
                zip(manifest.files, statuses, strict=True)
            )
            if file_status.state is FileState.INSTALLED
            and file_status.original_available
        ]
        access = access_blocks(
            root, self.system, tuple(record.destination for _, record, _ in to_restore)
        )
        if access:
            raise InstallBlocked(GuardReport(blocks=access))
        largest_original = 0
        for _, record, _ in to_restore:
            filesystem.destination = record.destination
            self._writable_target(root, record)
            if record.operation == "replace":
                saved = self._original_path(
                    folder, record.original or SourceFingerprint("")
                )
                largest_original = max(largest_original, saved.stat().st_size)
        if largest_original:
            preflight((SpaceRequirement(root, largest_original),))

        restoring = dataclass_replace(manifest, state="restoring")
        guard.now()
        write_manifest(self._manifest_path(app_root, root), restoring)
        filesystem.game_changes_started = True
        for index, record, _ in to_restore:
            filesystem.destination = record.destination
            self._restore_installed_file(root, folder, restoring, index, record, guard)
        self._remove_created_directories(root, restoring, guard)

        final_statuses = self._classify(root, app_root, restoring)
        missing_original = any(
            item.state is FileState.INSTALLED and not item.original_available
            for item in final_statuses
        )
        left_unchanged = tuple(
            item.destination
            for item in final_statuses
            if item.state in {FileState.CHANGED, FileState.MISSING}
        )
        final_manifest = dataclass_replace(
            restoring,
            state="restoring" if missing_original else "restored",
            left_unchanged=left_unchanged,
        )
        write_manifest(self._manifest_path(app_root, root), final_manifest)
        final_status = self._status(root, app_root, final_manifest, final_statuses)
        return RestoreReport(final_status, left_unchanged, not missing_original)

    def _status(
        self,
        root: Path,
        app_root: Path,
        manifest: Manifest | None,
        statuses: tuple[FileStatus, ...] | None = None,
    ) -> InstallationStatus:
        if manifest is None:
            return InstallationStatus(InstallationState.NONE)
        if manifest.state in {"applying", "restoring"}:
            state = InstallationState.INCOMPLETE
        else:
            state = InstallationState(manifest.state.upper())
        classified = (
            statuses
            if statuses is not None
            else self._classify(root, app_root, manifest)
        )
        return InstallationStatus(
            state,
            manifest.experimental,
            classified,
            manifest.content_id,
            manifest.audio,
            manifest,
        )

    def verify(self, game_root: Path) -> InstallationStatus:
        root, app_root = validate_root(game_root, self.app_root)
        with self._filesystem():
            with self._lock(app_root):
                manifest = self._load(app_root, root)
                status = self._status(root, app_root, manifest)
                if manifest is None:
                    return status
                changed = tuple(
                    item.destination
                    for item in status.files
                    if item.state in {FileState.CHANGED, FileState.MISSING}
                )
                warning = installation_warning(root, manifest, changed)
                return dataclass_replace(status, warnings=(warning,) if warning else ())

    def restore(
        self,
        game_root: Path,
        *,
        leave_changed_files: bool = False,
    ) -> RestoreReport:
        root, app_root = validate_root(game_root, self.app_root)
        with self._filesystem() as filesystem:
            with self._lock(app_root):
                manifest = self._load(app_root, root)
                if manifest is None:
                    raise InstallationError("No installation manifest exists.")
                assessment = assess_restore(root, self.system, manifest)
                report = assessment.report
                if report.blocks:
                    raise InstallBlocked(report)
                guard = RunningGuard(
                    root, self.system, assessment.programs, self.recheck_seconds
                )
                return self._restore_locked(
                    root,
                    app_root,
                    manifest,
                    guard,
                    leave_changed_files,
                    filesystem,
                )
