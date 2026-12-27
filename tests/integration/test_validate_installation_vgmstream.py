import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.tools import ToolUnavailable
from scripts import validate_installation
from tests.integration.plugins.video_games.scanning.test_speech import (
    FakeAligner,
    FakeRecognizer,
    _pipeline,
)
from tests.support.audio_banks import fmod_container, fsb5, marker
from tests.support.wwise import stand_in_provider


def _managed_layout(root: Path) -> None:
    executable = root / "tools" / "vgmstream" / "r2168" / "vgmstream-cli.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"")


def test_missing_decoder_fails_before_output_creation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: True,
    )
    output = tmp_path / "output"
    args = argparse.Namespace(
        tools_root=tmp_path / "missing-tools",
        root=tmp_path / "not-needed-root",
        out=output,
    )

    with pytest.raises(
        ToolUnavailable, match="Expected tools/vgmstream/r2168/vgmstream-cli.exe"
    ):
        validate_installation._run(args)

    assert not output.exists()


def test_run_scans_and_speech_analyzes_vgmstream_backed_bank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.tools.vgmstream_store._platform_supported",
        lambda: True,
    )
    root = tmp_path / "installation"
    root.mkdir()
    bank = fmod_container([fsb5(marker(["01000200"]), count=1)])
    (root / "voice.bank").write_bytes(bank)
    tools_root = tmp_path / "tool-root"
    _managed_layout(tools_root)
    output = tmp_path / "output"

    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
    plan = SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature)
    monkeypatch.setattr(
        validate_installation,
        "managed_decoder",
        lambda _resolve: stand_in_provider(),
    )
    monkeypatch.setattr(
        validate_installation,
        "discover_installations",
        lambda: SimpleNamespace(candidates=(), issues=(), truncated=False),
    )
    monkeypatch.setattr(validate_installation, "select_folder", lambda _root: None)
    monkeypatch.setattr(validate_installation, "ModelStore", lambda _root: object())
    monkeypatch.setattr(
        validate_installation, "plan_speech_analysis", lambda _store: plan
    )
    monkeypatch.setattr(
        validate_installation,
        "build_speech_pipeline",
        lambda _plan, _store, *, threads: pipeline,
    )
    args = argparse.Namespace(
        tools_root=tools_root,
        root=root,
        out=output,
        label="",
        threads=1,
        workers=1,
        scan_only=False,
        models_root=tmp_path / "models",
    )

    assert validate_installation._run(args) == 0

    summary = json.loads((output / "summary.json").read_text())
    assert summary["scan"]["segment_count_by_format"]["fmod"] == 1
    assert summary["speech"]["assessment_counts_by_kind"]["speech-recognized"] == 1
    assert "fmod:voice.bank::0/1" in (output / "occurrences.jsonl").read_text()
