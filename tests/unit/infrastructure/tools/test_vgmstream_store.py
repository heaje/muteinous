from __future__ import annotations

import hashlib
import http.client
import io
import logging
import zipfile
from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.infrastructure.tools import ToolCancelled, ToolUnavailable
from muteinous.infrastructure.tools.vgmstream_store import (
    Cancelled,
    DownloadApproval,
    Progress,
    ToolArtifact,
    VgmstreamStore,
)


def _fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contents: dict[str, bytes]
) -> tuple[VgmstreamStore, list[str]]:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: True,
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        for name, content in contents.items():
            bundle.writestr(name, content)
    zipped = archive.getvalue()
    members = tuple(contents)
    artifact = ToolArtifact(
        "vgmstream",
        "test",
        "https://example.invalid/tool.zip",
        len(zipped),
        hashlib.sha256(zipped).hexdigest(),
        members,
        sum(map(len, contents.values())),
        next(iter(contents)),
        "test license",
        "test rights",
    )
    calls = []

    def fetch(
        url: str, output: BinaryIO, cancelled: Cancelled, progress: Progress | None
    ) -> None:
        calls.append(url)
        output.write(zipped)

    return VgmstreamStore(tmp_path, artifact=artifact, fetch=fetch), calls


def _fail_rmtree(_path: Path) -> None:
    raise OSError("removal failed")


def test_requires_matching_approval_without_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, calls = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    assert store.request().purpose == "Read Wwise, FMOD/FSB, ISACT and SEAD audio"
    with pytest.raises(ToolUnavailable):
        store.download(DownloadApproval("wrong"))
    assert calls == []


def test_request_preserves_licence_and_rights_details(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    request = store.request()
    assert request.licenses == "test license"
    assert request.rights_note == "test rights"


@pytest.mark.parametrize("bad_archive", ["extra", "missing"])
def test_rejects_wrong_archive_inventory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_archive: str
) -> None:
    contents = {"tool.exe": b"tool", "COPYING": b"license"}
    store, _ = _fixture(tmp_path, monkeypatch, contents)
    replacement = io.BytesIO()
    with zipfile.ZipFile(replacement, "w") as bundle:
        pairs = contents.items() if bad_archive == "extra" else (("tool.exe", b"tool"),)
        for name, value in pairs:
            bundle.writestr(name, value)
        if bad_archive == "extra":
            bundle.writestr("other", b"x")
    data = replacement.getvalue()
    store.artifact = ToolArtifact(
        store.artifact.tool,
        store.artifact.version,
        store.artifact.url,
        len(data),
        hashlib.sha256(data).hexdigest(),
        store.artifact.members,
        store.artifact.unpacked_size,
        "tool.exe",
        "L",
        "R",
    )

    def fetch(
        url: str, output: BinaryIO, cancelled: Cancelled, progress: Progress | None
    ) -> None:
        output.write(data)

    store._fetch = fetch
    with pytest.raises(ToolUnavailable):
        store.download(DownloadApproval(store.request().artifact_key))
    assert not store._install_path().exists()


def test_wrong_archive_hash_rejected_before_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    store.artifact = ToolArtifact(
        store.artifact.tool,
        store.artifact.version,
        store.artifact.url,
        store.artifact.size,
        "0" * 64,
        store.artifact.members,
        store.artifact.unpacked_size,
        "tool.exe",
        "L",
        "R",
    )
    with pytest.raises(ToolUnavailable):
        store.download(DownloadApproval(store.request().artifact_key))
    assert not store._install_path().exists()


def test_oversize_download_is_stopped_before_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})

    def fetch(
        url: str, output: BinaryIO, cancelled: Cancelled, progress: Progress | None
    ) -> None:
        output.write(b"x" * (store.artifact.size + 1))

    store._fetch = fetch
    with pytest.raises(ToolUnavailable):
        store.download(DownloadApproval(store.request().artifact_key))
    assert not store._install_path().exists()


def test_http_transfer_error_is_unavailable_and_progress_uses_artifact_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    reported: list[tuple[int, int]] = []

    def fetch(
        url: str, output: BinaryIO, cancelled: Cancelled, progress: Progress | None
    ) -> None:
        if progress is not None:
            progress(2, 0)
        raise http.client.IncompleteRead(b"x", 3)

    store._fetch = fetch
    with pytest.raises(ToolUnavailable):
        store.download(
            DownloadApproval(store.request().artifact_key),
            progress=lambda received, total: reported.append((received, total)),
        )
    assert reported == [(2, store.artifact.size)]
    assert not store._install_path().exists()


def test_successful_install_resolves_executable_without_rechecking_contents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, calls = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    executable = store.download(DownloadApproval(store.request().artifact_key))
    assert executable.read_bytes() == b"tool"
    assert store.resolve() == executable
    assert len(calls) == 1
    executable.write_bytes(b"evil")
    (executable.parent / "extra").write_bytes(b"extra")
    assert store.resolve() == executable


def test_successful_install_keeps_result_when_stage_removal_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store.shutil.rmtree",
        _fail_rmtree,
    )

    with caplog.at_level(logging.WARNING):
        executable = store.download(DownloadApproval(store.request().artifact_key))

    assert executable.is_file()
    assert executable.read_bytes() == b"tool"
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert list(store._install_path().parent.glob(".vgmstream-stage-*"))


@pytest.mark.parametrize("failure", ["cancelled", "unavailable"])
def test_failed_install_keeps_original_error_when_stage_removal_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: str,
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    error = (
        ToolCancelled("cancelled")
        if failure == "cancelled"
        else ToolUnavailable("fetch failed")
    )

    def fail_fetch(*_args: object) -> None:
        raise error

    store._fetch = fail_fetch
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store.shutil.rmtree",
        _fail_rmtree,
    )

    with caplog.at_level(logging.WARNING), pytest.raises(type(error)) as raised:
        store.download(DownloadApproval(store.request().artifact_key))

    assert raised.value is error
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert not store._install_path().exists()
    assert list(store._install_path().parent.glob(".vgmstream-stage-*"))


def test_download_and_resolve_require_installed_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    target = store._install_path()
    target.mkdir(parents=True)
    with pytest.raises(ToolUnavailable):
        store.download(DownloadApproval(store.request().artifact_key))
    with pytest.raises(ToolUnavailable):
        store.resolve()


def test_archive_without_executable_is_not_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"other.dll": b"library"})
    store.artifact = ToolArtifact(
        store.artifact.tool,
        store.artifact.version,
        store.artifact.url,
        store.artifact.size,
        store.artifact.sha256,
        store.artifact.members,
        store.artifact.unpacked_size,
        "tool.exe",
        store.artifact.licenses,
        store.artifact.rights_note,
    )
    with pytest.raises(ToolUnavailable):
        store.download(DownloadApproval(store.request().artifact_key))
    assert not store._install_path().exists()


def test_cancel_leaves_no_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _ = _fixture(tmp_path, monkeypatch, {"tool.exe": b"tool"})
    with pytest.raises(ToolCancelled):
        store.download(
            DownloadApproval(store.request().artifact_key), cancelled=lambda: True
        )
    assert not store._install_path().exists()


def test_unsupported_platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, _ = _fixture(tmp_path / "store", monkeypatch, {"tool.exe": b"tool"})
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: False,
    )
    with pytest.raises(ToolUnavailable, match="Windows x64 only"):
        store.resolve()
