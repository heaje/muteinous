"""Consent-gated acquisition and offline verification of vgmstream."""

from __future__ import annotations

import hashlib
import http.client
import os
import platform
import shutil
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, BinaryIO, cast

from muteinous.infrastructure.storage._filesystem import (
    StorageError,
    checked_stat,
    safe_name,
)
from muteinous.infrastructure.storage.space import SpaceRequirement, preflight

from . import ToolCancelled, ToolUnavailable

Cancelled = Callable[[], bool]
Progress = Callable[[int, int], None]
Fetcher = Callable[[str, BinaryIO, Cancelled, Progress | None], None]

_URL = (
    "https://github.com/vgmstream/vgmstream/releases/download/r2168/vgmstream-win64.zip"
)
_ARCHIVE_SIZE = 4574355
_ARCHIVE_SHA256 = "692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229"
_MEMBERS = (
    (
        "avcodec-vgmstream-63.dll",
        2501632,
        "047342e36b7f50c9d64e72a9b4b1b18df86e2fc32d6095a189ca361699df166f",
    ),
    (
        "avformat-vgmstream-63.dll",
        1515520,
        "6011518f5614582f14fc412fbf2d5192317b0586bcb8adfe1995320cb7227a0b",
    ),
    (
        "avutil-vgmstream-61.dll",
        2006016,
        "216ccd7ed4dbe224219420eff7d05f62adf1e94105eeaf3b2b6df8a63085caa0",
    ),
    (
        "COPYING",
        1314,
        "fcc26d35c4c4365e31f21734f846e4ee362ff0b57ba696085605a7b4768d8763",
    ),
    (
        "libcelt-0061.dll",
        110628,
        "542254723d9100f91cbf18e41c4aff80287c22a9859e9e545c413d984df440ad",
    ),
    (
        "libcelt-0110.dll",
        105132,
        "bfcc51d865bb3b6a2793381bf535f23ec423feb722b46333fa8556ccdcafa61a",
    ),
    (
        "libmpg123-0.dll",
        429481,
        "018e6833088b3fc7d9a97c3f45abb5f9f947f7c46de4f17fddf423f430fa70fa",
    ),
    (
        "libspeex-1.dll",
        129630,
        "04dbc85fcec6c54671535bf39937a70f2dd040a81ad670a0b84de6ca17b39bff",
    ),
    (
        "libvorbis.dll",
        287232,
        "5f330a20b19b3c70dc43eedcc95891e65940fca04a77155c573efcdd4c2ca665",
    ),
    (
        "README.md",
        5010,
        "1357f0d7f92461a094177e4686a90f42d64a05bec9ca0abb12bc08c181a1b7b8",
    ),
    (
        "swresample-vgmstream-7.dll",
        726528,
        "6de31a1b0caf676a6ebffceb9f540232db312773e97108cd93967e8a280da96e",
    ),
    (
        "USAGE.md",
        47901,
        "29ea201b4d9f709e33e89ea52b8331794f1bc86a79426870d343ce65138ae368",
    ),
    (
        "vgmstream-cli.exe",
        3135488,
        "10fb0691538d3133f0115a071f89775fc99f32210b7e5991cfc3c2869247e4b2",
    ),
)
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
    members: tuple[tuple[str, int, str], ...]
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
    request = urllib.request.Request(url, headers={"User-Agent": "muteinous"})
    with urllib.request.urlopen(request, timeout=60) as response:
        if urllib.parse.urlsplit(response.geturl()).scheme.lower() != "https":
            raise ToolUnavailable("vgmstream download redirected to a non-HTTPS URL")
        received = 0
        while True:
            if cancelled():
                raise ToolCancelled("vgmstream download cancelled")
            chunk = response.read(1024 * 1024)
            if not chunk:
                return
            received += len(chunk)
            output.write(chunk)
            if progress is not None:
                progress(received, 0)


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
        self._verified: dict[Path, tuple[tuple[str, int, int], ...]] = {}
        self._lock = threading.RLock()

    def request(self) -> DownloadRequest:
        artifact = self.artifact
        identity = [
            artifact.tool,
            artifact.version,
            artifact.url,
            f"{artifact.size}:{artifact.sha256}",
            *(f"{name}:{size}:{digest}" for name, size, digest in artifact.members),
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
            sum(size for _, size, _ in artifact.members),
            "Windows x64",
            key,
        )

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
                    return self._verified_executable(destination)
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
                            cast(BinaryIO, _BoundedOutput(output, self.artifact.size)),
                            cancelled,
                            report_progress,
                        )
                    if cancelled():
                        raise ToolCancelled("vgmstream download cancelled")
                    self._verify_file(
                        archive,
                        (archive.name, self.artifact.size, self.artifact.sha256),
                    )
                    extracted = stage / "verified"
                    extracted.mkdir()
                    self._extract(archive, extracted, cancelled)
                    archive.unlink()
                    if destination.exists():
                        raise ToolUnavailable(
                            "vgmstream install appeared during publication"
                        )
                    os.replace(extracted, destination)
                    self._verified.clear()
                    return destination / self.artifact.executable
                finally:
                    if stage.exists():
                        shutil.rmtree(stage)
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

    def import_existing(
        self, directory: Path, *, cancelled: Cancelled = lambda: False
    ) -> Path:
        self._require_platform()
        destination = self._install_path()
        with self._lock:
            try:
                self._ensure_parent(destination.parent)
                if destination.exists():
                    return self._verified_executable(destination)
                preflight(
                    (
                        SpaceRequirement(
                            destination.parent,
                            self.request().unpacked_bytes,
                            self.request().unpacked_bytes,
                        ),
                    ),
                    root=self.root,
                )
                stage = Path(
                    tempfile.mkdtemp(prefix=".vgmstream-stage-", dir=destination.parent)
                )
                try:
                    for name, size, digest in self.artifact.members:
                        if cancelled():
                            raise ToolCancelled("vgmstream import cancelled")
                        source = directory / name
                        info = checked_stat(source, directory=False)
                        if info.st_size != size:
                            raise ToolUnavailable(
                                f"vgmstream member failed verification: {name}"
                            )
                        target = stage / name
                        with source.open("rb") as src, target.open("xb") as dst:
                            self._copy_bounded(src, dst, size, cancelled)
                        self._verify_file(target, (name, size, digest))
                    if destination.exists():
                        raise ToolUnavailable(
                            "vgmstream install appeared during publication"
                        )
                    os.replace(stage, destination)
                    stage = Path()
                    self._verified.clear()
                    return destination / self.artifact.executable
                finally:
                    if stage != Path() and stage.exists():
                        shutil.rmtree(stage)
            except ToolCancelled:
                raise
            except (OSError, StorageError, ValueError) as exc:
                if isinstance(exc, ToolUnavailable):
                    raise
                raise ToolUnavailable(
                    f"Could not import verified vgmstream: {exc}"
                ) from exc

    def resolve(self) -> Path:
        self._require_platform()
        destination = self._install_path()
        with self._lock:
            if not destination.exists():
                raise ToolUnavailable(
                    f"vgmstream {self.artifact.version} is not installed; it can be downloaded after approval"
                )
            return self._verified_executable(destination)

    def _verified_executable(self, destination: Path) -> Path:
        try:
            self._check_inventory(destination)
            inventory = self._inventory_signature(destination)
            if self._verified.get(destination) != inventory:
                for member in self.artifact.members:
                    self._verify_file(destination / member[0], member)
                self._verified[destination] = inventory
            return destination / self.artifact.executable
        except (OSError, StorageError, ValueError) as exc:
            raise ToolUnavailable(
                f"Installed vgmstream failed verification in {destination}"
            ) from exc

    def _check_inventory(self, directory: Path) -> None:
        checked_stat(directory, directory=True)
        expected = {name for name, _, _ in self.artifact.members}
        actual = {item.name for item in directory.iterdir()}
        if actual != expected or len(actual) != len(self.artifact.members):
            raise ToolUnavailable(
                f"Installed vgmstream inventory failed verification in {directory}"
            )
        for name, size, _ in self.artifact.members:
            info = checked_stat(directory / name, directory=False)
            if info.st_size != size:
                raise ToolUnavailable(
                    f"Installed vgmstream size failed verification in {directory}"
                )

    def _inventory_signature(self, directory: Path) -> tuple[tuple[str, int, int], ...]:
        signature = []
        for name, _, _ in self.artifact.members:
            info = checked_stat(directory / name, directory=False)
            signature.append((name, info.st_size, info.st_mtime_ns))
        return tuple(signature)

    def _extract(self, archive: Path, destination: Path, cancelled: Cancelled) -> None:
        expected = {
            name: (size, digest) for name, size, digest in self.artifact.members
        }
        with zipfile.ZipFile(archive) as bundle:
            entries = bundle.infolist()
            names = [entry.filename for entry in entries]
            if len(names) != len(expected) or set(names) != set(expected):
                raise ToolUnavailable(
                    "vgmstream archive member names do not match pins"
                )
            for entry in entries:
                if cancelled():
                    raise ToolCancelled("vgmstream extraction cancelled")
                name = entry.filename
                safe_name(name)
                if entry.is_dir() or entry.file_size != expected[name][0]:
                    raise ToolUnavailable(
                        f"vgmstream archive member failed verification: {name}"
                    )
                target = destination / name
                with bundle.open(entry) as source, target.open("xb") as output:
                    self._copy_bounded(source, output, expected[name][0], cancelled)
                self._verify_file(target, (name, *expected[name]))

    @staticmethod
    def _copy_bounded(
        source: IO[bytes], target: BinaryIO, limit: int, cancelled: Cancelled
    ) -> None:
        size = 0
        digest = hashlib.sha256()
        while True:
            if cancelled():
                raise ToolCancelled("vgmstream operation cancelled")
            chunk = source.read(min(1024 * 1024, limit + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                raise ToolUnavailable("vgmstream data exceeded its pinned size")
            target.write(chunk)
            digest.update(chunk)

    @staticmethod
    def _verify_file(path: Path, member: tuple[str, int, str]) -> None:
        _, expected_size, expected_hash = member
        info = checked_stat(path, directory=False)
        hasher = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > expected_size:
                    raise ToolUnavailable(
                        f"vgmstream file exceeded pinned size: {path.name}"
                    )
                hasher.update(chunk)
        if (
            size != expected_size
            or hasher.hexdigest() != expected_hash
            or info.st_size != size
        ):
            raise ToolUnavailable(f"vgmstream file failed verification: {path.name}")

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


class _BoundedOutput:
    def __init__(self, output: BinaryIO, limit: int) -> None:
        self._output = output
        self._limit = limit
        self._written = 0

    def write(self, data: bytes) -> int:
        if self._written + len(data) > self._limit:
            raise ToolUnavailable("vgmstream download exceeded its pinned size")
        written = self._output.write(data)
        self._written += written
        return written
