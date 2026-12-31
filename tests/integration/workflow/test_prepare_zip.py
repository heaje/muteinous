"""Coordinator integration checks for ZIP-contained sounds."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterable
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Callable, cast

import av
import numpy as np
import pytest

from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import ConfirmationKind
from muteinous.infrastructure.storage._filesystem import InsufficientSpace
from muteinous.infrastructure.storage.space import SpaceRequirement
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.workflow import prepare as prepare_module
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    BlockedLine,
    LineBlock,
    LineFailure,
    PreparedInstall,
    PrepareRefusal,
    RefusalKind,
    scope_of,
)
from muteinous.workflow.prepare_zip import zip_parts
from muteinous.workflow.service import GameSession, Review, WorkflowService
from tests.integration.cli import test_diagnose as shared
from tests.integration.installation.helpers import make_installer
from tests.integration.workflow import test_prepare as prepare_helpers
from tests.integration.workflow import test_service as helpers
from tests.support.scanning import write_wav
from tests.support.speech import speech_pipeline
from tests.support.vorbis import assert_censored_vorbis, long_stereo_vorbis

pytestmark = pytest.mark.portable


def _opus() -> bytes:
    rate = 48000
    time = np.arange(rate, dtype=np.float64) / rate
    samples = (
        6000
        * np.sin(2 * np.pi * 330 * time)
        * ((time >= 0.2) & (time < 0.78) | (time >= 1.0))
    ).astype(np.int16)
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream = container.add_stream("libopus", rate=rate)
    stream.codec_context.layout = "mono"
    frame = av.AudioFrame.from_ndarray(
        samples.reshape(1, -1), format="s16", layout="mono"
    )
    frame.sample_rate = rate
    frame.pts = 0
    frame.time_base = Fraction(1, rate)
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def _setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, vorbis: bool = False
) -> tuple[WorkflowService, GameSession, Review, Path]:
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "program.exe").write_bytes(b"program")
    wav_path = tmp_path / "sound.wav"
    write_wav(wav_path, data=bytes([240]) * 64000)
    opus_data = _opus()
    archive = folder / "voice.zip"
    with zipfile.ZipFile(archive, "w") as output:
        entries = [
            ("voice.wav", wav_path.read_bytes(), zipfile.ZIP_DEFLATED),
            ("voice.opus", opus_data, zipfile.ZIP_STORED),
            ("excluded.wav", wav_path.read_bytes(), zipfile.ZIP_STORED),
            ("readme.txt", b"unchanged", zipfile.ZIP_STORED),
        ]
        if vorbis:
            stream = long_stereo_vorbis()
            entries.extend(
                (
                    ("deflated.ogg", stream, zipfile.ZIP_DEFLATED),
                    ("stored.ogg", stream, zipfile.ZIP_STORED),
                    ("excluded.ogg", stream, zipfile.ZIP_STORED),
                )
            )
        for name, data, method in entries:
            info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            info.compress_type = method
            output.writestr(info, data)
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
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    monkeypatch.setattr(
        workflow_service, "phi4_mini_adapter", lambda: factory(tmp_path, monkeypatch)
    )
    service, session = helpers._open(tmp_path)
    review = session.scan()
    assert (
        review.preview is not None
        and review.stamp is not None
        and review.speech is not None
    )
    return service, session, review, archive


def test_zip_prepare_replaces_archive_and_restore_is_byte_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(tmp_path, monkeypatch)
    original = archive.read_bytes()
    try:
        excluded = "zip:voice.zip::excluded.wav"
        prepared = session.prepare(review, exclude=frozenset({excluded}))
        assert isinstance(prepared, PreparedInstall)
        try:
            assert len(prepared.plan.operations) == 1
            assert prepared.plan.operations[0].destination == "voice.zip"
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            with zipfile.ZipFile(archive) as installed:
                with zipfile.ZipFile(io.BytesIO(original)) as source_archive:
                    assert (
                        installed.namelist()
                        == source_archive.namelist()
                        == [
                            "voice.wav",
                            "voice.opus",
                            "excluded.wav",
                            "readme.txt",
                        ]
                    )
                    assert [info.compress_type for info in installed.infolist()] == [
                        info.compress_type for info in source_archive.infolist()
                    ]
                    assert installed.read("excluded.wav") == source_archive.read(
                        "excluded.wav"
                    )
                    original_sound = source_archive.read("voice.wav")
                    original_opus = source_archive.read("voice.opus")
                assert installed.read("readme.txt") == b"unchanged"
                source_reader = WAV_FORMAT.open(
                    io.BytesIO(original_sound), len(original_sound)
                )
                changed_data = installed.read("voice.wav")
                changed_reader = WAV_FORMAT.open(
                    io.BytesIO(changed_data), len(changed_data)
                )
                try:
                    before = (
                        np.frombuffer(
                            b"".join(source_reader.blocks()), dtype="u1"
                        ).astype(float)
                        - 128
                    )
                    after = (
                        np.frombuffer(
                            b"".join(changed_reader.blocks()), dtype="u1"
                        ).astype(float)
                        - 128
                    )
                    wav_line = next(
                        line
                        for line in prepared.lines
                        if line.segment_id == "zip:voice.zip::voice.wav"
                    )
                    for start, end in wav_line.ranges:
                        assert np.sqrt(np.mean(after[start:end] ** 2)) < (
                            np.sqrt(np.mean(before[start:end] ** 2)) * 0.2
                        )
                finally:
                    source_reader.close()
                    changed_reader.close()
                opus_line = next(
                    line
                    for line in prepared.lines
                    if line.segment_id == "zip:voice.zip::voice.opus"
                )
                changed_opus = installed.read("voice.opus")

                def decode_opus(data: bytes) -> np.ndarray:
                    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
                    try:
                        return np.frombuffer(
                            b"".join(reader.blocks()), dtype=np.float32
                        )
                    finally:
                        reader.close()

                before_opus = decode_opus(original_opus)
                after_opus = decode_opus(changed_opus)
                for start, end in opus_line.ranges:
                    assert np.sqrt(np.mean(after_opus[start:end] ** 2)) < (
                        np.sqrt(np.mean(before_opus[start:end] ** 2)) * 0.2
                    )
            assert installer.restore(session.folder).complete
            assert archive.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_zip_vorbis_entries_install_and_restore_byte_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(tmp_path, monkeypatch, vorbis=True)
    original = archive.read_bytes()
    source_data = long_stereo_vorbis()
    try:
        excluded = {
            "zip:voice.zip::excluded.ogg",
            "zip:voice.zip::voice.wav",
            "zip:voice.zip::voice.opus",
        }
        prepared = session.prepare(review, exclude=frozenset(excluded))
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            with (
                zipfile.ZipFile(io.BytesIO(original)) as before,
                zipfile.ZipFile(archive) as after,
            ):
                assert after.read("excluded.ogg") == before.read("excluded.ogg")
                assert after.read("readme.txt") == before.read("readme.txt")
                assert after.read("voice.wav") == before.read("voice.wav")
                assert after.read("voice.opus") == before.read("voice.opus")
                for name in ("deflated.ogg", "stored.ogg"):
                    line = next(
                        item
                        for item in prepared.lines
                        if item.segment_id == f"zip:voice.zip::{name}"
                    )
                    assert_censored_vorbis(source_data, after.read(name), line.ranges)
            assert installer.restore(session.folder).complete
            assert archive.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_signed_zip_refuses_and_cleans_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(tmp_path, monkeypatch)
    with zipfile.ZipFile(archive, "a") as output:
        output.writestr("META-INF/X.SF", b"signature")
    original = archive.read_bytes()
    review = session.scan()
    try:
        refusal = session.prepare(review)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.LINE_FAILED
        assert refusal.cause is LineFailure.UNSUPPORTED_LAYOUT
        assert archive.read_bytes() == original
        assert not list((service.app_root / "prepared").rglob("*.zip"))
    finally:
        service.close()


def test_zip_parts_rejects_nested_and_non_audio_ids() -> None:
    assert zip_parts("zip:voice.zip::a.wav", "wav-ms-adpcm") == ("voice.zip", "a.wav")
    assert zip_parts("zip:voice.zip::a.wav", "mp3") == ("voice.zip", "a.wav")
    assert zip_parts("zip:voice.zip::a.bin", "other") is None
    assert zip_parts("zip:voice.zip::a.wem", "opus") is None
    assert zip_parts("zip:voice.zip::bank.bnk::17", "opus") is None
    assert zip_parts("zip:voice.zip::voice.ogg", "vorbis") == (
        "voice.zip",
        "voice.ogg",
    )
    assert zip_parts("zip:voice.zip::bank.bnk::17", "vorbis") is None


def test_zip_scope_classifies_supported_and_unsupported_encodings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _session, review, _archive = _setup(tmp_path, monkeypatch)
    try:
        sid = next(
            item.id for item in review.scan.segments if item.id.startswith("zip:")
        )
        for encoding in ("wav-ms-adpcm", "mp3"):
            metadata = dict(review.scan.audio)
            metadata[sid] = replace(metadata[sid], native_encoding=encoding)
            result = scope_of(
                replace(review, scan=replace(review.scan, audio=metadata))
            )
            assert not isinstance(result, PrepareRefusal)
            assert sid in result.changing
        metadata = dict(review.scan.audio)
        metadata[sid] = replace(metadata[sid], native_encoding="unsupported")
        result = scope_of(replace(review, scan=replace(review.scan, audio=metadata)))
        assert not isinstance(result, PrepareRefusal)
        assert result.blocked == (BlockedLine(sid, (LineBlock.UNSUPPORTED_FORMAT,)),)
    finally:
        service.close()


def test_zip_space_estimate_includes_archive_rewrite_and_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(tmp_path, monkeypatch)
    seen: list[tuple[SpaceRequirement, ...]] = []

    def no_space(requirements: Iterable[SpaceRequirement], *, root: Path) -> None:
        del root
        seen.append(tuple(requirements))
        raise InsufficientSpace("full")

    monkeypatch.setattr(prepare_module, "preflight", no_space)
    try:
        result = session.prepare(review)
        assert isinstance(result, PrepareRefusal)
        assert result.kind is RefusalKind.NOT_ENOUGH_SPACE
        assert seen
        assert archive.stat().st_size * 2 <= seen[0][0].minimum
    finally:
        service.close()
