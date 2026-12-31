"""Approved, integrity-checked model downloads and offline resolution."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import tempfile
import threading
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, cast

from muteinous.infrastructure.downloads import (
    BoundedOutput,
    InstallState,
    fetch_https,
    hash_file,
)
from muteinous.infrastructure.storage._filesystem import (
    StorageError,
    checked_stat,
    safe_name,
)
from muteinous.infrastructure.storage.space import SpaceRequirement, preflight

from .manifest import ModelFile, ModelManifest

_LOG = logging.getLogger(__name__)

Cancelled = Callable[[], bool]
Progress = Callable[[int, int], None]
Fetcher = Callable[[str, BinaryIO, Cancelled, Progress | None], None]


class ModelStoreError(RuntimeError):
    """A model cannot be downloaded, verified, activated or resolved safely."""


class SetupBlocker(ModelStoreError):
    """A required model is unavailable or its local integrity cannot be proven."""


class ModelMissing(SetupBlocker):
    """No selected installation exists for a model role."""


class ModelCorrupt(SetupBlocker):
    """The selected installation or its selection record cannot be verified."""


class ModelNotSupported(SetupBlocker):
    """A different model revision is selected for the requested role."""


class DownloadCancelled(ModelStoreError):
    """A cooperative model download was cancelled before publication."""


class ModelRejected(ModelStoreError):
    """Downloaded or installed model bytes failed pinned verification."""


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    model_id: str
    revision: str
    purpose: str
    files: tuple[str, ...]
    total_bytes: int
    source_host: str
    license_id: str
    artifact_key: str


@dataclass(frozen=True, slots=True)
class DownloadApproval:
    """Explicit caller approval, bound to one exact pinned artifact set."""

    artifact_key: str


@dataclass(frozen=True, slots=True)
class ActivationApproval:
    """Separate explicit approval to select an already-installed revision."""

    model_id: str
    revision: str


@dataclass(frozen=True, slots=True)
class ResolvedModel:
    manifest: ModelManifest
    directory: Path
    files: tuple[Path, ...]


def describe_download(manifest: ModelManifest) -> DownloadRequest:
    key_data = [
        manifest.model_id,
        manifest.revision,
        *(
            f"{entry.local_filename}:{entry.size}:{entry.sha256}"
            for entry in manifest.files
        ),
    ]
    key = hashlib.sha256("\0".join(key_data).encode("utf-8")).hexdigest()
    return DownloadRequest(
        model_id=manifest.model_id,
        revision=manifest.revision,
        purpose=f"{manifest.role} for {manifest.engine}",
        files=tuple(entry.local_filename for entry in manifest.files),
        total_bytes=sum(entry.size for entry in manifest.files),
        source_host="huggingface.co",
        license_id=manifest.license_id,
        artifact_key=key,
    )


def _default_fetch(
    url: str, output: BinaryIO, cancelled: Cancelled, progress: Progress | None
) -> None:
    fetch_https(
        url,
        output,
        cancelled,
        None
        if progress is None
        else lambda received, headers: progress(
            received, int(headers.get("Content-Length", "0"))
        ),
        cancelled_error=lambda: DownloadCancelled("Model download cancelled"),
        non_https_error=lambda: ModelRejected(
            "Model download redirected to a non-HTTPS URL"
        ),
    )


class ModelStore:
    """Local model storage rooted in a caller-owned application directory."""

    def __init__(self, root: Path, fetch: Fetcher = _default_fetch) -> None:
        self.root = root.absolute()
        self._fetch = fetch
        self._verified: set[tuple[str, str]] = set()
        self._lock = threading.RLock()
        self._ensure_directory(self.root)
        self._models = self.root / "models"
        self._ensure_directory(self._models)
        self._active_file = self.root / "active-models.json"

    def request(self, manifest: ModelManifest) -> DownloadRequest:
        return describe_download(manifest)

    def location(self, manifest: ModelManifest) -> Path:
        return self._install_path(manifest)

    def selected(self, manifest: ModelManifest) -> tuple[str, str] | None:
        try:
            selection = self._read_active().get(manifest.role)
        except SetupBlocker:
            return None
        if selection is None or selection == [manifest.model_id, manifest.revision]:
            return None
        return selection[0], selection[1]

    def selection_unreadable(self) -> bool:
        """Whether the active-model selection file exists but cannot be read."""
        try:
            self._read_active()
        except SetupBlocker:
            return True
        return False

    def state(self, manifest: ModelManifest) -> InstallState:
        if self.selection_unreadable():
            return InstallState.DAMAGED
        location = self.location(manifest)
        if not location.exists():
            return InstallState.ABSENT
        try:
            if self.check_active(manifest) is None:
                return InstallState.READY
            self._check_directory(location)
            self._check_inventory(manifest, location)
            return InstallState.UNSELECTED
        except OSError, StorageError, ModelStoreError:
            return InstallState.DAMAGED

    def download(
        self,
        manifest: ModelManifest,
        approval: DownloadApproval,
        *,
        cancelled: Cancelled = lambda: False,
        progress: Progress | None = None,
    ) -> Path:
        request = describe_download(manifest)
        if approval.artifact_key != request.artifact_key:
            raise ModelStoreError("Download approval does not match this artifact set")
        self._validate_manifest(manifest)
        destination = self._install_path(manifest)
        with self._lock:
            self._ensure_directory(destination.parent)
            if destination.exists():
                self._verify(manifest, destination)
                return destination
            preflight(
                (
                    SpaceRequirement(
                        destination.parent,
                        request.total_bytes,
                        request.total_bytes,
                    ),
                ),
                root=self.root,
            )
            staging = Path(
                tempfile.mkdtemp(prefix=".model-stage-", dir=destination.parent)
            )
            try:
                completed_bytes = 0
                for entry in manifest.files:
                    if cancelled():
                        raise DownloadCancelled("Model download cancelled")
                    target = staging / entry.local_filename
                    url = self._url(manifest, entry)
                    with target.open("xb") as output:
                        report = (
                            None
                            if progress is None
                            else lambda received, _per_file_total: progress(
                                completed_bytes + received, request.total_bytes
                            )
                        )
                        self._fetch(
                            url,
                            cast(
                                BinaryIO,
                                BoundedOutput(
                                    output,
                                    entry.size,
                                    lambda: ModelRejected(
                                        "Model download exceeded its pinned size: "
                                        f"{entry.local_filename}"
                                    ),
                                ),
                            ),
                            cancelled,
                            report,
                        )
                    if cancelled():
                        raise DownloadCancelled("Model download cancelled")
                    self._verify_file(target, entry)
                    completed_bytes += entry.size
                if destination.exists():
                    raise ModelStoreError("Model revision appeared during publication")
                os.replace(staging, destination)
                staging = Path()
                self._verified.add((manifest.model_id, manifest.revision))
                return destination
            except (OSError, StorageError) as exc:
                raise ModelStoreError("Could not publish verified model") from exc
            finally:
                if staging != Path() and staging.exists():
                    try:
                        shutil.rmtree(staging)
                    except OSError as exc:
                        _LOG.warning(
                            "Could not remove staging folder %s: %s", staging, exc
                        )

    def activate(self, manifest: ModelManifest, approval: ActivationApproval) -> None:
        if (
            approval.model_id != manifest.model_id
            or approval.revision != manifest.revision
        ):
            raise ModelStoreError("Activation approval does not match this revision")
        with self._lock:
            destination = self._install_path(manifest)
            if not destination.is_dir():
                raise SetupBlocker("Approved model revision is not installed")
            self._verify(manifest, destination)
            active = self._read_active()
            active[manifest.role] = [manifest.model_id, manifest.revision]
            self._write_active(active)

    def resolve_active(self, manifest: ModelManifest) -> ResolvedModel:
        with self._lock:
            try:
                active = self._read_active()
            except SetupBlocker as exc:
                raise ModelCorrupt(str(exc)) from exc
            selection = active.get(manifest.role)
            if selection is None:
                raise ModelMissing(
                    f"No active installed model for role {manifest.role}"
                )
            if selection != [manifest.model_id, manifest.revision]:
                raise ModelNotSupported(
                    f"No active installed model for role {manifest.role}"
                )
            destination = self._install_path(manifest)
            if not destination.is_dir():
                raise ModelMissing(f"Active model {manifest.model_id} is absent")
            try:
                self._verify(manifest, destination)
            except ModelStoreError as exc:
                raise ModelCorrupt(
                    f"Active model {manifest.model_id} is unverifiable"
                ) from exc
            return ResolvedModel(
                manifest,
                destination,
                tuple(destination / entry.local_filename for entry in manifest.files),
            )

    def check_active(self, manifest: ModelManifest) -> str | None:
        """Cheap dispatch-time check of selection, inventory and installed sizes."""
        try:
            with self._lock:
                active = self._read_active()
                if active.get(manifest.role) != [manifest.model_id, manifest.revision]:
                    return f"No active installed model for role {manifest.role}"
                destination = self._install_path(manifest)
                if not destination.is_dir():
                    return f"Active model {manifest.model_id} is absent"
                self._check_directory(destination)
                self._check_inventory(manifest, destination)
        except (OSError, StorageError, ModelStoreError) as error:
            return f"Active model {manifest.model_id} is unavailable: {error}"
        return None

    def _verify(self, manifest: ModelManifest, directory: Path) -> None:
        try:
            self._check_directory(directory)
            self._check_inventory(manifest, directory)
            key = (manifest.model_id, manifest.revision)
            if key in self._verified:
                return
            for entry in manifest.files:
                self._verify_file(directory / entry.local_filename, entry)
        except (OSError, StorageError) as exc:
            raise ModelStoreError(
                "Installed model integrity verification failed"
            ) from exc
        self._verified.add((manifest.model_id, manifest.revision))

    @staticmethod
    def _check_inventory(manifest: ModelManifest, directory: Path) -> None:
        expected = {entry.local_filename for entry in manifest.files}
        actual = {path.name for path in directory.iterdir()}
        if actual != expected:
            raise ModelStoreError("Installed model file inventory does not match")
        for entry in manifest.files:
            info = checked_stat(directory / entry.local_filename, directory=False)
            if info.st_size != entry.size:
                raise ModelStoreError(
                    f"Installed model artifact size does not match: {entry.local_filename}"
                )

    def invalidate_verification(
        self, model_id: str | None = None, revision: str | None = None
    ) -> None:
        """Invalidate one revision or all cached positive checks.

        Cached resolutions re-check selection, directory and file inventory/sizes,
        but not content hashes. Same-size content changes are detected only after
        this method invalidates that revision (or all revisions).
        """
        if (model_id is None) != (revision is None):
            raise ValueError("model_id and revision must be supplied together")
        with self._lock:
            if model_id is None:
                self._verified.clear()
            else:
                assert revision is not None
                self._verified.discard((model_id, revision))

    @staticmethod
    def _verify_file(path: Path, entry: ModelFile) -> None:
        checked_stat(path, directory=False)
        size, digest = hash_file(path)
        if size != entry.size or digest != entry.sha256:
            raise ModelRejected(
                f"Model artifact failed verification: {entry.local_filename}"
            )

    def _read_active(self) -> dict[str, list[str]]:
        if not self._active_file.exists():
            return {}
        try:
            raw = self._active_file.read_text(encoding="utf-8")
            value = json.loads(raw)
            if not isinstance(value, dict) or any(
                not isinstance(role, str)
                or not isinstance(identity, list)
                or len(identity) != 2
                or not all(isinstance(part, str) for part in identity)
                for role, identity in value.items()
            ):
                raise ValueError("invalid active model state")
            return value
        except (OSError, ValueError, TypeError) as exc:
            raise SetupBlocker("Active model selection is unreadable") from exc

    def _write_active(self, active: dict[str, list[str]]) -> None:
        temp = self.root / ".active-models.tmp"
        try:
            temp.write_text(
                json.dumps(active, sort_keys=True, separators=(",", ":")),
                encoding="utf-8",
            )
            os.replace(temp, self._active_file)
        except OSError as exc:
            temp.unlink(missing_ok=True)
            raise ModelStoreError("Could not publish active model selection") from exc

    def _install_path(self, manifest: ModelManifest) -> Path:
        return self._models / manifest.model_id / manifest.revision

    @staticmethod
    def _url(manifest: ModelManifest, entry: ModelFile) -> str:
        repo = "/".join(
            urllib.parse.quote(part, safe="")
            for part in manifest.upstream_repo.split("/")
        )
        path = "/".join(
            urllib.parse.quote(part, safe="") for part in entry.upstream_path.split("/")
        )
        revision = urllib.parse.quote(manifest.revision, safe="")
        return f"https://huggingface.co/{repo}/resolve/{revision}/{path}"

    @staticmethod
    def _validate_manifest(manifest: ModelManifest) -> None:
        if (
            not manifest.model_id
            or not manifest.revision
            or not manifest.upstream_repo
            or not manifest.files
            or any(
                not entry.local_filename
                or Path(entry.local_filename).name != entry.local_filename
                or entry.size <= 0
                or len(entry.sha256) != 64
                or any(char not in "0123456789abcdef" for char in entry.sha256)
                for entry in manifest.files
            )
        ):
            raise ModelStoreError("Invalid pinned model manifest")
        try:
            safe_name(manifest.model_id)
            safe_name(manifest.revision)
            for entry in manifest.files:
                safe_name(entry.local_filename)
                for part in entry.upstream_path.split("/"):
                    safe_name(part)
        except StorageError as exc:
            raise ModelStoreError("Unsafe path in pinned model manifest") from exc
        if len({entry.local_filename for entry in manifest.files}) != len(
            manifest.files
        ):
            raise ModelStoreError("Duplicate local model filename")

    def _ensure_directory(self, path: Path) -> None:
        current = self.root
        if path == self.root:
            path.mkdir(parents=True, exist_ok=True)
            self._check_directory(path)
            return
        self._check_directory(self.root)
        for part in path.relative_to(self.root).parts:
            current = current / part
            if not current.exists():
                current.mkdir()
            self._check_directory(current)

    def _check_directory(self, path: Path) -> None:
        checked_stat(path, directory=True)
        try:
            path.relative_to(self.root)
        except ValueError as exc:
            raise StorageError(
                "Model path is outside its application-owned root"
            ) from exc
