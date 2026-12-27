"""Maintainer-run scan-only persistence verification.

The caller asserts that the destination filesystem supports atomic directory
rename, replacement, and exclusive leases when ``atomic_rename_supported=True``.
Synthetic mode exercises that assertion with disposable data only.
The scan timeout is deliberately generous for real installations; synthetic
scans finish as soon as their queue becomes idle.

``staging_skeletons_removed`` is a per-phase cleanup count, not evidence of abandonment:
cleanup removes every inactive staging directory, including leftovers from
normal publication. Only scenario F kills a child inside ``store.stage()`` and
checks that child's specific stage token in the cleanup report, demonstrating
abandoned-stage reclamation and lease release on process death.
``decoded_count`` counts assets with reader opens that ended up in the successful
scan mappings and had no asset or contained-sound failures. Failed files and
containers with failed sounds are re-attempted on every scan. Real mode accepts
an optional ``--tools-root`` for an already-installed vgmstream decoder.
Scratch cleanup ignores Windows removal errors so a blocked cleanup cannot mask
the original verification failure.
On Windows, a terminated process's byte-range lock may be released after a
short delay. Immediate cleanup may conservatively retain its stage, so scenario
F retries cleanup; only a stage still retained after 10 seconds fails.
A real run with no successfully scanned supported audio fails
``nonempty_scan`` (exit 2) because it cannot demonstrate reuse.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any, cast

from muteinous.core.scan import ScanResult
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.storage.bundles import ResultStore
from muteinous.infrastructure.tools import ToolUnavailable
from muteinous.infrastructure.tools.vgmstream import managed_decoder
from muteinous.infrastructure.tools.vgmstream_store import VgmstreamStore
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.supported import (
    AUDIO_FORMATS,
    audio_formats,
)
from muteinous.plugins.video_games.scanning.job import validate_scan_plan
from muteinous.plugins.video_games.scanning.persistence import InstallationPersistence

_SOURCE = "scan-persistence-verification"
_REPO = Path(__file__).resolve().parents[1]
_SCAN_TIMEOUT_SECONDS = 24 * 60 * 60


class ContractFailure(RuntimeError):
    """A real-mode scan contract failed; expose only fixed check identifiers."""

    def __init__(self, check_names: tuple[str, ...]) -> None:
        self.check_names = check_names
        super().__init__(
            "Real scan persistence contract failed: " + ", ".join(check_names)
        )


def write_ast(path: Path, left: int = -123) -> None:
    body = (
        b"BLCK"
        + struct.pack(">I", 4)
        + bytes(24)
        + struct.pack(">hhhh", left, 32767, -32768, 42)
    )
    native = (
        struct.pack(">4sI4H5I", b"STRM", len(body), 1, 16, 2, 0, 8000, 2, 0, 2, 4)
        + bytes(4)
        + b"\x7f"
        + bytes(23)
        + body
    )
    path.write_bytes(native)


def write_wav(path: Path) -> None:
    fmt = struct.pack("<HHIIHH", 1, 1, 8000, 8000, 1, 8)
    payload = b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt
    payload += b"data" + struct.pack("<I", 2) + b"\x01\x02"
    path.write_bytes(b"RIFF" + struct.pack("<I", len(payload)) + payload)


def _original(_provider: str, _source: str, root: Path) -> str | None:
    return None if root.is_dir() else "Original directory unavailable"


def _queue() -> JobQueue:
    return JobQueue(
        lambda plan: (
            validate_scan_plan(plan, _original)
            if plan.backend == "installation-scan"
            else "Unknown scan backend"
        )
    )


def _digest(scan: ScanResult) -> str:
    value = {
        "segments": sorted(segment.id for segment in scan.segments),
        "audio": {
            key: {
                "encoding": item.native_encoding,
                "pcm": [
                    item.pcm.rate,
                    item.pcm.channels,
                    item.pcm.representation,
                    item.pcm.frames,
                    item.pcm.channel_mask,
                ],
                "loop": item.loop,
            }
            for key, item in sorted(scan.audio.items())
        },
        "dependencies": {
            key: sorted(str(asset) for asset in assets)
            for key, assets in sorted(scan.dependencies.items())
        },
        "fingerprints": {
            str(asset): str(fingerprint)
            for asset, fingerprint in sorted(scan.fingerprints.items())
        },
        "failures": sorted(failure.kind.value for failure in scan.failures.values()),
        "enumeration_failures": sorted(
            failure.kind.value for failure in scan.enumeration_failures.values()
        ),
    }
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _counts(scan: ScanResult) -> dict[str, int]:
    return dict(
        sorted(Counter(item.kind.value for item in scan.failures.values()).items())
    )


def _perform(data: dict[str, Any]) -> dict[str, Any]:
    root, store_path = Path(data["root"]), Path(data["store"])
    opens: Counter[str] = Counter()
    opened_assets: set[str] = set()
    formats = (
        AUDIO_FORMATS
        if not data.get("tools_root")
        else audio_formats(
            managed_decoder(VgmstreamStore(Path(data["tools_root"])).resolve)
        )
    )

    def on_read(fmt_id: str, asset: SourceAssetId) -> None:
        opens[fmt_id] += 1
        opened_assets.add(str(asset))

    queue = _queue()
    started = time.perf_counter()
    try:
        store = ResultStore(store_path, atomic_rename_supported=True)
        installation = InstallationPersistence(
            store,
            queue,
            provider="video-games",
            source_id=data.get("source_id", _SOURCE),
            root=root,
            check_original=_original,
            formats=formats,
        )
        cleanup = store.cleanup_abandoned()
        previous = installation.persistence.load_scan(installation.configuration)
        if data["phase"] == "C":
            reuse = False
        else:
            reuse = data["phase"] != "A"
        job = installation.start_scan(reuse=reuse, on_read=on_read)
        if not queue.drain(_SCAN_TIMEOUT_SECONDS):
            raise RuntimeError("Scan job timed out")
        snapshot = queue.snapshot(job)
        if snapshot.state != JobState.COMPLETED:
            raise RuntimeError(f"Scan job did not complete: {snapshot.state}")
        result = installation.publish_scan(job)
        progress = snapshot.progress.overall_count
        response: dict[str, Any] = {
            "phase": data["phase"],
            "digest": _digest(result),
            "content_id": result.content_id,
            "candidate_count": 0 if progress is None else progress.completed,
            "success_count": len(result.audio),
            "failure_counts": _counts(result),
            "complete": result.complete,
            "reader_open_attempts_by_format": dict(sorted(opens.items())),
            # A failed sound makes its whole container ineligible for reuse.
            "decoded_count": sum(
                asset in result.fingerprints
                and asset not in result.failures
                and not any(
                    str(failure).startswith(f"{asset}::") for failure in result.failures
                )
                for asset in opened_assets
            ),
            "fingerprints": {
                str(asset): str(fingerprint)
                for asset, fingerprint in result.fingerprints.items()
            },
            "assets": sorted(result.audio),
            "previous_digest": None if previous is None else _digest(previous),
            "staging_skeletons_removed": len(cleanup.removed),
            "staging_retained": len(cleanup.retained),
            "wall_seconds": time.perf_counter() - started,
        }
        return response
    finally:
        queue.close()


def _child(data_path: Path) -> int:
    data = json.loads(data_path.read_text(encoding="utf-8"))
    if data["phase"] == "abandon":
        store = ResultStore(Path(data["store"]), atomic_rename_supported=True)
        with store.stage("abandoned-verification") as area:
            (area.path / "payload.bin").write_bytes(b"synthetic staged content")
            signal = Path(data["signal"])
            temporary_signal = signal.with_suffix(".tmp")
            temporary_signal.write_text(area.path.parent.name, encoding="utf-8")
            os.replace(temporary_signal, signal)
            while True:
                time.sleep(60)
    result = _perform(data)
    Path(data["result"]).write_text(json.dumps(result), encoding="utf-8")
    return 0


def _invoke(
    phase: str, root: Path, store: Path, work: Path, **extra: Any
) -> dict[str, Any]:
    store.mkdir(parents=True, exist_ok=True)
    result_path = work / f"{phase}.json"
    data_path = work / f"{phase}-input.json"
    data = {
        "phase": phase,
        "root": str(root),
        "store": str(store),
        "result": str(result_path),
        **extra,
    }
    data_path.write_text(json.dumps(data), encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "_child", str(data_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"Verification child failed ({phase})")
    return cast(dict[str, Any], json.loads(result_path.read_text(encoding="utf-8")))


def _abandon(store: Path, work: Path) -> tuple[bool, bool, float, int]:
    signal = work / "abandon-ready"
    input_path = work / "abandon-input.json"
    input_path.write_text(
        json.dumps({"phase": "abandon", "store": str(store), "signal": str(signal)}),
        encoding="utf-8",
    )
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "_child", str(input_path)]
    )
    try:
        deadline = time.monotonic() + 20
        while not signal.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not signal.exists():
            raise RuntimeError("Abandoned-stage child did not signal readiness")
        stage_token = signal.read_text(encoding="utf-8")
        live_report = ResultStore(
            store, atomic_rename_supported=True
        ).cleanup_abandoned()
        live_stage_retained = stage_token not in live_report.removed and any(
            token == stage_token for token, _reason in live_report.retained
        )
        if not live_stage_retained:
            raise RuntimeError(
                "Cleanup reclaimed or failed to retain the live child's stage"
            )
    finally:
        process.kill()
        process.wait(timeout=20)
    waited_at = time.monotonic()
    deadline = waited_at + 10
    attempts = 0
    while True:
        attempts += 1
        report = ResultStore(store, atomic_rename_supported=True).cleanup_abandoned()
        if stage_token in report.removed:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(0.02, remaining))
    child_stage_reclaimed = stage_token in report.removed
    if not child_stage_reclaimed:
        reason = next(
            (reason for token, reason in report.retained if token == stage_token),
            "stage not reported",
        )
        raise RuntimeError(
            "Cleanup did not reclaim the killed child's stage token "
            f"after 10 seconds ({reason})"
        )
    return (
        live_stage_retained,
        child_stage_reclaimed,
        round(time.monotonic() - waited_at, 3),
        attempts,
    )


def _summary(phases: dict[str, Any], *, synthetic: bool) -> dict[str, Any]:
    checks: dict[str, Any] = {
        "nonempty_scan": (
            phases["A"]["candidate_count"] > 0 and phases["A"]["success_count"] > 0
        ),
        "restart_digest_equal": phases["A"]["digest"] == phases["B"]["digest"],
        "restart_reuse_decoded_zero": phases["B"]["decoded_count"] == 0,
        "independent_digest_equal": phases["A"]["digest"] == phases["C"]["digest"],
    }
    if not synthetic:
        checks["restart_namespace_equal"] = (
            phases["A"]["content_id"] == phases["B"]["content_id"]
        )
    else:
        checks.update(
            {
                "changed_count": phases["D"]["changed_count"],
                "added_count": phases["E"]["added_count"],
                "removed_absent": phases["E"]["removed_absent"],
                "live_stage_retained": phases["F"]["live_stage_retained"],
                "child_stage_reclaimed": phases["F"]["child_stage_reclaimed"],
            }
        )
    summary: dict[str, Any] = {
        "mode": "synthetic" if synthetic else "real",
        "phases": {
            key: {
                name: phases[key][name]
                for name in (
                    "candidate_count",
                    "success_count",
                    "failure_counts",
                    "complete",
                    "reader_open_attempts_by_format",
                    "decoded_count",
                    "staging_skeletons_removed",
                    "staging_retained",
                    "wall_seconds",
                    "lease_release_seconds",
                    "cleanup_attempts",
                    "live_stage_retained",
                    "child_stage_reclaimed",
                )
                if name in phases[key]
            }
            | (
                {"digest": phases[key]["digest"]}
                if synthetic and "digest" in phases[key]
                else {}
            )
            for key in ("A", "B", "C", "D", "E", "F")
            if key in phases
        },
        "checks": checks,
    }
    return summary


def run_synthetic(work: Path) -> dict[str, Any]:
    work = work.resolve()
    if work.exists() and any(work.iterdir()):
        raise ValueError("--work must be absent or empty")
    work.mkdir(parents=True, exist_ok=True)
    root, store = work / "original", work / "store"
    root.mkdir()
    store.mkdir()
    write_ast(root / "one.ast")
    write_ast(root / "two.ast", 42)
    write_wav(root / "one.wav")
    (root / "broken.wav").write_bytes(b"RIFF")
    a = _invoke("A", root, store, work)
    b = _invoke("B", root, store, work)
    c = _invoke("C", root, work / "independent-store", work)
    if a["content_id"] != b["content_id"] or a["digest"] != b["digest"]:
        raise RuntimeError("Restart did not restore the published scan")
    if b["decoded_count"] != 0:
        raise RuntimeError("Unchanged restart decoded assets")
    if c["digest"] != a["digest"]:
        raise RuntimeError("Independent scan differs from the published scan")

    changed_file = root / "one.ast"
    before = changed_file.stat()
    write_ast(changed_file, 777)
    os.utime(changed_file, ns=(before.st_atime_ns, before.st_mtime_ns))
    d = _invoke("D", root, store, work)
    d["changed_count"] = d["decoded_count"]
    if d["changed_count"] != 1 or d["fingerprints"].get("one.ast") == a[
        "fingerprints"
    ].get("one.ast"):
        raise RuntimeError("Changed same-size, same-mtime content was not re-decoded")

    (root / "two.ast").unlink()
    write_ast(root / "added.ast", 91)
    e = _invoke("E", root, store, work)
    e["added_count"] = e["decoded_count"]
    e["removed_absent"] = "ast:two.ast" not in e["assets"]
    if e["added_count"] != 1 or not e["removed_absent"]:
        raise RuntimeError("Added/removed asset verification failed")

    (
        live_stage_retained,
        child_stage_reclaimed,
        lease_release_seconds,
        cleanup_attempts,
    ) = _abandon(store, work)
    restarted = _invoke("B", root, store, work)
    if (
        restarted["previous_digest"] != e["digest"]
        or restarted["digest"] != e["digest"]
    ):
        raise RuntimeError("Abandoned stage cleanup disturbed published scan")
    phases: dict[str, Any] = {"A": a, "B": b, "C": c, "D": d, "E": e}
    phases["F"] = {
        "live_stage_retained": live_stage_retained,
        "child_stage_reclaimed": child_stage_reclaimed,
        "lease_release_seconds": lease_release_seconds,
        "cleanup_attempts": cleanup_attempts,
    }
    summary = _summary(phases, synthetic=True)
    if not all(summary["checks"].values()):
        raise RuntimeError("Synthetic scan persistence contract failed")
    return summary


def _outside(path: Path, boundary: Path) -> bool:
    try:
        path.relative_to(boundary)
    except ValueError:
        return True
    return False


def _validate_real(
    root_path: Path, store_path: Path, out_path: Path
) -> tuple[Path, Path, Path]:
    if not root_path.is_dir():
        raise ValueError("--root must be an existing directory")
    root, store, out = root_path.resolve(), store_path.resolve(), out_path.resolve()
    for candidate, name in ((store, "--store"), (out, "--out")):
        if not _outside(candidate, root):
            raise ValueError(f"{name} must resolve outside --root")
        if not _outside(candidate, _REPO):
            raise ValueError(f"{name} must resolve outside the repository root")
    if store.exists() and any(store.iterdir()):
        raise ValueError("--store must be absent or empty")
    return root, store, out


def run_real(
    root_path: Path,
    store_path: Path,
    out_path: Path,
    label: str,
    tools_root: Path | None = None,
) -> dict[str, Any]:
    root, store, out = _validate_real(root_path, store_path, out_path)
    if tools_root is not None:
        VgmstreamStore(tools_root).resolve()
    store.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out, ignore_cleanup_errors=True) as temporary:
        scratch = Path(temporary)
        tools_extra = (
            {} if tools_root is None else {"tools_root": str(tools_root.resolve())}
        )
        a = _invoke("A", root, store, scratch, source_id=label, **tools_extra)
        b = _invoke("B", root, store, scratch, source_id=label, **tools_extra)
        c = _invoke(
            "C",
            root,
            scratch / "independent-store",
            scratch,
            source_id=label,
            **tools_extra,
        )
    phases = {"A": a, "B": b, "C": c}
    summary = _summary(phases, synthetic=False)
    required_checks = (
        "restart_digest_equal",
        "restart_reuse_decoded_zero",
        "independent_digest_equal",
        "restart_namespace_equal",
        "nonempty_scan",
    )
    failed_checks = tuple(
        name for name in required_checks if summary["checks"][name] is not True
    )
    if failed_checks:
        raise ContractFailure(failed_checks)
    (out / "summary.json").write_text(
        json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    synthetic = subparsers.add_parser("synthetic")
    synthetic.add_argument("--work", required=True, type=Path)
    real = subparsers.add_parser("real")
    real.add_argument("--root", required=True, type=Path)
    real.add_argument("--store", required=True, type=Path)
    real.add_argument("--out", required=True, type=Path)
    real.add_argument("--label", required=True)
    real.add_argument("--tools-root", type=Path)
    child = subparsers.add_parser("_child")
    child.add_argument("data", type=Path)
    args = parser.parse_args(argv)
    if args.command == "_child":
        return _child(args.data)
    summary = (
        run_synthetic(args.work)
        if args.command == "synthetic"
        else run_real(args.root, args.store, args.out, args.label, args.tools_root)
    )
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ContractFailure as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2)
    except ToolUnavailable:
        print(
            "Decoder unavailable. Expected tools/vgmstream/r2168/vgmstream-cli.exe "
            "under --tools-root; this script never downloads it.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    except (OSError, ValueError, RuntimeError, StorageError) as error:
        print(type(error).__name__, file=sys.stderr)
        raise SystemExit(2)
