from __future__ import annotations

import hashlib
import io
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.cli import download as download_cli
from muteinous.infrastructure.inference.manifest import (
    ModelFile,
    ModelManifest,
    ModelSettings,
)
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.tools.vgmstream_store import ToolArtifact, VgmstreamStore
from muteinous.workflow.downloads import DownloadService


def test_lists_plan_without_approval_or_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: False,
    )
    result = download_cli.main(["--app-root", str(tmp_path)])
    output = capsys.readouterr().out
    assert result == 1
    assert "Download plan:" in output
    assert "Nothing was downloaded." in output
    assert "parakeet-tdt-0.6b-v2-int8" in output


def test_approve_installs_synthetic_models_and_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: True,
    )
    content = b"cli model"
    manifest = ModelManifest(
        "cli-model",
        "recognizer-cpu",
        "test",
        "example/cli",
        "revision",
        (
            ModelFile(
                "model.bin",
                "model.bin",
                len(content),
                hashlib.sha256(content).hexdigest(),
            ),
        ),
        "MIT",
        ModelSettings("int8"),
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("decoder.exe", b"decoder")
    archive_bytes = archive.getvalue()

    def model_fetch(
        _url: str,
        output: BinaryIO,
        _cancelled: Callable[[], bool],
        _progress: Callable[[int, int], None] | None,
    ) -> None:
        output.write(content)

    artifact = ToolArtifact(
        "decoder",
        "test",
        "https://example.invalid/tool.zip",
        len(archive_bytes),
        hashlib.sha256(archive_bytes).hexdigest(),
        ("decoder.exe",),
        7,
        "decoder.exe",
        "MIT",
        "test rights",
    )

    def tool_fetch(
        _url: str,
        output: BinaryIO,
        _cancelled: Callable[[], bool],
        _progress: Callable[[int, int], None] | None,
    ) -> None:
        output.write(archive_bytes)

    models = ModelStore(tmp_path, fetch=model_fetch)
    tools = VgmstreamStore(tmp_path, artifact=artifact, fetch=tool_fetch)
    service = DownloadService(models, tools, manifests=(manifest,))
    monkeypatch.setattr(download_cli, "ModelStore", lambda _root: models)
    monkeypatch.setattr(download_cli, "VgmstreamStore", lambda _root: tools)
    monkeypatch.setattr(download_cli, "DownloadService", lambda *_args: service)
    result = download_cli.main(["--app-root", str(tmp_path), "--approve"])
    assert result == 0
    assert models.resolve_active(manifest).files[0].read_bytes() == content
    assert tools.resolve().is_file()
    assert "installed" in capsys.readouterr().out
