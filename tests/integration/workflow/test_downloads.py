from __future__ import annotations

import errno
import hashlib
import http.client
import io
import shutil
import urllib.error
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.infrastructure.inference.manifest import (
    ModelFile,
    ModelManifest,
    ModelSettings,
)
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    DownloadCancelled,
    ModelStore,
)
from muteinous.infrastructure.inference.models import DownloadApproval as ModelApproval
from muteinous.infrastructure.storage._filesystem import InsufficientSpace
from muteinous.infrastructure.tools import ToolCancelled
from muteinous.infrastructure.tools.vgmstream_store import (
    ToolArtifact,
    VgmstreamStore,
)
from muteinous.workflow.downloads import (
    REQUIRED_MODELS,
    DownloadProgress,
    DownloadService,
    Outcome,
)


def _manifest(name: str, role: str) -> tuple[ModelManifest, bytes]:
    content = f"{name} model".encode()
    return (
        ModelManifest(
            name,
            role,  # type: ignore[arg-type]
            "test",
            f"example/{name}",
            "revision",
            (
                ModelFile(
                    f"{name}.bin",
                    f"{name}.bin",
                    len(content),
                    hashlib.sha256(content).hexdigest(),
                ),
            ),
            "MIT",
            ModelSettings("int8"),
        ),
        content,
    )


def _fixture(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    model_fault: str | None = None,
    tool_fault: str | None = None,
    manifest_count: int = 2,
) -> tuple[DownloadService, list[str], tuple[ModelManifest, ...], bytes]:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: True,
    )
    manifests_data = (
        _manifest("first", "recognizer-cpu"),
        _manifest("second", "aligner"),
    )[:manifest_count]
    manifests = tuple(pair[0] for pair in manifests_data)
    contents = {pair[0].model_id: pair[1] for pair in manifests_data}
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w") as archive:
        archive.writestr("decoder.exe", b"synthetic decoder")
        archive.writestr("COPYING", b"synthetic licence")
    archive_bytes = archive_buffer.getvalue()
    calls: list[str] = []

    def fail(which: str, fault: str | None) -> None:
        if fault == "url":
            raise urllib.error.URLError("offline")
        if fault == "http":
            raise http.client.IncompleteRead(b"partial")
        if fault == "space":
            raise OSError(errno.ENOSPC, "full")
        if fault == "cancel":
            raise DownloadCancelled("cancelled")
        if fault == "tool-cancel":
            raise ToolCancelled("cancelled")

    def model_fetch(
        url: str,
        output: BinaryIO,
        _cancelled: Callable[[], bool],
        progress: Callable[[int, int], None] | None,
    ) -> None:
        name = next(name for name in contents if f"/{name}.bin" in url)
        calls.append(f"model:{name}")
        if model_fault and (model_fault != "cancel" or name == "second"):
            fail("model", model_fault)
        data = contents[name]
        if model_fault == "wrong":
            data = b"X" * len(data)
        elif model_fault == "truncated":
            data = data[:-1]
        if progress:
            progress(len(data), len(data))
        output.write(data)

    artifact = ToolArtifact(
        "synthetic-audio",
        "test",
        "https://example.invalid/audio.zip",
        len(archive_bytes),
        hashlib.sha256(archive_bytes).hexdigest(),
        ("COPYING", "decoder.exe"),
        33,
        "decoder.exe",
        "MIT",
        "synthetic rights",
    )

    def tool_fetch(
        _url: str,
        output: BinaryIO,
        _cancelled: Callable[[], bool],
        progress: Callable[[int, int], None] | None,
    ) -> None:
        calls.append("tool")
        if tool_fault:
            fail("tool", tool_fault)
        data = archive_bytes
        if tool_fault == "wrong":
            data = b"X" * len(data)
        elif tool_fault == "truncated":
            data = data[:-1]
        if progress:
            progress(len(data), len(data))
        output.write(data)

    models = ModelStore(root / "models", fetch=model_fetch)
    tools = VgmstreamStore(root / "tools", artifact=artifact, fetch=tool_fetch)
    return (
        DownloadService(models, tools, manifests=manifests),
        calls,
        manifests,
        archive_bytes,
    )


def test_approved_install_reports_monotonic_overall_and_complete_item_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, calls, manifests, _ = _fixture(tmp_path, monkeypatch)
    events: list[DownloadProgress] = []
    result = service.download(service.report().approve(), progress=events.append)
    assert result.ready
    assert [item.outcome for item in result.items] == [Outcome.INSTALLED] * 3
    assert all(
        left.done <= right.done for left, right in zip(events, events[1:], strict=False)
    )
    assert events[-1].done == events[-1].total
    for item in result.items:
        item_events = [event for event in events if event.item.key == item.item.key]
        assert item_events[-1].item_done == item_events[-1].item_total
    fresh = ModelStore(service.models.root, fetch=lambda *_args: pytest.fail("fetch"))
    assert all(
        fresh.resolve_active(manifest).files[0].is_file() for manifest in manifests
    )
    assert calls == ["model:first", "model:second", "tool"]


def test_refusal_reports_all_missing_items_without_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, calls, _, _ = _fixture(tmp_path, monkeypatch)
    report = service.report()
    result = service.download(None)
    assert [item.outcome for item in result.items] == [
        Outcome.REFUSED for _ in report.missing
    ]
    assert not calls


def test_approval_is_single_use_even_after_install_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, calls, manifests, _ = _fixture(tmp_path, monkeypatch, manifest_count=1)
    approval = service.report().approve(include_optional=False)
    assert service.download(approval).items[0].outcome is Outcome.INSTALLED
    shutil.rmtree(service.models.location(manifests[0]))
    assert service.download(approval).items[0].outcome is Outcome.REFUSED
    assert calls == ["model:first"]


def test_default_report_lists_three_required_models_and_optional_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: True,
    )
    report = DownloadService(
        ModelStore(tmp_path / "models"), VgmstreamStore(tmp_path / "tools")
    ).report()
    assert [item.name for item in report.items] == [
        *(manifest.model_id for manifest in REQUIRED_MODELS),
        "vgmstream",
    ]
    assert [item.required for item in report.items] == [True, True, True, False]


@pytest.mark.parametrize("installed", [False, True])
def test_unreadable_selection_damages_installed_and_missing_models_without_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, installed: bool
) -> None:
    service, calls, manifests, _ = _fixture(tmp_path, monkeypatch)
    if installed:
        manifest = manifests[0]
        service.models.download(
            manifest, ModelApproval(service.models.request(manifest).artifact_key)
        )
        service.models.activate(
            manifest, ActivationApproval(manifest.model_id, manifest.revision)
        )
    calls.clear()
    selection_file = service.models.root / "active-models.json"
    selection_file.write_text("{ malformed", encoding="utf-8")

    report = service.report()
    model_items = report.items[: len(manifests)]
    assert all(item.state.value == "damaged" for item in model_items)
    assert all(item.location == selection_file for item in model_items)
    before = selection_file.read_bytes()
    result = service.download(report.approve(include_optional=False))
    assert [item.outcome for item in result.items[: len(manifests)]] == [
        Outcome.DAMAGED_INSTALL
    ] * len(manifests)
    assert all(
        item.detail == str(selection_file) for item in result.items[: len(manifests)]
    )
    assert not calls
    assert selection_file.read_bytes() == before


def test_cancel_keeps_finished_item_and_removes_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, calls, manifests, _ = _fixture(tmp_path, monkeypatch, model_fault="cancel")
    result = service.download(
        service.report().approve(), cancelled=lambda: "model:second" in calls
    )
    assert [item.outcome for item in result.items] == [
        Outcome.INSTALLED,
        Outcome.CANCELLED,
        Outcome.CANCELLED,
    ]
    assert (
        ModelStore(service.models.root).resolve_active(manifests[0]).files[0].is_file()
    )
    assert calls == ["model:first", "model:second"]
    assert not list(service.models.root.rglob(".model-stage-*"))
    assert not list(service.tools.root.rglob(".vgmstream-stage-*"))


@pytest.mark.parametrize("fault", ["wrong", "truncated"])
@pytest.mark.parametrize("target", ["model", "tool"])
def test_bad_bytes_are_rejected_without_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str, target: str
) -> None:
    service, _calls, manifests, _ = _fixture(
        tmp_path,
        monkeypatch,
        model_fault=fault if target == "model" else None,
        tool_fault=fault if target == "tool" else None,
        manifest_count=1,
    )
    result = service.download(service.report().approve())
    item = result.items[0 if target == "model" else -1]
    assert item.outcome is Outcome.BAD_DOWNLOAD
    if target == "model":
        assert not service.models.location(manifests[0]).exists()
    else:
        assert not service.tools.location().exists()


@pytest.mark.parametrize("fault", ["url", "http"])
@pytest.mark.parametrize("target", ["model", "tool"])
def test_transport_errors_are_distinct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str, target: str
) -> None:
    service, _calls, _manifests, _ = _fixture(
        tmp_path,
        monkeypatch,
        model_fault=fault if target == "model" else None,
        tool_fault=fault if target == "tool" else None,
        manifest_count=1,
    )
    result = service.download(service.report().approve())
    item = result.items[0 if target == "model" else -1]
    assert item.outcome is Outcome.DOWNLOAD_FAILED


def test_aggregate_space_failure_does_not_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, calls, _manifests, _ = _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: type("Usage", (), {"free": 0})(),
    )
    result = service.download(service.report().approve(include_optional=False))
    assert [item.outcome for item in result.items[:2]] == [
        Outcome.NOT_ENOUGH_SPACE,
        Outcome.NOT_ENOUGH_SPACE,
    ]
    assert not calls


@pytest.mark.parametrize("target", ["model-write", "tool-preflight"])
def test_store_level_space_failures_are_not_enough_space(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    service, _calls, _manifests, _ = _fixture(tmp_path, monkeypatch, manifest_count=1)
    if target == "model-write":
        service.models._fetch = lambda *_args: (_ for _ in ()).throw(
            OSError(errno.ENOSPC, "full")
        )
    else:
        monkeypatch.setattr(
            "muteinous.infrastructure.tools.vgmstream_store.preflight",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(InsufficientSpace("full")),
        )
    result = service.download(service.report().approve())
    selected = result.items[0 if target == "model-write" else -1]
    assert selected.outcome is Outcome.NOT_ENOUGH_SPACE


def test_offline_reuse_damaged_install_and_unselected_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, calls, manifests, _ = _fixture(tmp_path, monkeypatch, manifest_count=1)
    first = service.download(service.report().approve(include_optional=False))
    assert first.ready
    fresh, fresh_calls, _, _ = _fixture(tmp_path, monkeypatch, manifest_count=1)
    fresh.models._fetch = lambda *_args: pytest.fail("fetch")
    assert (
        fresh.download(fresh.report().approve(include_optional=False)).items[0].outcome
        is Outcome.ALREADY_INSTALLED
    )
    assert not fresh_calls
    assert calls == ["model:first"]

    other, _ = _manifest("other", "recognizer-cpu")
    other_data = b"other model"

    def fetch_other(
        _url: str,
        output: BinaryIO,
        _cancelled: Callable[[], bool],
        _progress: Callable[[int, int], None] | None,
    ) -> None:
        output.write(other_data)

    service.models._fetch = fetch_other
    service.models.download(
        other, ModelApproval(service.models.request(other).artifact_key)
    )
    service.models.activate(other, ActivationApproval(other.model_id, other.revision))
    assert service.models.state(manifests[0]).value == "unselected"
    service.models._fetch = lambda *_args: pytest.fail("fetch")
    calls.clear()
    assert (
        service.download(service.report().approve(include_optional=False))
        .items[0]
        .outcome
        is Outcome.INSTALLED
    )
    assert not calls

    location = service.models.location(manifests[0])
    (location / "first.bin").write_bytes(b"x")
    result = service.download(service.report().approve(include_optional=False))
    assert result.items[0].outcome is Outcome.DAMAGED_INSTALL
    assert location.exists()
    assert not calls


@pytest.mark.parametrize("omit", [False, True])
def test_optional_tool_failure_or_omission_does_not_block_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, omit: bool
) -> None:
    service, _calls, _manifests, _ = _fixture(
        tmp_path, monkeypatch, tool_fault="url" if not omit else None, manifest_count=1
    )
    report = service.report()
    result = service.download(report.approve(include_optional=not omit))
    assert result.ready
    assert result.items[0].outcome is Outcome.INSTALLED
    assert result.items[-1].outcome is (
        Outcome.REFUSED if omit else Outcome.DOWNLOAD_FAILED
    )
