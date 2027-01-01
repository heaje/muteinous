"""Coordinator contracts for direct SEAD HCA bank preparation."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import cast

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import ConfirmationKind, InstallationState
from muteinous.plugins.video_games.formats.audio.sead_copies import SeadTarget
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    BlockedLine,
    LineBlock,
    PreparedInstall,
    PrepareRefusal,
    WarningKind,
)
from muteinous.workflow.prepare_sead import sead_checker, sead_parts
from muteinous.workflow.service import GameSession, Review, WorkflowService
from tests.integration.cli import test_diagnose as shared
from tests.integration.installation.helpers import make_installer
from tests.integration.workflow import test_prepare as prepare_helpers
from tests.integration.workflow import test_service as service_helpers
from tests.support.audio_banks import sead_hca_bank
from tests.support.speech import speech_pipeline
from tests.support.wwise import stand_in_provider

pytestmark = pytest.mark.portable


def _marked_bank(
    *, codecs: list[int] | None = None, flags: list[int] | None = None
) -> bytes:
    data = bytearray(sead_hca_bank(codecs=codecs, flags=flags, frames_per_material=128))
    samples = struct.pack("<131072h", *([1200] * 131072))
    config = {
        "channels": 1,
        "rate": 48000,
        "sounds": [samples.hex()],
        "encoding": "Synthetic HCA",
    }
    marker = json.dumps(config).encode()
    data.extend(b"STANDIN1" + struct.pack("<I", len(marker)) + marker)
    struct.pack_into("<I", data, 0x0C, len(data))
    return bytes(data)


def _setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    duplicate: bool = False,
    archive: bool = False,
) -> tuple[WorkflowService, GameSession, Review]:
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "program.exe").write_bytes(b"program")
    data = _marked_bank()
    (folder / "voice.sab").write_bytes(data)
    if duplicate:
        (folder / "copy.mab").write_bytes(data)
    if archive:
        (folder / "unknown.zip").write_bytes(b"synthetic unknown archive")
    pipe = speech_pipeline(
        prepare_helpers._LongBitchRecognizer(), prepare_helpers._FixedRangeAligner()
    )
    monkeypatch.setattr(
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        workflow_service, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    monkeypatch.setattr(
        workflow_service,
        "speech_analysis_signature",
        lambda *_args, **_kwargs: pipe.signature,
    )
    monkeypatch.setattr(
        workflow_service,
        "audio_formats",
        lambda *_args, **_kwargs: audio_formats(stand_in_provider()),
    )
    factory = cast(object, getattr(shared.installed_fake_judge, "__wrapped__"))
    adapter = factory(tmp_path, monkeypatch)  # type: ignore[operator]
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service, session = service_helpers._open(tmp_path)
    review = session.scan()
    assert review.preview is not None and review.stamp is not None
    return service, session, review


@pytest.mark.parametrize(
    ("sid", "encoding", "expected"),
    [
        ("sead:voice.sab::0/1", "sead-hca", ("voice.sab", 1)),
        ("pak:main.pak::Game/A.uexp::0/2", "sead-hca", None),
        ("sead:voice.sab::0/0", "sead-hca", None),
        ("sead:voice.sab::1/2", "sead-hca", None),
        ("sead:voice.sab::0/1", "wav-pcm-s16le", None),
    ],
)
def test_sead_parts(sid: str, encoding: str, expected: tuple[str, int] | None) -> None:
    assert sead_parts(sid, encoding) == expected


def test_apply_verify_restore_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _setup(tmp_path, monkeypatch)
    path = session.folder / "voice.sab"
    original = path.read_bytes()
    try:
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert scope.changing == ("sead:voice.sab::0/1",), (review.scan.audio, scope)
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert installer.verify(session.folder).state is InstallationState.INSTALLED
            changed = path.read_bytes()
            assert len(changed) == len(original)
            assert changed != original
            assert installer.restore(session.folder).complete
            assert path.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_unselected_copy_blocks_and_both_selected_succeed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _setup(tmp_path, monkeypatch, duplicate=True)
    try:
        scope = session.scope(review, frozenset({"sead:copy.mab::0/1"}))
        assert not isinstance(scope, PrepareRefusal)
        assert (
            BlockedLine("sead:voice.sab::0/1", (LineBlock.OTHER_COPY,)) in scope.blocked
        )
        selected = session.scope(review)
        assert not isinstance(selected, PrepareRefusal)
        assert set(selected.changing) == {"sead:voice.sab::0/1", "sead:copy.mab::0/1"}
    finally:
        service.close()


def test_unchecked_archive_blocks_copy_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = _setup(tmp_path, monkeypatch, archive=True)
    try:
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert (
            BlockedLine("sead:voice.sab::0/1", (LineBlock.UNCHECKED_COPIES,))
            in scope.blocked
        )
        assert any(
            warning.kind is WarningKind.UNCHECKED_FOR_COPIES
            and "unknown.zip" in warning.ids
            for warning in scope.warnings
        )
    finally:
        service.close()


def test_encrypted_and_non_hca_are_layout_refusals(tmp_path: Path) -> None:
    source = tmp_path / "bank.sab"
    for raw in (_marked_bank(flags=[1]), _marked_bank(codecs=[3])):
        source.write_bytes(raw)
        check = sead_checker(tmp_path, tmp_path)(
            {
                "sead:bank.sab::0/1": SeadTarget(
                    "bank.sab",
                    1,
                    PCMFormat(48000, 1, "s16", 8192),
                    AudioInstruction(
                        __import__(
                            "muteinous.models.segment", fromlist=["SegmentKey"]
                        ).SegmentKey("synthetic", "word"),
                        AudioStyle.SILENCE,
                        0,
                        "cosine",
                        (),
                    ),
                )
            }
        )
        assert check.problems["sead:bank.sab::0/1"] is CopyProblem.LAYOUT


def test_ys7_sai_table_is_ignored(tmp_path: Path) -> None:
    source = tmp_path / "audio.sab"
    source.write_bytes(b"YS7_SAI\0" + struct.pack(">I", 1) + bytes(24))
    indexed = sead_checker(tmp_path, tmp_path)({})
    assert not indexed.unchecked
