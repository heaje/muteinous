from __future__ import annotations

import hashlib
import logging
import sys
import time
import urllib.request
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit

import pytest

from muteinous.infrastructure.inference.execution import run_process
from muteinous.infrastructure.inference.identities import (
    parakeet_identity,
    wav2vec2_identity,
)
from muteinous.infrastructure.inference.manifest import (
    MODEL_MANIFESTS,
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
    ModelFile,
    ModelManifest,
    ModelSettings,
)
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    DownloadApproval,
    DownloadCancelled,
    ModelStore,
    ModelStoreError,
    SetupBlocker,
)


def _manifest(
    contents: tuple[tuple[str, bytes], ...] = (("weights.bin", b"model weights"),),
    *,
    model_id: str = "test-model",
    revision: str = "revision-one",
    role: str = "recognizer-cpu",
) -> tuple[ModelManifest, dict[str, bytes]]:
    data = dict(contents)
    files = tuple(
        ModelFile(name, name, len(content), hashlib.sha256(content).hexdigest())
        for name, content in data.items()
    )
    return (
        ModelManifest(
            model_id=model_id,
            role=role,  # type: ignore[arg-type]
            engine="test-engine",
            upstream_repo="example/test-model",
            revision=revision,
            files=files,
            license_id="MIT",
            settings=ModelSettings(precision="int8"),
        ),
        data,
    )


Fetch = Callable[
    [str, BinaryIO, Callable[[], bool], Callable[[int, int], None] | None], None
]


def _fetcher(data: dict[str, bytes]) -> Fetch:
    def fetch(
        url: str,
        output: BinaryIO,
        cancelled: Callable[[], bool],
        progress: Callable[[int, int], None] | None,
    ) -> None:
        name = urlsplit(url).path.rsplit("/", 1)[-1]
        content = data[name]
        output.write(content)
        if progress is not None:
            progress(len(content), len(content))

    return fetch


@pytest.mark.portable
def test_download_approval_is_bound_and_install_resolves_offline(
    tmp_path: Path,
) -> None:
    manifest, contents = _manifest(
        (("encoder.bin", b"encoder"), ("tokens.txt", b"tokens"))
    )
    calls: list[str] = []

    def fetch(
        url: str,
        output: BinaryIO,
        cancelled: Callable[[], bool],
        progress: Callable[[int, int], None] | None,
    ) -> None:
        calls.append(url)
        _fetcher(contents)(url, output, cancelled, progress)

    store = ModelStore(tmp_path / "models-root", fetch)
    request = store.request(manifest)
    assert request.files == ("encoder.bin", "tokens.txt")
    assert request.total_bytes == sum(map(len, contents.values()))
    assert request.source_host == "huggingface.co"
    assert request.license_id == "MIT"

    with pytest.raises(ModelStoreError):
        store.download(manifest, DownloadApproval("wrong"))
    installed = store.download(manifest, DownloadApproval(request.artifact_key))
    store.activate(manifest, ActivationApproval(manifest.model_id, manifest.revision))
    before_resolve = list(calls)
    resolved = store.resolve_active(manifest)

    assert resolved.directory == installed
    assert tuple(path.read_bytes() for path in resolved.files) == tuple(
        contents[name] for name in contents
    )
    assert calls == before_resolve


@pytest.mark.portable
def test_digest_mismatch_cleans_stage_and_preserves_previous_active(
    tmp_path: Path,
) -> None:
    original, original_data = _manifest()
    invalid, bad_data = _manifest(
        (("weights.bin", b"wrong bytes"),), revision="revision-two"
    )

    def fetch(
        url: str,
        output: BinaryIO,
        cancelled: Callable[[], bool],
        progress: Callable[[int, int], None] | None,
    ) -> None:
        _fetcher(bad_data if "revision-two" in url else original_data)(
            url, output, cancelled, progress
        )

    store = ModelStore(tmp_path / "root", fetch)
    store.download(original, DownloadApproval(store.request(original).artifact_key))
    store.activate(original, ActivationApproval(original.model_id, original.revision))

    # Keep the expected size consistent while retaining an incorrect digest.
    bad_file = replace(invalid.files[0], sha256="0" * 64)
    invalid = replace(invalid, files=(bad_file,))

    with pytest.raises(ModelStoreError):
        store.download(invalid, DownloadApproval(store.request(invalid).artifact_key))
    assert store.resolve_active(original).files[0].read_bytes() == b"model weights"
    assert not (
        tmp_path / "root" / "models" / invalid.model_id / invalid.revision
    ).exists()
    assert not list(
        (tmp_path / "root" / "models" / invalid.model_id).glob(".model-stage-*")
    )


@pytest.mark.portable
def test_size_mismatch_is_rejected_without_publishing(tmp_path: Path) -> None:
    manifest, data = _manifest()
    manifest = replace(manifest, files=(replace(manifest.files[0], size=99),))
    store = ModelStore(tmp_path / "root", _fetcher(data))

    with pytest.raises(ModelStoreError):
        store.download(manifest, DownloadApproval(store.request(manifest).artifact_key))
    assert not (
        tmp_path / "root" / "models" / manifest.model_id / manifest.revision
    ).exists()


@pytest.mark.portable
def test_oversized_default_download_stops_early_and_cleans_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, _ = _manifest()
    chunk = b"x" * (1024 * 1024)
    manifest = replace(
        manifest, files=(replace(manifest.files[0], size=len(chunk) + 1),)
    )

    class Response:
        headers: dict[str, str] = {}
        reads = 0

        def __enter__(self) -> Response:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def geturl(self) -> str:
            return "https://example.test/model"

        def read(self, _size: int) -> bytes:
            self.reads += 1
            return chunk if self.reads <= 20 else b""

    response = Response()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *_args, **_kwargs: response)
    store = ModelStore(tmp_path / "root")

    with pytest.raises(ModelStoreError, match="exceeded its pinned size"):
        store.download(manifest, DownloadApproval(store.request(manifest).artifact_key))

    model_dir = tmp_path / "root" / "models" / manifest.model_id
    assert response.reads == 2
    assert not (model_dir / manifest.revision).exists()
    assert not list(model_dir.glob(".model-stage-*"))


@pytest.mark.portable
def test_cached_verification_requires_invalidation_for_content_changes(
    tmp_path: Path,
) -> None:
    manifest, data = _manifest()
    store = ModelStore(tmp_path / "root", _fetcher(data))
    store.download(manifest, DownloadApproval(store.request(manifest).artifact_key))

    with pytest.raises(SetupBlocker):
        store.resolve_active(manifest)
    store.activate(manifest, ActivationApproval(manifest.model_id, manifest.revision))
    resolved = store.resolve_active(manifest)
    resolved.files[0].write_bytes(b"corrupt bytes")

    # Same-size content changes are not re-hashed while this store has a
    # positive verification cached.
    assert store.resolve_active(manifest).files[0].read_bytes() == b"corrupt bytes"
    store.invalidate_verification(manifest.model_id, manifest.revision)
    with pytest.raises(SetupBlocker):
        store.resolve_active(manifest)

    resolved.files[0].write_bytes(data["weights.bin"])
    store.resolve_active(manifest)
    resolved.files[0].unlink()
    with pytest.raises(SetupBlocker):
        store.resolve_active(manifest)


@pytest.mark.portable
def test_download_cancellation_publishes_nothing_and_cleans_stage(
    tmp_path: Path,
) -> None:
    manifest, data = _manifest()

    def cancel_fetch(
        url: str,
        output: BinaryIO,
        cancelled: Callable[[], bool],
        progress: Callable[[int, int], None] | None,
    ) -> None:
        output.write(data["weights.bin"][:3])
        raise DownloadCancelled("stopped")

    store = ModelStore(tmp_path / "root", cancel_fetch)
    with pytest.raises(DownloadCancelled):
        store.download(manifest, DownloadApproval(store.request(manifest).artifact_key))
    assert not (
        tmp_path / "root" / "models" / manifest.model_id / manifest.revision
    ).exists()
    assert not list(
        (tmp_path / "root" / "models" / manifest.model_id).glob(".model-stage-*")
    )


@pytest.mark.portable
@pytest.mark.parametrize("failure", ["cancelled", "store-error"])
def test_failed_download_keeps_original_error_when_stage_removal_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: str,
) -> None:
    manifest, _ = _manifest()
    error = (
        DownloadCancelled("stopped")
        if failure == "cancelled"
        else ModelStoreError("fetch failed")
    )

    def fetch(
        _url: str,
        _output: BinaryIO,
        _cancelled: Callable[[], bool],
        _progress: Callable[[int, int], None] | None,
    ) -> None:
        raise error

    def fail_rmtree(_path: Path) -> None:
        raise OSError("removal failed")

    store = ModelStore(tmp_path / "root", fetch)
    monkeypatch.setattr(
        "muteinous.infrastructure.inference.models.shutil.rmtree",
        fail_rmtree,
    )

    with caplog.at_level(logging.WARNING), pytest.raises(type(error)) as raised:
        store.download(manifest, DownloadApproval(store.request(manifest).artifact_key))

    model_dir = tmp_path / "root" / "models" / manifest.model_id
    assert raised.value is error
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert not (model_dir / manifest.revision).exists()
    assert list(model_dir.glob(".model-stage-*"))


@pytest.mark.portable
def test_real_manifest_has_unique_ids_valid_digests_and_cpu_roles() -> None:
    assert len({item.model_id for item in MODEL_MANIFESTS}) == len(MODEL_MANIFESTS)
    assert {item.role for item in MODEL_MANIFESTS} == {
        "recognizer-cpu",
        "aligner",
    }
    for manifest in MODEL_MANIFESTS:
        assert manifest.files
        for entry in manifest.files:
            assert entry.size > 0
            assert len(entry.sha256) == 64
            assert all(character in "0123456789abcdef" for character in entry.sha256)


def test_pinned_identities_report_each_artifact_precision() -> None:
    # D46: the wav2vec2 pin is an FP32 file; the Parakeet pin is int8.
    assert wav2vec2_identity(WAV2VEC2_BASE_960H_ONNX)["precision"] == "fp32"
    assert parakeet_identity(PARAKEET_TDT_0_6B_V2_INT8)["precision"] == "int8"


def _python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


@pytest.mark.portable
def test_execution_returns_exit_and_bounds_both_streams(tmp_path: Path) -> None:
    normal = run_process(_python("print('ok')"), cwd=tmp_path, output_limit=64)
    assert normal.exit_code == 0
    assert normal.stdout.rstrip(b"\r\n") == b"ok"
    assert not normal.cancelled and not normal.timed_out

    truncated = run_process(
        _python("import sys; sys.stdout.write('x'*1000); sys.stderr.write('y'*1000)"),
        cwd=tmp_path,
        output_limit=32,
    )
    assert len(truncated.stdout) == 32
    assert len(truncated.stderr) == 32
    assert truncated.stdout_truncated and truncated.stderr_truncated


@pytest.mark.portable
def test_execution_cancellation_waits_for_process_to_stop(tmp_path: Path) -> None:
    started = time.monotonic()
    outcome = run_process(
        _python("import time; time.sleep(30)"),
        cwd=tmp_path,
        cancelled=lambda: time.monotonic() - started >= 0.15,
    )
    assert outcome.cancelled
    assert not outcome.timed_out
    assert outcome.exit_code is not None
    assert time.monotonic() - started < 5


@pytest.mark.portable
def test_execution_timeout_is_distinct_from_cancellation(tmp_path: Path) -> None:
    outcome = run_process(
        _python("import time; time.sleep(30)"), cwd=tmp_path, timeout=0.15
    )
    assert outcome.timed_out
    assert not outcome.cancelled
    assert outcome.exit_code is not None
