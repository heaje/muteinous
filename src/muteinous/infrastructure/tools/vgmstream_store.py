"""Consent-gated vgmstream acquisition and executable-path resolution."""

from __future__ import annotations

import hashlib
import http.client
import logging
import os
import platform
import shutil
import sys
import tempfile
import threading
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, BinaryIO, cast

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

from . import ToolCancelled, ToolRejected, ToolUnavailable

_LOG = logging.getLogger(__name__)

Cancelled = Callable[[], bool]
Progress = Callable[[int, int], None]
Fetcher = Callable[[str, BinaryIO, Cancelled, Progress | None], None]

_URL = (
    "https://github.com/vgmstream/vgmstream/releases/download/r2168/vgmstream-win64.zip"
)
_ARCHIVE_SIZE = 4574355
_ARCHIVE_SHA256 = "692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229"
_MEMBERS = (
    "avcodec-vgmstream-63.dll",
    "avformat-vgmstream-63.dll",
    "avutil-vgmstream-61.dll",
    "COPYING",
    "libcelt-0061.dll",
    "libcelt-0110.dll",
    "libmpg123-0.dll",
    "libspeex-1.dll",
    "libvorbis.dll",
    "README.md",
    "swresample-vgmstream-7.dll",
    "USAGE.md",
    "vgmstream-cli.exe",
)
_UNPACKED_SIZE = 11001512
_LICENSES = (
    "vgmstream (ISC-style); bundled FFmpeg libraries and libmpg123 (LGPL 2.1); "
    "libvorbis, CELT and Speex (BSD-style). The download contains no third-party "
    "licence texts or source; see upstream ext_libs/licenses."
)
_RIGHTS = (
    "Includes decoders with unresolved rights questions: G.719, Wwise Vorbis "
    "codebooks, ATRAC9, G.722.1 and Bink Audio. Provisional use for Wwise, "
    "FMOD/FSB, ISACT and SEAD audio reading only."
)


@dataclass(frozen=True, slots=True)
class ToolArtifact:
    tool: str
    version: str
    url: str
    size: int
    sha256: str
    members: tuple[str, ...]
    unpacked_size: int
    executable: str
    licenses: str
    rights_note: str


VGMSTREAM_R2168 = ToolArtifact(
    "vgmstream",
    "r2168",
    _URL,
    _ARCHIVE_SIZE,
    _ARCHIVE_SHA256,
    _MEMBERS,
    _UNPACKED_SIZE,
    "vgmstream-cli.exe",
    _LICENSES,
    _RIGHTS,
)


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    tool: str
    version: str
    purpose: str
    source_url: str
    licenses: str
    rights_note: str
    download_bytes: int
    unpacked_bytes: int
    platform: str
    artifact_key: str


@dataclass(frozen=True, slots=True)
class DownloadApproval:
    artifact_key: str


def _platform_supported() -> bool:
    return sys.platform == "win32" and platform.machine().upper() == "AMD64"


def _default_fetch(
    url: str, output: BinaryIO, cancelled: Cancelled, progress: Progress | None
) -> None:
    fetch_https(
        url,
        output,
        cancelled,
        None if progress is None else lambda received, _headers: progress(received, 0),
        cancelled_error=lambda: ToolCancelled("vgmstream download cancelled"),
        non_https_error=lambda: ToolRejected(
            "vgmstream download redirected to a non-HTTPS URL"
        ),
    )


class VgmstreamStore:
    def __init__(
        self,
        root: Path,
        *,
        artifact: ToolArtifact = VGMSTREAM_R2168,
        fetch: Fetcher = _default_fetch,
    ) -> None:
        self.root = root.absolute()
        self.artifact = artifact
        self._fetch = fetch
        self._lock = threading.RLock()

    def request(self) -> DownloadRequest:
        artifact = self.artifact
        identity = [
            artifact.tool,
            artifact.version,
            artifact.url,
            f"{artifact.size}:{artifact.sha256}",
            *artifact.members,
        ]
        key = hashlib.sha256("\0".join(identity).encode("utf-8")).hexdigest()
        return DownloadRequest(
            artifact.tool,
            artifact.version,
            "Read Wwise, FMOD/FSB, ISACT and SEAD audio",
            artifact.url,
            artifact.licenses,
            artifact.rights_note,
            artifact.size,
            artifact.unpacked_size,
            "Windows x64",
            key,
        )

    def location(self) -> Path:
        return self._install_path()

    def state(self) -> InstallState:
        if not _platform_supported():
            return InstallState.UNSUPPORTED
        destination = self._install_path()
        if not destination.exists():
            return InstallState.ABSENT
        try:
            self._installed_executable(destination)
            return InstallState.READY
        except ToolUnavailable:
            return InstallState.DAMAGED

    def download(
        self,
        approval: DownloadApproval,
        *,
        cancelled: Cancelled = lambda: False,
        progress: Progress | None = None,
    ) -> Path:
        if approval.artifact_key != self.request().artifact_key:
            raise ToolUnavailable("Download approval does not match this artifact")
        self._require_platform()
        destination = self._install_path()
        with self._lock:
            try:
                self._ensure_parent(destination.parent)
                if destination.exists():
                    return self._installed_executable(destination)
                preflight(
                    (
                        SpaceRequirement(
                            destination.parent,
                            self.artifact.size,
                            self.artifact.size + self.request().unpacked_bytes,
                        ),
                    ),
                    root=self.root,
                )
                stage = Path(
                    tempfile.mkdtemp(prefix=".vgmstream-stage-", dir=destination.parent)
                )
                try:
                    archive = stage / "archive.zip"
                    with archive.open("xb") as output:
                        report_progress = (
                            None
                            if progress is None
                            else lambda received, _total: progress(
                                received, self.artifact.size
                            )
                        )
                        self._fetch(
                            self.artifact.url,
                            cast(
                                BinaryIO,
                                BoundedOutput(
                                    output,
                                    self.artifact.size,
                                    lambda: ToolRejected(
                                        "vgmstream download exceeded its pinned size"
                                    ),
                                ),
                            ),
                            cancelled,
                            report_progress,
                        )
                    if cancelled():
                        raise ToolCancelled("vgmstream download cancelled")
                    self._verify_archive(archive, self.artifact)
                    extracted = stage / "verified"
                    extracted.mkdir()
                    self._extract(archive, extracted, cancelled)
                    executable = extracted / self.artifact.executable
                    if not executable.is_file():
                        raise ToolRejected("vgmstream archive lacks its executable")
                    archive.unlink()
                    if destination.exists():
                        raise ToolUnavailable(
                            "vgmstream install appeared during publication"
                        )
                    os.replace(extracted, destination)
                    return destination / self.artifact.executable
                finally:
                    if stage.exists():
                        try:
                            shutil.rmtree(stage)
                        except OSError as exc:
                            _LOG.warning(
                                "Could not remove staging folder %s: %s", stage, exc
                            )
            except ToolCancelled:
                raise
            except (
                OSError,
                http.client.HTTPException,
                StorageError,
                zipfile.BadZipFile,
                RuntimeError,
                ValueError,
            ) as exc:
                if isinstance(exc, ToolUnavailable):
                    raise
                raise ToolUnavailable(
                    f"Could not install verified vgmstream: {exc}"
                ) from exc

    def resolve(self) -> Path:
        self._require_platform()
        destination = self._install_path()
        with self._lock:
            if not destination.exists():
                raise ToolUnavailable(
                    f"vgmstream {self.artifact.version} is not installed; it can be downloaded after approval"
                )
            return self._installed_executable(destination)

    def _installed_executable(self, destination: Path) -> Path:
        try:
            executable = destination / self.artifact.executable
            checked_stat(executable, directory=False)
            return executable
        except (OSError, StorageError, ValueError) as exc:
            raise ToolUnavailable(
                f"Installed vgmstream executable is missing or not an ordinary file in {destination}"
            ) from exc

    def _extract(self, archive: Path, destination: Path, cancelled: Cancelled) -> None:
        expected = set(self.artifact.members)
        with zipfile.ZipFile(archive) as bundle:
            entries = bundle.infolist()
            names = [entry.filename for entry in entries]
            if len(names) != len(expected) or set(names) != expected:
                raise ToolRejected("vgmstream archive member names do not match pins")
            for entry in entries:
                if cancelled():
                    raise ToolCancelled("vgmstream extraction cancelled")
                name = entry.filename
                safe_name(name)
                if entry.is_dir() or name not in expected:
                    raise ToolRejected(
                        f"vgmstream archive member failed verification: {name}"
                    )
                target = destination / name
                with bundle.open(entry) as source, target.open("xb") as output:
                    self._copy_bounded(source, output, entry.file_size, cancelled)

    @staticmethod
    def _verify_archive(path: Path, artifact: ToolArtifact) -> None:
        info = checked_stat(path, directory=False)
        size, digest = hash_file(path)
        if size != artifact.size or info.st_size != size or digest != artifact.sha256:
            raise ToolRejected("vgmstream archive failed pinned verification")

    @staticmethod
    def _copy_bounded(
        source: IO[bytes], target: BinaryIO, limit: int, cancelled: Cancelled
    ) -> None:
        size = 0
        while True:
            if cancelled():
                raise ToolCancelled("vgmstream operation cancelled")
            chunk = source.read(min(1024 * 1024, limit + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                raise ToolRejected("vgmstream data exceeded its pinned size")
            target.write(chunk)

    def _install_path(self) -> Path:
        return self.root / "tools" / self.artifact.tool / self.artifact.version

    def _ensure_parent(self, path: Path) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        checked_stat(self.root, directory=True)
        path.mkdir(parents=True, exist_ok=True)
        checked_stat(path, directory=True)

    def _require_platform(self) -> None:
        if not _platform_supported():
            raise ToolUnavailable(
                "Wwise, FMOD/FSB, ISACT and SEAD decoding is available on Windows x64 only"
            )
