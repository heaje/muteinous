"""Coordinator contracts for direct Wwise PCM preparation."""

from __future__ import annotations

import math
import struct
from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np
import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import ConfirmationKind
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio.supported import (
    audio_formats as make_audio_formats,
)
from muteinous.plugins.video_games.formats.audio.wwise_copies import (
    CopyProblem,
    CopyTarget,
)
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    BlockedLine,
    LineBlock,
    PreparedInstall,
    PrepareRefusal,
    RefusalKind,
    WarningKind,
)
from muteinous.workflow.prepare_wwise import WwiseOptions, wwise_checker, wwise_parts
from muteinous.workflow.service import GameSession, Review, WorkflowService
from tests.integration.cli import test_diagnose as shared
from tests.integration.installation.helpers import make_installer
from tests.integration.workflow import test_prepare as prepare_helpers
from tests.support.speech import speech_pipeline
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank
from tests.support.wwise_vorbis import build_vorbis_wem

pytestmark = pytest.mark.portable


@pytest.mark.parametrize(
    ("sid", "encoding", "expected"),
    [
        ("wem:voice.wem", "wwise-pcm", ("voice.wem", None)),
        ("bnk:sounds.bnk::17", "wwise-pcm", ("sounds.bnk", "17")),
        (
            "pck:voices.pck::event:voice:17",
            "wwise-pcm",
            ("voices.pck", "event:voice:17"),
        ),
        ("wwise-chain:voice.wem::2", "wwise-pcm", ("voice.wem", "2")),
        ("wem:voice.wem", "wwise-vorbis", ("voice.wem", None)),
        ("zip:voice.zip::voice.wem", "wwise-pcm", None),
        ("wem:folder::voice.wem", "wwise-pcm", None),
        ("bnk:sounds.bnk::", "wwise-pcm", None),
    ],
)
def test_wwise_parts_requires_writable_wwise_identity(
    sid: str, encoding: str, expected: tuple[str, str | None] | None
) -> None:
    assert wwise_parts(sid, encoding) == expected


def _target(path: str) -> CopyTarget:
    pcm = PCMFormat(8000, 1, "s16", 400)
    instruction = AudioInstruction(
        SegmentKey("synthetic", "wem:voice.wem"),
        AudioStyle.SILENCE,
        0,
        "linear",
        (CensorSpan(0.0, 0.01, 0.03, 0.04),),
    )
    return CopyTarget(path, None, pcm, instruction)


def test_wwise_checker_refuses_unmatched_game_archive(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "voice.wem").write_bytes(build_wem(bytes(800), tag=0xFFFE))
    (game / "unknown.zip").write_bytes(b"synthetic archive")
    result = wwise_checker(game, tmp_path / "app")({"line": _target("voice.wem")})
    assert result.problems == {"line": CopyProblem.UNCHECKED}
    assert result.unchecked == ("unknown.zip",)


def test_ignore_unsearched_archives_does_not_ignore_broken_files(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "voice.wem").write_bytes(build_wem(bytes(800), tag=0xFFFE))
    (game / "archive.zip").write_bytes(b"unsearched")
    target = _target("voice.wem")
    default = wwise_checker(game, tmp_path / "app")({"line": target})
    assert default.problems == {"line": CopyProblem.UNCHECKED}
    ignored = wwise_checker(
        game, tmp_path / "app", options=WwiseOptions(ignore_archives=True)
    )({"line": target})
    assert ignored.problems == {}
    (game / "broken.bnk").write_bytes(b"BKHDbroken")
    still_blocked = wwise_checker(
        game, tmp_path / "app", options=WwiseOptions(ignore_archives=True)
    )({"line": target})
    assert still_blocked.problems == {"line": CopyProblem.UNCHECKED}


def test_wwise_checker_blocks_unexcluded_identical_copy(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    data = build_wem(bytes(800), tag=0xFFFE)
    (game / "voice.wem").write_bytes(data)
    (game / "voice-copy.wem").write_bytes(data)
    result = wwise_checker(game, tmp_path / "app")({"line": _target("voice.wem")})
    assert result.problems == {"line": CopyProblem.OTHER_COPY}


def test_vorbis_is_disabled_by_default_and_enabled_with_verified_write(
    tmp_path: Path,
) -> None:
    from muteinous.plugins.video_games.formats.audio.wwise_writer import (
        write_patched_file,
    )

    game = tmp_path / "game"
    game.mkdir()
    data = build_vorbis_wem()
    source = game / "voice.wem"
    source.write_bytes(data)
    instruction = AudioInstruction(
        SegmentKey("synthetic", "line"),
        AudioStyle.SILENCE,
        0,
        "linear",
        (CensorSpan(0.012, 0.012, 0.024, 0.024),),
    )
    target = CopyTarget(
        "voice.wem", None, PCMFormat(48000, 1, "s16", 4032), instruction, True
    )
    disabled = wwise_checker(game, tmp_path / "app")({"line": target})
    assert disabled.problems == {"line": CopyProblem.NOT_ENABLED}
    assert disabled.patches == {}

    enabled = wwise_checker(
        game,
        tmp_path / "app",
        options=WwiseOptions(vorbis=True),
        decoder=stand_in_provider(),
    )({"line": target})
    assert enabled.problems == {}
    assert enabled.patches
    staged = tmp_path / "staged.wem"
    write_patched_file(
        source,
        staged,
        enabled.patches["voice.wem"],
        lambda _name: source,
        expected=None,
        decoder=enabled.decoder,
    )
    assert staged.read_bytes() != data


def _setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    duplicate: bool = False,
    archive: bool = False,
    complete_bank: bool = False,
    vorbis: bool = False,
    wwise_options: WwiseOptions = WwiseOptions(),
) -> tuple[WorkflowService, GameSession, Review, Path]:
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "program.exe").write_bytes(b"program")
    if vorbis:
        source = build_vorbis_wem(modes=(0, 1, 0, 1, 0, 1, 0, 1) * 40)
        (folder / "voice.wem").write_bytes(source)
        source_path = folder / "voice.wem"
    else:
        samples = np.full(16_000, 1200, dtype=np.int16).tobytes()
        source = build_wem(samples, tag=0xFFFE)
        if complete_bank:
            (folder / "voice.bnk").write_bytes(build_bank([(17, source)]))
            source_path = folder / "voice.bnk"
        else:
            (folder / "voice.wem").write_bytes(source)
            source_path = folder / "voice.wem"
    if duplicate:
        (folder / "copy.wem").write_bytes(source)
    if archive:
        (folder / "unknown.zip").write_bytes(b"not parsed as a known Wwise container")
    elif not vorbis and not duplicate and not complete_bank:
        prefetched = source[:11_000]
        (folder / "voice.bnk").write_bytes(build_bank([(17, prefetched)]))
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
        lambda *_args, **_kwargs: make_audio_formats(stand_in_provider()),
    )
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service = WorkflowService(
        tmp_path / "app",
        tmp_path / "models",
        tmp_path / "tools",
        wwise_options=wwise_options,
    )
    session = service.open(folder)
    review = session.scan()
    assert review.preview is not None and review.stamp is not None
    return service, session, review, source_path


def test_prepare_vorbis_enabled_and_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, source = _setup(tmp_path, monkeypatch, vorbis=True)
    sid = "wem:voice.wem"
    try:
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert BlockedLine(sid, (LineBlock.WWISE_VORBIS_OFF,)) in scope.blocked
    finally:
        service.close()

    monkeypatch.setattr(
        workflow_service, "managed_decoder", lambda _resolve: stand_in_provider()
    )
    enabled_root = tmp_path / "enabled"
    enabled_root.mkdir()
    service, session, review, source = _setup(
        enabled_root,
        monkeypatch,
        vorbis=True,
        wwise_options=WwiseOptions(vorbis=True),
    )
    original = source.read_bytes()
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            assert any(line.segment_id == sid for line in prepared.lines)
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert source.read_bytes() != original
            assert installer.restore(session.folder).complete
            assert source.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_prepare_vorbis_refuses_when_decoder_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from muteinous.infrastructure.tools import ToolUnavailable

    def unavailable() -> object:
        raise ToolUnavailable("decoder unavailable")

    monkeypatch.setattr(
        workflow_service, "managed_decoder", lambda _resolve: unavailable
    )
    service, session, review, _source = _setup(
        tmp_path, monkeypatch, vorbis=True, wwise_options=WwiseOptions(vorbis=True)
    )
    try:
        refusal = session.prepare(review)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.LINE_FAILED
        assert (
            make_installer(service.app_root).verify(session.folder).state.name == "NONE"
        )
    finally:
        service.close()


def test_prepare_apply_restore_complete_pcm_inside_bank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, bank = _setup(tmp_path, monkeypatch, complete_bank=True)
    sid = "bnk:voice.bnk::17"
    try:
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert sid in scope.changing
        original = bank.read_bytes()
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            make_installer(service.app_root).apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert bank.read_bytes() != original
            assert make_installer(service.app_root).restore(session.folder).complete
            assert bank.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def _data_extent(raw: bytes) -> tuple[int, int]:
    position = 12
    while position + 8 <= len(raw):
        tag, size = struct.unpack_from("<4sI", raw, position)
        if tag == b"data":
            return position + 8, size
        position += 8 + size
    raise AssertionError("synthetic WEM lacks data")


def _bank_media_extent(raw: bytes) -> tuple[int, int]:
    position = 0
    media_offset = media_size = data_offset = None
    while position + 8 <= len(raw):
        tag, size = struct.unpack_from("<4sI", raw, position)
        body = position + 8
        if tag == b"DIDX":
            _, media_offset, media_size = struct.unpack_from("<III", raw, body)
        elif tag == b"DATA":
            data_offset = body
        position = body + size
    assert (
        media_offset is not None and media_size is not None and data_offset is not None
    )
    return data_offset + media_offset, media_size


def test_prepare_apply_and_restore_censor_loose_and_prefetch_copies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, loose = _setup(tmp_path, monkeypatch)
    assert review.preview is not None
    original_loose = loose.read_bytes()
    bank = session.folder / "voice.bnk"
    original_bank = bank.read_bytes()
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            line = next(
                line for line in prepared.lines if line.segment_id == "wem:voice.wem"
            )
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            changed_loose = loose.read_bytes()
            changed_bank = bank.read_bytes()
            assert len(changed_loose) == len(original_loose)
            assert len(changed_bank) == len(original_bank)
            start, size = _data_extent(original_loose)
            changed_start, _ = _data_extent(changed_loose)
            samples = np.frombuffer(
                changed_loose[changed_start : changed_start + size], dtype="<i2"
            )
            audio = review.preview.line(line.segment_id).audio
            assert audio is not None
            instruction = audio.instruction
            assert instruction is not None
            for cut in instruction.cuts:
                first = int(cut.word_start * line.pcm.rate)
                last = math.ceil(cut.word_end * line.pcm.rate)
                assert np.all(samples[first:last] == 0)
            bank_media, bank_media_size = _bank_media_extent(original_bank)
            assert _bank_media_extent(changed_bank) == (bank_media, bank_media_size)
            allowed_loose: set[int] = set()
            allowed_bank: set[int] = set()
            for first, last in line.ranges:
                allowed_loose.update(range(start + first * 2, start + last * 2))
                media_data, _ = _data_extent(original_loose)
                allowed_bank.update(
                    range(
                        bank_media + media_data + first * 2,
                        min(
                            bank_media + bank_media_size,
                            bank_media + media_data + last * 2,
                        ),
                    )
                )
            assert all(
                changed_loose[index] == original_loose[index]
                for index in range(len(original_loose))
                if index not in allowed_loose
            )
            assert all(
                changed_bank[index] == original_bank[index]
                for index in range(len(original_bank))
                if index not in allowed_bank
            )
            bank_data, _ = _data_extent(original_loose)
            truncated_frames = max(0, min(size, bank_media_size - bank_data) // 2)
            prefetched_samples = np.frombuffer(
                changed_bank[
                    bank_media + bank_data : bank_media
                    + bank_data
                    + truncated_frames * 2
                ],
                dtype="<i2",
            )
            for cut in instruction.cuts:
                first = int(cut.word_start * line.pcm.rate)
                last = math.ceil(cut.word_end * line.pcm.rate)
                left, right = min(first, truncated_frames), min(last, truncated_frames)
                assert np.all(prefetched_samples[left:right] == 0)
            assert installer.restore(session.folder).complete
            assert loose.read_bytes() == original_loose
            assert bank.read_bytes() == original_bank
        finally:
            prepared.close()
    finally:
        service.close()


def test_unchecked_zip_blocks_scope_and_prepare_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, _loose = _setup(tmp_path, monkeypatch, archive=True)
    try:
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        sid = "wem:voice.wem"
        assert BlockedLine(sid, (LineBlock.UNCHECKED_COPIES,)) in scope.blocked
        assert any(
            item.kind is WarningKind.UNCHECKED_FOR_COPIES and "unknown.zip" in item.ids
            for item in scope.warnings
        )
        refusal = session.prepare(review)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.LINES_BLOCKED
        staging = service.app_root / "prepared" / "staging"
        assert not staging.exists() or not list(staging.iterdir())
    finally:
        service.close()


def test_identical_loose_wems_require_all_copies_or_are_censored_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, first = _setup(tmp_path, monkeypatch, duplicate=True)
    assert review.preview is not None
    second = session.folder / "copy.wem"
    try:
        excluded = session.scope(review, frozenset({"wem:copy.wem"}))
        assert not isinstance(excluded, PrepareRefusal)
        assert BlockedLine("wem:voice.wem", (LineBlock.OTHER_COPY,)) in excluded.blocked
        assert not excluded.changing

        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert set(scope.changing) == {"wem:voice.wem", "wem:copy.wem"}
        originals = (first.read_bytes(), second.read_bytes())
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            make_installer(service.app_root).apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            for path, original in zip((first, second), originals, strict=True):
                changed = path.read_bytes()
                assert len(changed) == len(original)
                data_offset, data_size = _data_extent(changed)
                samples = np.frombuffer(
                    changed[data_offset : data_offset + data_size], dtype="<i2"
                )
                line = next(
                    item for item in prepared.lines if item.destination == path.name
                )
                audio = review.preview.line(line.segment_id).audio
                assert audio is not None
                instruction = audio.instruction
                assert instruction is not None
                for cut in instruction.cuts:
                    start = int(cut.word_start * line.pcm.rate)
                    end = math.ceil(cut.word_end * line.pcm.rate)
                    assert np.all(samples[start:end] == 0)
            assert make_installer(service.app_root).restore(session.folder).complete
            assert (first.read_bytes(), second.read_bytes()) == originals
        finally:
            prepared.close()
    finally:
        service.close()
