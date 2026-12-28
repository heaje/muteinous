"""End-to-end checks for the maintainer scan persistence harness."""

import json
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from muteinous.infrastructure.sources import fingerprints
from muteinous.infrastructure.tools import ToolUnavailable
from muteinous.plugins.video_games.scanning import job as scan_job
from scripts import verify_scan_persistence
from scripts.verify_scan_persistence import (
    _perform,
    _validate_real,
    run_real,
    run_synthetic,
    write_ast,
    write_wav,
)
from tests.support.audio_banks import fmod_container, fsb5, marker
from tests.support.scanning import write_wav as write_scan_wav
from tests.support.vpk import build_vpk
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank

pytestmark = pytest.mark.portable


def test_synthetic_harness_exercises_restart_change_and_cleanup(tmp_path: Path) -> None:
    report = run_synthetic(tmp_path / "trial")
    checks = report["checks"]
    assert checks["restart_reuse_decoded_zero"]
    assert checks["changed_count"] == 1
    assert checks["added_count"] == 1
    assert checks["removed_absent"]
    assert checks["independent_digest_equal"]
    assert checks["nonempty_scan"]
    assert checks["live_stage_retained"]
    assert checks["child_stage_reclaimed"]


def test_reuse_decode_count_excludes_source_open_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, store = tmp_path / "original", tmp_path / "store"
    root.mkdir()
    store.mkdir()
    first, second = root / "first.ast", root / "second.ast"
    write_ast(first)
    write_ast(second, 42)
    _perform({"root": str(root), "store": str(store), "phase": "A"})
    write_ast(first, 777)
    write_ast(second, 888)
    open_stable_source = fingerprints.open_stable_source

    def fail_first(path: Path) -> Any:
        if path == first:
            raise OSError("synthetic source-open failure")
        return open_stable_source(path)

    monkeypatch.setattr(scan_job, "open_stable_source", fail_first)
    outcome = _perform({"root": str(root), "store": str(store), "phase": "B"})
    assert outcome["decoded_count"] >= 0
    assert outcome["decoded_count"] == outcome["success_count"] == 1


def test_empty_real_root_refuses_without_summary(tmp_path: Path) -> None:
    root = tmp_path / "empty-original"
    root.mkdir()
    output = tmp_path / "out"
    with pytest.raises(RuntimeError, match="nonempty_scan"):
        run_real(root, tmp_path / "store", output, "opaque-test-label")
    assert not (output / "summary.json").exists()


def test_real_paths_reject_root_repository_and_nonempty_store(tmp_path: Path) -> None:
    root = tmp_path / "original"
    root.mkdir()
    inside = root / "store"
    with pytest.raises(ValueError, match="outside --root"):
        _validate_real(root, inside, tmp_path / "out")
    with pytest.raises(ValueError, match="repository root"):
        _validate_real(
            root, tmp_path / "store", Path(__file__).resolve().parents[5] / "out"
        )
    store = tmp_path / "nonempty"
    store.mkdir()
    (store / "sentinel").write_text("synthetic", encoding="utf-8")
    with pytest.raises(ValueError, match="absent or empty"):
        _validate_real(root, store, tmp_path / "out")


def test_real_summary_contains_aggregates_only(tmp_path: Path) -> None:
    root = tmp_path / "synthetic-original"
    root.mkdir()
    write_ast(root / "asset.ast")
    write_wav(root / "asset.wav")
    (root / "malformed.wav").write_bytes(b"RIFF")
    before = _tree_snapshot(root)
    summary: dict[str, Any] = run_real(
        root, tmp_path / "store", tmp_path / "out", "opaque-test-label"
    )
    assert _tree_snapshot(root) == before
    encoded = json.dumps(summary)
    assert str(root) not in encoded
    assert re.search(r"[A-Za-z]:[\\/]", encoded) is None
    assert "asset.ast" not in encoded
    assert "asset.wav" not in encoded
    assert summary["checks"]["nonempty_scan"]
    assert summary["checks"]["restart_namespace_equal"]
    assert all("digest" not in phase for phase in summary["phases"].values())
    assert (tmp_path / "out" / "summary.json").is_file()


def _tree_snapshot(root: Path) -> tuple[tuple[str, int, int], ...]:
    return tuple(
        sorted(
            (
                path.relative_to(root).as_posix(),
                path.stat().st_size,
                path.stat().st_mtime_ns,
            )
            for path in root.rglob("*")
        )
    )


def _decoder(monkeypatch: pytest.MonkeyPatch, tools_root: Path) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: True,
    )
    executable = tools_root / "tools" / "vgmstream" / "r2168" / "vgmstream-cli.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"")
    monkeypatch.setattr(
        verify_scan_persistence,
        "managed_decoder",
        lambda _resolve: stand_in_provider(),
    )


def test_every_scan_reader_path_is_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_scan_wav(tmp_path / "voice.wav")
    (root / "plain.wav").write_bytes(wav)
    (root / "voice.bank").write_bytes(fmod_container([fsb5(marker(["01000200"]))]))
    with zipfile.ZipFile(root / "banks.zip", "w") as archive:
        archive.writestr("voice.fsb", fsb5(marker(["0100"])))
        archive.writestr("voice.bnk", build_bank([(17, build_wem())]))
    directory, chunk = build_vpk("voice.wav", wav, chunked=True)
    (root / "pak01_dir.vpk").write_bytes(directory)
    assert chunk is not None
    (root / "pak01_000.vpk").write_bytes(chunk)

    tools_root = tmp_path / "tools-root"
    _decoder(monkeypatch, tools_root)
    store = tmp_path / "store"
    store.mkdir()
    phase_a = verify_scan_persistence._perform(
        {
            "phase": "A",
            "root": str(root),
            "store": str(store),
            "tools_root": str(tools_root),
        }
    )
    assert phase_a["reader_open_attempts_by_format"] == {
        "fmod": 1,
        "vpk": 1,
        "wav": 1,
        "zip": 2,
    }

    phase_b = verify_scan_persistence._perform(
        {
            "phase": "B",
            "root": str(root),
            "store": str(store),
            "tools_root": str(tools_root),
        }
    )
    assert phase_b["reader_open_attempts_by_format"] == {}
    assert phase_b["decoded_count"] == 0

    (root / "voice.bank").write_bytes(fmod_container([fsb5(marker(["03000400"]))]))
    phase_d = verify_scan_persistence._perform(
        {
            "phase": "D",
            "root": str(root),
            "store": str(store),
            "tools_root": str(tools_root),
        }
    )
    assert phase_d["reader_open_attempts_by_format"] == {"fmod": 1}
    assert phase_d["decoded_count"] == 1


def test_real_mode_counts_container_with_failed_sound_as_reread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.bank").write_bytes(
        fmod_container([fsb5(marker(["01000200", "fail"]), count=2)])
    )
    (root / "good.bank").write_bytes(fmod_container([fsb5(marker(["03000400"]))]))
    tools_root = tmp_path / "tools-root"
    _decoder(monkeypatch, tools_root)

    def invoke(
        phase: str, root: Path, store: Path, work: Path, **extra: object
    ) -> dict[str, Any]:
        store.mkdir(parents=True, exist_ok=True)
        return verify_scan_persistence._perform(
            {"phase": phase, "root": str(root), "store": str(store), **extra}
        )

    monkeypatch.setattr(verify_scan_persistence, "_invoke", invoke)
    summary = verify_scan_persistence.run_real(
        root,
        tmp_path / "store",
        tmp_path / "out",
        "opaque-test-label",
        tools_root,
    )
    assert summary["checks"]["restart_reuse_decoded_zero"]
    assert summary["checks"]["nonempty_scan"]
    assert summary["phases"]["B"]["reader_open_attempts_by_format"] == {"fmod": 1}
    assert summary["phases"]["B"]["decoded_count"] == 0
    serialized = json.dumps(summary)
    assert "voice.bank" not in serialized
    assert str(root) not in serialized


def test_real_mode_missing_decoder_creates_no_output_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: True,
    )
    root = tmp_path / "install"
    root.mkdir()
    store = tmp_path / "store"
    out = tmp_path / "out"
    with pytest.raises(ToolUnavailable):
        verify_scan_persistence.run_real(
            root, store, out, "opaque-test-label", tmp_path / "missing-tools"
        )
    assert not store.exists()
    assert not out.exists()
