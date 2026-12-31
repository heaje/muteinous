"""Consent-gated acquisition of the application's pinned inference artifacts."""

from __future__ import annotations

import http.client
import ssl
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from muteinous.infrastructure.downloads import InstallState
from muteinous.infrastructure.inference.manifest import (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
    ModelManifest,
)
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    DownloadCancelled,
    ModelRejected,
    ModelStore,
    ModelStoreError,
)
from muteinous.infrastructure.inference.models import DownloadApproval as ModelApproval
from muteinous.infrastructure.inference.phi4_mini import MANIFEST as PHI4_MINI
from muteinous.infrastructure.storage._filesystem import InsufficientSpace, StorageError
from muteinous.infrastructure.storage.space import (
    SpaceRequirement,
    is_out_of_space,
    preflight,
)
from muteinous.infrastructure.tools import ToolCancelled, ToolError, ToolRejected
from muteinous.infrastructure.tools.vgmstream_store import (
    DownloadApproval as ToolApproval,
)
from muteinous.infrastructure.tools.vgmstream_store import (
    DownloadRequest as ToolRequest,
)
from muteinous.infrastructure.tools.vgmstream_store import VgmstreamStore

REQUIRED_MODELS = (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
    PHI4_MINI,
)


class ItemKind(Enum):
    SPEECH_RECOGNIZER = "speech recognizer"
    WORD_ALIGNER = "word aligner"
    CONTEXT_JUDGE = "context judge"
    AUDIO_DECODER = "audio decoder"


class Outcome(Enum):
    INSTALLED = "installed"
    ALREADY_INSTALLED = "already installed"
    REFUSED = "refused"
    CANCELLED = "cancelled"
    BAD_DOWNLOAD = "bad download"
    DAMAGED_INSTALL = "damaged install"
    NOT_ENOUGH_SPACE = "not enough space"
    DOWNLOAD_FAILED = "download failed"
    STORAGE_FAILED = "storage failed"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class DownloadItem:
    key: str
    kind: ItemKind
    name: str
    version: str
    purpose: str
    source: str
    license: str
    notes: tuple[str, ...]
    download_bytes: int
    storage_bytes: int
    required: bool
    state: InstallState
    location: Path
    replaces: str | None
    manifest: ModelManifest | None = None


@dataclass(frozen=True, slots=True)
class DownloadProgress:
    item: DownloadItem
    item_done: int
    item_total: int
    done: int
    total: int


class Approval:
    """One-use consent to download and select the listed model artifacts (D145)."""

    def __init__(self, keys: frozenset[str]) -> None:
        self._keys: frozenset[str] | None = keys

    def take(self) -> frozenset[str]:
        keys = self._keys or frozenset()
        self._keys = None
        return keys


@dataclass(frozen=True, slots=True)
class Report:
    items: tuple[DownloadItem, ...]

    @property
    def missing(self) -> tuple[DownloadItem, ...]:
        return tuple(
            i
            for i in self.items
            if i.state
            in {InstallState.ABSENT, InstallState.UNSELECTED, InstallState.DAMAGED}
        )

    @property
    def download_bytes(self) -> int:
        return sum(i.download_bytes for i in self.missing)

    @property
    def storage_bytes(self) -> int:
        return sum(
            i.storage_bytes for i in self.items if i.state is InstallState.ABSENT
        )

    def approve(self, include_optional: bool = True) -> Approval:
        return Approval(
            frozenset(
                i.key
                for i in self.items
                if i.state in {InstallState.ABSENT, InstallState.UNSELECTED}
                and (i.required or include_optional)
            )
        )


@dataclass(frozen=True, slots=True)
class ItemResult:
    item: DownloadItem
    outcome: Outcome
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Result:
    items: tuple[ItemResult, ...]

    @property
    def ready(self) -> bool:
        return all(
            result.outcome in {Outcome.INSTALLED, Outcome.ALREADY_INSTALLED}
            for result in self.items
            if result.item.required
        )

    @property
    def outcome(self) -> Outcome:
        for result in self.items:
            if result.item.required and result.outcome not in {
                Outcome.INSTALLED,
                Outcome.ALREADY_INSTALLED,
            }:
                return result.outcome
        return (
            Outcome.INSTALLED
            if any(r.outcome is Outcome.INSTALLED for r in self.items)
            else Outcome.ALREADY_INSTALLED
        )


class DownloadService:
    def __init__(
        self,
        models: ModelStore,
        tools: VgmstreamStore,
        *,
        manifests: tuple[ModelManifest, ...] = REQUIRED_MODELS,
    ) -> None:
        self.models = models
        self.tools = tools
        self.manifests = manifests

    def report(self) -> Report:
        items: list[DownloadItem] = []
        selection_unreadable = self.models.selection_unreadable()
        purposes = {
            "recognizer-cpu": "Finds and transcribes speech",
            "aligner": "Times each recognized word",
            "context-judge": "Decides words whose meaning depends on context",
        }
        kinds = {
            "recognizer-cpu": ItemKind.SPEECH_RECOGNIZER,
            "aligner": ItemKind.WORD_ALIGNER,
            "context-judge": ItemKind.CONTEXT_JUDGE,
        }
        for manifest in self.manifests:
            request = self.models.request(manifest)
            state = self.models.state(manifest)
            selected = self.models.selected(manifest)
            location = (
                self.models.root / "active-models.json"
                if selection_unreadable
                else self.models.location(manifest)
            )
            items.append(
                DownloadItem(
                    request.artifact_key,
                    kinds[manifest.role],
                    manifest.model_id,
                    manifest.revision,
                    purposes[manifest.role],
                    f"https://huggingface.co/{manifest.upstream_repo}/tree/{manifest.revision}",
                    manifest.license_id,
                    tuple(
                        n for n in (manifest.attribution, manifest.license_note) if n
                    ),
                    request.total_bytes if state is InstallState.ABSENT else 0,
                    request.total_bytes,
                    True,
                    state,
                    location,
                    " ".join(selected) if selected else None,
                    manifest,
                )
            )
        tool_request: ToolRequest = self.tools.request()
        state = self.tools.state()
        items.append(
            DownloadItem(
                tool_request.artifact_key,
                ItemKind.AUDIO_DECODER,
                tool_request.tool,
                tool_request.version,
                tool_request.purpose,
                tool_request.source_url,
                tool_request.licenses,
                (tool_request.rights_note, tool_request.platform),
                tool_request.download_bytes if state is InstallState.ABSENT else 0,
                tool_request.unpacked_bytes,
                False,
                state,
                self.tools.location(),
                None,
            )
        )
        return Report(tuple(items))

    def download(
        self,
        approval: Approval | None,
        *,
        cancelled: Callable[[], bool] = lambda: False,
        progress: Callable[[DownloadProgress], None] | None = None,
    ) -> Result:
        keys = approval.take() if approval is not None else frozenset()
        items = self.report().items
        statuses: dict[str, ItemResult] = {}
        pending: list[DownloadItem] = []
        for item in items:
            if item.state is InstallState.READY:
                statuses[item.key] = ItemResult(item, Outcome.ALREADY_INSTALLED)
            elif item.state is InstallState.UNSUPPORTED:
                statuses[item.key] = ItemResult(item, Outcome.UNSUPPORTED)
            elif item.state is InstallState.DAMAGED:
                statuses[item.key] = ItemResult(
                    item, Outcome.DAMAGED_INSTALL, str(item.location)
                )
            elif item.key not in keys:
                statuses[item.key] = ItemResult(item, Outcome.REFUSED)
            else:
                pending.append(item)
        model_pending = [
            i
            for i in pending
            if i.manifest is not None and i.state is InstallState.ABSENT
        ]
        if model_pending:
            try:
                preflight(
                    tuple(
                        SpaceRequirement(
                            self.models.root / "models",
                            i.storage_bytes,
                            i.storage_bytes,
                        )
                        for i in model_pending
                    ),
                    root=self.models.root,
                )
            except InsufficientSpace as exc:
                for item in model_pending:
                    statuses[item.key] = ItemResult(
                        item, Outcome.NOT_ENOUGH_SPACE, str(exc)
                    )
                pending = [i for i in pending if i not in model_pending]
            except (StorageError, OSError) as exc:
                for item in model_pending:
                    statuses[item.key] = ItemResult(
                        item, Outcome.STORAGE_FAILED, str(exc)
                    )
                pending = [i for i in pending if i not in model_pending]
        total = sum(i.download_bytes for i in pending)
        earlier = 0
        for item in pending:
            if cancelled():
                for rest in pending[pending.index(item) :]:
                    statuses[rest.key] = ItemResult(rest, Outcome.CANCELLED)
                break
            if progress:
                progress(DownloadProgress(item, 0, item.download_bytes, earlier, total))
            try:
                if item.manifest is not None:
                    manifest = item.manifest
                    self.models.download(
                        manifest,
                        ModelApproval(item.key),
                        cancelled=cancelled,
                        progress=lambda done, part_total: (
                            progress(
                                DownloadProgress(
                                    item, done, part_total, earlier + done, total
                                )
                            )
                            if progress
                            else None
                        ),
                    )
                    self.models.activate(
                        manifest,
                        ActivationApproval(manifest.model_id, manifest.revision),
                    )
                else:
                    self.tools.download(
                        ToolApproval(item.key),
                        cancelled=cancelled,
                        progress=lambda done, part_total: (
                            progress(
                                DownloadProgress(
                                    item, done, part_total, earlier + done, total
                                )
                            )
                            if progress
                            else None
                        ),
                    )
                statuses[item.key] = ItemResult(item, Outcome.INSTALLED)
            except (
                ModelStoreError,
                ToolError,
                StorageError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                statuses[item.key] = ItemResult(item, _classify(exc, item), str(exc))
            earlier += item.download_bytes
        return Result(tuple(statuses[i.key] for i in items))


def _classify(exc: BaseException, item: DownloadItem) -> Outcome:
    if isinstance(exc, (DownloadCancelled, ToolCancelled)):
        return Outcome.CANCELLED
    if isinstance(exc, (ModelRejected, ToolRejected)):
        return (
            Outcome.DAMAGED_INSTALL
            if item.state is InstallState.UNSELECTED
            else Outcome.BAD_DOWNLOAD
        )
    current: BaseException | None = exc
    while current is not None:
        if isinstance(current, InsufficientSpace):
            return Outcome.NOT_ENOUGH_SPACE
        if isinstance(current, OSError) and is_out_of_space(current):
            return Outcome.NOT_ENOUGH_SPACE
        if isinstance(
            current,
            (
                urllib.error.URLError,
                http.client.HTTPException,
                ConnectionError,
                TimeoutError,
                ssl.SSLError,
            ),
        ):
            return Outcome.DOWNLOAD_FAILED
        current = current.__cause__
    return Outcome.STORAGE_FAILED
