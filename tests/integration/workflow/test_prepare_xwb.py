"""Coordinator contracts for direct XACT wave-bank preparation."""

from __future__ import annotations

import io
import math
import struct
from collections.abc import Callable
from pathlib import Path
from typing import cast

import av
import numpy as np
import pytest

from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import ConfirmationKind
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.xwb import (
    XWB_FORMAT,
    XWBSound,
    wave_header,
)
from muteinous.plugins.video_games.formats.containers.xwb import read_xwb
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    BlockedLine,
    LineBlock,
    PreparedInstall,
    PrepareRefusal,
    RefusalKind,
    WarningKind,
)
from muteinous.workflow.prepare_xwb import xwb_parts
from muteinous.workflow.service import GameSession, Review, WorkflowService
from tests.integration.cli import test_diagnose as shared
from tests.integration.installation.helpers import make_installer
from tests.integration.workflow import test_prepare as prepare_helpers
from tests.integration.workflow import test_service as service_helpers
from tests.support.speech import speech_pipeline
from tests.support.xwb import make_xwb

pytestmark = pytest.mark.portable


@pytest.mark.parametrize(
    ("sid", "encoding", "expected"),
    [
        ("xwb:voice.xwb::0", "xwb-pcm-s16le", ("voice.xwb", "0")),
        ("xwb:voice.xwb::1", "xwb-pcm-u8", ("voice.xwb", "1")),
        ("xwb:voice.xwb::2", "xwb-ms-adpcm", ("voice.xwb", "2")),
        ("zip:voice.zip::voice.xwb::0", "xwb-pcm-s16le", None),
        ("xwb:voice.xwb::", "xwb-pcm-s16le", None),
        ("xwb:folder::voice.xwb::0", "xwb-pcm-s16le", None),
        ("xwb:voice.xwb::0", "xwb-vorbis", None),
    ],
)
def test_xwb_parts(sid: str, encoding: str, expected: tuple[str, str] | None) -> None:
    assert xwb_parts(sid, encoding) == expected


def _setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    duplicate: bool = False,
    archive: bool = False,
    adpcm: bool = False,
) -> tuple[WorkflowService, GameSession, Review]:
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "program.exe").write_bytes(b"program")
    if adpcm:
        block = bytes([0]) + struct.pack("<hhh", 16, 1000, 1000) + bytes(63)
        source = make_xwb(block * 125, rate=8000, codec_tag=2, align_field=48)
    else:
        samples = np.full(16_000, 1200, dtype=np.int16).tobytes()
        source = make_xwb(samples, rate=8000)
    (folder / "voice.xwb").write_bytes(source)
    if duplicate:
        (folder / "copy.xwb").write_bytes(source)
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
        workflow_service, "audio_formats", lambda *_args, **_kwargs: audio_formats()
    )
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service, session = service_helpers._open(tmp_path)
    review = session.scan()
    assert review.preview is not None and review.stamp is not None
    return service, session, review


def _extent(raw: bytes) -> tuple[int, int]:
    with __import__("io").BytesIO(raw) as stream:
        bank = read_xwb(stream, len(raw))
    entry = bank.entries[0]
    return bank.wave_offset + entry.offset, entry.length


def test_prepare_apply_and_restore_censors_identical_copies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, session, review = _setup(tmp_path, monkeypatch, duplicate=True)
    assert review.preview is not None
    paths = (session.folder / "voice.xwb", session.folder / "copy.xwb")
    originals = tuple(path.read_bytes() for path in paths)
    try:
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert set(scope.changing) == {"xwb:voice.xwb::0", "xwb:copy.xwb::0"}
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            make_installer(service.app_root).apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            for path, original in zip(paths, originals, strict=True):
                changed = path.read_bytes()
                assert len(changed) == len(original)
                line = next(
                    item for item in prepared.lines if item.destination == path.name
                )
                offset, _size = _extent(original)
                changed_offset, _ = _extent(changed)
                assert changed_offset == offset
                samples = np.frombuffer(changed[offset:], dtype="<i2")
                audio = review.preview.line(line.segment_id).audio
                assert audio is not None and audio.instruction is not None
                for cut in audio.instruction.cuts:
                    start = int(cut.word_start * line.pcm.rate)
                    end = math.ceil(cut.word_end * line.pcm.rate)
                    assert np.all(samples[start:end] == 0)
                allowed = {
                    byte
                    for first, last in line.ranges
                    for byte in range(offset + first * 2, offset + last * 2)
                }
                assert all(
                    changed[index] == original[index]
                    for index in range(len(original))
                    if index not in allowed
                )
            assert make_installer(service.app_root).restore(session.folder).complete
            assert tuple(path.read_bytes() for path in paths) == originals
        finally:
            prepared.close()
    finally:
        service.close()


def test_excluding_identical_copy_blocks_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, session, review = _setup(tmp_path, monkeypatch, duplicate=True)
    try:
        scope = session.scope(review, frozenset({"xwb:copy.xwb::0"}))
        assert not isinstance(scope, PrepareRefusal)
        assert BlockedLine("xwb:voice.xwb::0", (LineBlock.OTHER_COPY,)) in scope.blocked
    finally:
        service.close()


def test_unchecked_archive_blocks_and_leaves_staging_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, session, review = _setup(tmp_path, monkeypatch, archive=True)
    try:
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert (
            BlockedLine("xwb:voice.xwb::0", (LineBlock.UNCHECKED_COPIES,))
            in scope.blocked
        )
        assert any(
            w.kind is WarningKind.UNCHECKED_FOR_COPIES and "unknown.zip" in w.ids
            for w in scope.warnings
        )
        refusal = session.prepare(review)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.LINES_BLOCKED
        staging = service.app_root / "prepared" / "staging"
        assert not staging.exists() or not list(staging.iterdir())
    finally:
        service.close()


def test_ms_adpcm_prepare_apply_restore_preserves_entry_structure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, session, review = _setup(tmp_path, monkeypatch, adpcm=True)
    path = session.folder / "voice.xwb"
    original = path.read_bytes()
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            line = next(
                item for item in prepared.lines if item.segment_id == "xwb:voice.xwb::0"
            )
            make_installer(service.app_root).apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            changed = path.read_bytes()
            assert len(changed) == len(original)
            original_offset, size = _extent(original)
            changed_offset, changed_size = _extent(changed)
            assert (changed_offset, changed_size) == (original_offset, size)
            assert original[:original_offset] == changed[:changed_offset]
            sound_listing = XWB_FORMAT.sounds
            assert sound_listing is not None

            def decode(raw: bytes) -> np.ndarray:
                with io.BytesIO(raw) as stream:
                    sound = sound_listing(stream, len(raw)).sounds[0]
                with av.open(
                    io.BytesIO(
                        wave_header(cast(XWBSound, sound))
                        + raw[original_offset : original_offset + size]
                    ),
                    format="wav",
                ) as container:
                    frames = list(
                        cast(av.container.InputContainer, container).decode(audio=0)
                    )
                return np.concatenate(
                    [frame.to_ndarray().reshape(-1) for frame in frames]
                )

            decoded = decode(changed)
            assert review.preview is not None
            audio = review.preview.line(line.segment_id).audio
            assert audio is not None and audio.instruction is not None
            for cut in audio.instruction.cuts:
                first = int(cut.word_start * line.pcm.rate)
                last = math.ceil(cut.word_end * line.pcm.rate)
                assert np.max(np.abs(decoded[first:last])) < 500
            touched_blocks = {
                block
                for first, last in line.ranges
                for block in range(first // 128, (last + 127) // 128)
            }
            for block in range(size // 70):
                if block not in touched_blocks:
                    start = original_offset + block * 70
                    assert changed[start : start + 70] == original[start : start + 70]
            assert make_installer(service.app_root).restore(session.folder).complete
            assert path.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()
