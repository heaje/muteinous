"""Coordinator integration checks for VPK-contained sounds."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, cast

import pytest

from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import ConfirmationKind
from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.installer import InstallationState
from muteinous.infrastructure.platform import durable_files
from muteinous.plugins.video_games.formats.containers.vpk_writer import (
    extract_entry,
    read_layout,
)
from muteinous.plugins.video_games.vpk_mods import VPKProblem, VPKRoute
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    BlockedLine,
    LineBlock,
    PreparedInstall,
    PrepareRefusal,
    RefusalKind,
    scope_of,
)
from muteinous.workflow.prepare_vpk import vpk_parts
from muteinous.workflow.service import GameSession, Review, WorkflowService
from tests.integration.cli import test_diagnose as shared
from tests.integration.installation.helpers import make_installer
from tests.integration.workflow import test_prepare as prepare_helpers
from tests.integration.workflow import test_service as helpers
from tests.support.scanning import write_wav
from tests.support.speech import speech_pipeline
from tests.support.vorbis import assert_censored_vorbis, long_stereo_vorbis
from tests.support.vpk import build_vpk, build_vpk_set

pytestmark = pytest.mark.portable


def _setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    chunked: bool = False,
    unclear: bool = False,
    mod_route: bool = False,
    vorbis: bool = False,
) -> tuple[WorkflowService, GameSession, Review, Path, bytes]:
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "program.exe").write_bytes(b"program")
    audio = tmp_path / "audio.wav"
    write_wav(audio, data=bytes([240]) * 64000)
    sound = audio.read_bytes()
    archive = folder / "pak01_dir.vpk"
    vorbis_data = long_stereo_vorbis()
    if chunked:
        chunk_entries = [
            ("voice.wav", sound, 0, 7),
            ("other.wav", sound, 0, None),
            ("readme.txt", b"unchanged entry", 0, None),
        ]
        if vorbis:
            chunk_entries.append(("voice.ogg", vorbis_data, 0, 7))
        directory, chunks = build_vpk_set(chunk_entries)
        archive.write_bytes(directory)
        (folder / "pak01_007.vpk").write_bytes(chunks[7])
    else:
        vpk_entries: list[tuple[str, bytes, int, bool]] = [
            ("voice.wav", sound, 0, False),
            ("other.wav", sound, 0, False),
            ("readme.txt", b"unchanged entry", 0, False),
        ]
        if vorbis:
            vpk_entries.append(("voice.ogg", vorbis_data, 0, False))
        directory, _ = build_vpk(
            "voice.wav",
            sound,
            entries=vpk_entries,
        )
        archive.write_bytes(directory)
    if unclear:
        (folder / "gameinfo.txt").write_text("SearchPaths { invalid", encoding="utf-8")
    if mod_route:
        (folder / "modx").mkdir()
        (folder / "gameinfo.txt").write_text(
            '"GameInfo" { "FileSystem" { "SearchPaths" { '
            '"game+mod" "|gameinfo_path|modx/custom/*" '
            '"game" "|gameinfo_path|pak01_dir.vpk" } } }',
            encoding="utf-8",
        )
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
    return service, session, review, archive, sound


def test_vpk_parts_and_scope_signed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert vpk_parts("vpk:pak01_dir.vpk::a.wav", "wav-ms-adpcm") == (
        "pak01_dir.vpk",
        "a.wav",
    )
    assert vpk_parts("vpk:pak01_dir.vpk::a.ogg", "vorbis") == (
        "pak01_dir.vpk",
        "a.ogg",
    )
    assert vpk_parts("vpk:pak01_dir.vpk::bank.bnk::17", "vorbis") is None
    assert vpk_parts("vpk:pak01_dir.vpk::a.wem", "opus") is None
    service, _session, review, _archive, _sound = _setup(tmp_path, monkeypatch)
    try:
        result = scope_of(review)
        assert not isinstance(result, PrepareRefusal)
        assert result.blocked
        vpk_sid = next(
            item.id for item in review.scan.segments if item.id.startswith("vpk:")
        )
        signed = scope_of(
            review,
            vpk_check=lambda lines: {
                sid: VPKRoute(problem=VPKProblem.SIGNED) for sid in lines
            },
        )
        assert not isinstance(signed, PrepareRefusal)
        assert BlockedLine(vpk_sid, (LineBlock.SIGNED,)) in signed.blocked
    finally:
        service.close()


def test_vpk_unclear_config_blocks_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive, _sound = _setup(
        tmp_path, monkeypatch, unclear=True
    )
    before = archive.read_bytes()
    try:
        result = session.prepare(review)
        assert isinstance(result, PrepareRefusal)
        assert result.kind is RefusalKind.LINES_BLOCKED
        assert result.lines[0].reasons == (LineBlock.LOAD_ORDER_UNCLEAR,)
        assert archive.read_bytes() == before
    finally:
        service.close()


def test_vpk_mod_route_adds_and_restore_removes_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive, _sound = _setup(
        tmp_path, monkeypatch, mod_route=True
    )
    original = archive.read_bytes()
    destination = session.folder / "modx" / "custom" / "muteinous" / "voice.wav"
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert destination.is_file()
            assert archive.read_bytes() == original
            assert installer.restore(session.folder).complete
            assert not destination.exists()
            assert not (session.folder / "modx" / "custom" / "muteinous").exists()
        finally:
            prepared.close()
    finally:
        service.close()


def test_vpk_vorbis_chunk_rewrite_installs_and_restores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive, _sound = _setup(
        tmp_path, monkeypatch, chunked=True, vorbis=True
    )
    original_dir = archive.read_bytes()
    chunk = session.folder / "pak01_007.vpk"
    original_chunk = chunk.read_bytes()
    source_data = long_stereo_vorbis()
    try:
        excluded = frozenset(
            item.id
            for item in review.scan.segments
            if item.id != "vpk:pak01_dir.vpk::voice.ogg"
        )
        prepared = session.prepare(review, exclude=excluded)
        assert isinstance(prepared, PreparedInstall)
        try:
            line = next(
                item
                for item in prepared.lines
                if item.segment_id == "vpk:pak01_dir.vpk::voice.ogg"
            )
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            installed_entry = tmp_path / "installed.ogg"
            extract_entry(
                archive,
                read_layout(archive),
                "voice.ogg",
                installed_entry,
                volume=chunk,
            )
            assert_censored_vorbis(
                source_data, installed_entry.read_bytes(), line.ranges
            )
            assert installer.restore(session.folder).complete
            assert archive.read_bytes() == original_dir
            assert chunk.read_bytes() == original_chunk
        finally:
            prepared.close()
    finally:
        service.close()


def test_vpk_vorbis_mod_route_adds_and_restore_removes_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive, _sound = _setup(
        tmp_path, monkeypatch, mod_route=True, vorbis=True
    )
    original = archive.read_bytes()
    source_data = long_stereo_vorbis()
    destination = session.folder / "modx" / "custom" / "muteinous" / "voice.ogg"
    try:
        excluded = frozenset(
            item.id
            for item in review.scan.segments
            if item.id != "vpk:pak01_dir.vpk::voice.ogg"
        )
        prepared = session.prepare(review, exclude=excluded)
        assert isinstance(prepared, PreparedInstall)
        try:
            line = next(
                item
                for item in prepared.lines
                if item.segment_id == "vpk:pak01_dir.vpk::voice.ogg"
            )
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert archive.read_bytes() == original
            assert_censored_vorbis(source_data, destination.read_bytes(), line.ranges)
            assert installer.restore(session.folder).complete
            assert not destination.exists()
        finally:
            prepared.close()
    finally:
        service.close()


def test_vpk_check_prepared_refuses_new_unclear_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, _archive, _sound = _setup(tmp_path, monkeypatch)
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            (session.folder / "gameinfo.txt").write_text(
                "SearchPaths { invalid", encoding="utf-8"
            )
            result = session.check_prepared(prepared)
            assert isinstance(result, PrepareRefusal)
            assert result.kind in (RefusalKind.LINES_BLOCKED, RefusalKind.GAME_CHANGED)
            if result.kind is RefusalKind.LINES_BLOCKED:
                assert result.lines[0].reasons == (LineBlock.LOAD_ORDER_UNCLEAR,)
        finally:
            prepared.close()
    finally:
        service.close()


def test_vpk_chunk_rewrite_and_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive, _sound = _setup(
        tmp_path, monkeypatch, chunked=True
    )
    original_dir = archive.read_bytes()
    chunk = session.folder / "pak01_007.vpk"
    original_chunk = chunk.read_bytes()
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert archive.read_bytes() != original_dir
            assert chunk.read_bytes() != original_chunk
            before_entry = tmp_path / "before-readme.txt"
            after_entry = tmp_path / "after-readme.txt"
            original_archive = tmp_path / "original-chunked.vpk"
            original_archive.write_bytes(original_dir)
            extract_entry(
                original_archive,
                read_layout(original_archive),
                "readme.txt",
                before_entry,
                volume=None,
            )
            extract_entry(
                archive,
                read_layout(archive),
                "readme.txt",
                after_entry,
                volume=None,
            )
            assert before_entry.read_bytes() == after_entry.read_bytes()
            assert installer.restore(session.folder).complete
            assert archive.read_bytes() == original_dir
            assert chunk.read_bytes() == original_chunk
        finally:
            prepared.close()
    finally:
        service.close()


def test_vpk_partial_rewrite_is_recoverable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive, _sound = _setup(
        tmp_path, monkeypatch, chunked=True
    )
    original_dir = archive.read_bytes()
    chunk = session.folder / "pak01_007.vpk"
    original_chunk = chunk.read_bytes()
    prepared = session.prepare(review)
    assert isinstance(prepared, PreparedInstall)
    installer = make_installer(service.app_root)
    real_replace = durable_files.replace

    def fail_second_commit(source: Path, destination: Path) -> None:
        if destination == chunk:
            raise OSError("synthetic second-commit failure")
        real_replace(source, destination)

    monkeypatch.setattr(durable_files, "replace", fail_second_commit)
    try:
        with pytest.raises(InstallationError, match="synthetic second-commit failure"):
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
        assert archive.read_bytes() != original_dir
        assert installer.verify(session.folder).state is InstallationState.INCOMPLETE
        monkeypatch.setattr(durable_files, "replace", real_replace)
        assert installer.restore(session.folder).complete
        assert archive.read_bytes() == original_dir
        assert chunk.read_bytes() == original_chunk
    finally:
        monkeypatch.setattr(durable_files, "replace", real_replace)
        prepared.close()
        service.close()


def test_vpk_rewrite_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive, _sound = _setup(tmp_path, monkeypatch)
    original = archive.read_bytes()
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert archive.read_bytes() != original
            before_entry = tmp_path / "before-readme.txt"
            after_entry = tmp_path / "after-readme.txt"
            extract_entry(
                archive,
                read_layout(archive),
                "readme.txt",
                after_entry,
                volume=None,
            )
            original_archive = tmp_path / "original.vpk"
            original_archive.write_bytes(original)
            extract_entry(
                original_archive,
                read_layout(original_archive),
                "readme.txt",
                before_entry,
                volume=None,
            )
            assert before_entry.read_bytes() == after_entry.read_bytes()
            assert installer.restore(session.folder).complete
            assert archive.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()
