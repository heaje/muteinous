from __future__ import annotations

import hashlib
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit

import psutil  # type: ignore[import-untyped]
import pytest

from muteinous.infrastructure.inference.devices import (
    CPU,
    GPU,
    Automatic,
    DeviceUnavailable,
    resolve_engine,
)
from muteinous.infrastructure.inference.execution import run_process, stream_process
from muteinous.infrastructure.inference.manifest import (
    MODEL_MANIFESTS,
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
def test_device_resolution_never_falls_back_for_explicit_gpu() -> None:
    assert (
        resolve_engine(
            Automatic(),
            validated_gpu_devices=("gpu-0",),
            cpu_engine="cpu",
            gpu_engine="gpu",
        ).device_id
        == "gpu-0"
    )
    assert (
        resolve_engine(
            Automatic(), validated_gpu_devices=None, cpu_engine="cpu", gpu_engine="gpu"
        ).engine
        == "cpu"
    )
    assert (
        resolve_engine(
            CPU(), validated_gpu_devices=("gpu-0",), cpu_engine="cpu", gpu_engine="gpu"
        ).engine
        == "cpu"
    )
    with pytest.raises(DeviceUnavailable):
        resolve_engine(
            GPU("gpu-1"),
            validated_gpu_devices=("gpu-0",),
            cpu_engine="cpu",
            gpu_engine="gpu",
        )


@pytest.mark.portable
def test_real_manifest_has_unique_ids_valid_digests_and_all_roles() -> None:
    assert len({item.model_id for item in MODEL_MANIFESTS}) == len(MODEL_MANIFESTS)
    assert {item.role for item in MODEL_MANIFESTS} == {
        "recognizer-cpu",
        "recognizer-gpu",
        "aligner",
    }
    for manifest in MODEL_MANIFESTS:
        assert manifest.files
        for entry in manifest.files:
            assert entry.size > 0
            assert len(entry.sha256) == 64
            assert all(character in "0123456789abcdef" for character in entry.sha256)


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


@pytest.mark.portable
def test_stream_process_yields_bounded_blocks_without_losing_output(
    tmp_path: Path,
) -> None:
    expected = 2 * 1024 * 1024
    with stream_process(
        _python("import sys; sys.stdout.buffer.write(b'x' * (2 * 1024 * 1024))"),
        cwd=tmp_path,
        block_size=8191,
    ) as process:
        blocks = list(process.blocks())
    assert sum(map(len, blocks)) == expected
    assert all(0 < len(block) <= 8191 for block in blocks)
    assert process.outcome is not None and process.outcome.exit_code == 0


@pytest.mark.portable
def test_stream_process_early_close_stops_and_reaps_child(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    code = (
        "import os, sys, time; "
        f"open({str(pid_file)!r}, 'w').write(str(os.getpid())); "
        "sys.stdout.write('ready\\n'); sys.stdout.flush()\n"
        "while True: sys.stdout.write('x' * 4096); sys.stdout.flush()"
    )
    with stream_process(_python(code), cwd=tmp_path, block_size=64) as process:
        for block in process.blocks():
            assert block.startswith(b"ready")
            break
    assert process.outcome is not None and process.outcome.exit_code is not None
    pid = int(pid_file.read_text())
    assert not psutil.pid_exists(pid)


@pytest.mark.portable
def test_stream_process_cancellation_stops_silent_child(tmp_path: Path) -> None:
    started = time.monotonic()
    with stream_process(
        _python("import time; time.sleep(30)"),
        cwd=tmp_path,
        block_size=64,
        cancelled=lambda: time.monotonic() - started >= 0.15,
    ) as process:
        assert list(process.blocks()) == []
    assert process.outcome is not None and process.outcome.cancelled
    assert process.outcome.exit_code is not None


@pytest.mark.portable
def test_stream_process_timeout_stops_silent_child(tmp_path: Path) -> None:
    with stream_process(
        _python("import time; time.sleep(30)"),
        cwd=tmp_path,
        block_size=64,
        timeout=0.15,
    ) as process:
        assert list(process.blocks()) == []
    assert process.outcome is not None and process.outcome.timed_out
    assert process.outcome.exit_code is not None


@pytest.mark.portable
def test_stream_process_drains_and_bounds_stderr(tmp_path: Path) -> None:
    with stream_process(
        _python("import sys; sys.stderr.buffer.write(b'e' * (2 * 1024 * 1024))"),
        cwd=tmp_path,
        block_size=64,
        stderr_limit=128,
    ) as process:
        assert list(process.blocks()) == []
    assert process.outcome is not None
    assert process.outcome.exit_code == 0
    assert len(process.outcome.stderr) == 128
    assert process.outcome.stderr_truncated


@pytest.mark.portable
def test_stream_process_reports_nonzero_exit(tmp_path: Path) -> None:
    with stream_process(
        _python("raise SystemExit(7)"), cwd=tmp_path, block_size=64
    ) as process:
        assert list(process.blocks()) == []
    assert process.outcome is not None and process.outcome.exit_code == 7


@pytest.mark.portable
def test_stream_process_reports_launch_error(tmp_path: Path) -> None:
    with stream_process(
        [str(tmp_path / "missing-executable")], cwd=tmp_path, block_size=64
    ) as process:
        assert list(process.blocks()) == []
    assert process.outcome is not None
    assert process.outcome.exit_code is None
    assert process.outcome.launch_error
