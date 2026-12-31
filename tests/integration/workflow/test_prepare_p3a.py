"""Coordinator integration checks for P3A-contained Opus preparation."""

import io
import os
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, cast

import av
import numpy as np
import pytest

from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import ConfirmationKind
from muteinous.infrastructure.installation.installer import InstallationState
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.containers.p3a import copy_entry, read_p3a
from muteinous.workflow import prepare as prepare_module
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    LineBlock,
    PreparedInstall,
    PrepareRefusal,
    RefusalKind,
)
from muteinous.workflow.prepare_p3a import P3ASources
from muteinous.workflow.service import GameSession, Review, WorkflowService
from tests.integration.cli import test_diagnose as shared
from tests.integration.installation.helpers import make_installer
from tests.integration.workflow import test_prepare as prepare_helpers
from tests.integration.workflow import test_service as helpers
from tests.support.p3a import build_p3a
from tests.support.speech import speech_pipeline

pytestmark = pytest.mark.portable


def test_p3a_extract_accepts_larger_compressed_opus_entry(tmp_path: Path) -> None:
    content = os.urandom(4096)
    archive = tmp_path / "source.p3a"
    archive.write_bytes(build_p3a([("a.opus", content, 1)]))
    with archive.open("rb") as stream:
        directory = read_p3a(stream, archive.stat().st_size)
    entry = next(item for item in directory.entries if item.name == "a.opus")
    assert entry.compressed_size > entry.uncompressed_size

    extracted = tmp_path / "extracted.opus"
    P3ASources().extract(
        archive,
        fingerprint_file(archive),
        "a.opus",
        extracted,
        lambda: False,
    )
    assert extracted.read_bytes() == content


def _opus() -> bytes:
    rate = 48000
    time = np.arange(rate, dtype=np.float64) / rate
    samples = (6000 * np.sin(2 * np.pi * 330 * time)).astype(np.int16)
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream: Any = container.add_stream("libopus", rate=rate)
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
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    tool: bool = True,
    nested_archive: bool = False,
    large_stored_entry: bool = False,
) -> tuple[WorkflowService, GameSession, Review, Path]:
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
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / ("p3a_tool.exe" if tool else "game.exe")).write_bytes(b"synthetic")
    first, second = _opus(), _opus()
    archive = folder / "voice.p3a"
    entries = [
        ("voice/opus/line.opus", first, 1),
        ("voice/opus/other.opus", second, 0),
    ]
    if large_stored_entry:
        entries.append(("data.bin", bytes(2 * 1024 * 1024), 0))
    archive.write_bytes(build_p3a(entries))
    if nested_archive:
        nested = folder / "sub"
        nested.mkdir()
        (nested / "voices.p3a").write_bytes(
            build_p3a([("different/line.opus", _opus(), 1)])
        )
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service, session = helpers._open(tmp_path)
    review = session.scan()
    assert (
        review.preview is not None
        and review.stamp is not None
        and review.speech is not None
    )
    assert review.scan.segments, f"no audio segments discovered: {review.scan.failures}"
    return service, session, review, archive


def test_p3a_mod_is_added_and_restore_removes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(tmp_path, monkeypatch)
    original = archive.read_bytes()
    try:
        excluded = next(
            sid
            for sid in (s.id for s in review.scan.segments)
            if sid.endswith("other.opus")
        )
        prepared = session.prepare(review, exclude=frozenset({excluded}))
        assert isinstance(prepared, PreparedInstall)
        try:
            assert session.check_prepared(prepared) == ()
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            mod = session.folder / "mods" / "muteinous.p3a"
            assert mod.is_file()
            with mod.open("rb") as stream:
                directory = read_p3a(stream, mod.stat().st_size)
                assert [entry.name for entry in directory.entries] == [
                    "voice/opus/line.opus"
                ]
                payload = bytearray()
                copy_entry(
                    stream,
                    directory,
                    directory.entries[0],
                    payload.extend,
                    max_compressed_bytes=512 * 1024**2,
                )
            with archive.open("rb") as stream:
                original_directory = read_p3a(stream, archive.stat().st_size)
                original_payload = bytearray()
                copy_entry(
                    stream,
                    original_directory,
                    original_directory.entries[0],
                    original_payload.extend,
                    max_compressed_bytes=512 * 1024**2,
                )

            def decode(data: bytes) -> np.ndarray:
                reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
                try:
                    return np.frombuffer(b"".join(reader.blocks()), dtype=np.float32)
                finally:
                    reader.close()

            before, after = decode(bytes(original_payload)), decode(bytes(payload))
            line = prepared.lines[0]
            for start, end in line.ranges:
                before_rms = np.sqrt(np.mean(before[start:end] ** 2))
                after_rms = np.sqrt(np.mean(after[start:end] ** 2))
                assert before_rms > 0.05
                assert after_rms < before_rms * 0.2
            assert archive.read_bytes() == original
            assert payload
            installer.restore(session.folder)
            assert not mod.exists()
            assert not mod.parent.exists()
        finally:
            prepared.close()
    finally:
        service.close()


@pytest.mark.parametrize("tool", [True, False])
def test_scope_after_apply_does_not_conflict_with_muteinous_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: bool
) -> None:
    service, session, review, _archive = _setup(tmp_path, monkeypatch, tool=tool)
    try:
        excluded = next(
            s.id for s in review.scan.segments if s.id.endswith("other.opus")
        )
        prepared = session.prepare(review, exclude=frozenset({excluded}))
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
        finally:
            prepared.close()

        repeated = session.scan()
        scope = session.scope(repeated)
        assert not isinstance(scope, PrepareRefusal)
        assert scope.changing
        assert scope.blocked == ()
    finally:
        service.close()


def test_existing_mod_archive_blocks_all_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, _archive = _setup(tmp_path, monkeypatch)
    mod_dir = session.folder / "mods"
    mod_dir.mkdir()
    mod = mod_dir / "muteinous.p3a"
    mod.write_bytes(b"existing")
    review = session.scan()
    try:
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert {line.reasons for line in scope.blocked} == {(LineBlock.MOD_CONFLICT,)}
        assert len(scope.blocked) == 2
        refused = session.prepare(review)
        assert (
            isinstance(refused, PrepareRefusal)
            and refused.kind is RefusalKind.LINES_BLOCKED
        )
        assert mod.read_bytes() == b"existing"
    finally:
        service.close()


def test_missing_tool_rewrites_archive_and_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(tmp_path, monkeypatch, tool=False)
    original = archive.read_bytes()
    try:
        excluded = next(
            s.id for s in review.scan.segments if s.id.endswith("other.opus")
        )
        prepared = session.prepare(review, exclude=frozenset({excluded}))
        assert isinstance(prepared, PreparedInstall)
        try:
            assert session.check_prepared(prepared) == ()
            assert len(prepared.plan.operations) == 1
            assert prepared.plan.operations[0].__class__.__name__ == "ReplaceFile"
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert archive.read_bytes() != original
            assert not (session.folder / "mods").exists()
            with archive.open("rb") as stream:
                rewritten = read_p3a(stream, archive.stat().st_size)
                original_entries = read_p3a(io.BytesIO(original), len(original))
                assert [entry.name for entry in rewritten.entries] == [
                    entry.name for entry in original_entries.entries
                ]
                assert (
                    rewritten.entries[1].compression
                    == original_entries.entries[1].compression
                )
                assert (
                    rewritten.entries[0].compression
                    == original_entries.entries[0].compression
                )
                assert (
                    rewritten.entries[1].compressed_size
                    == original_entries.entries[1].compressed_size
                )
                changed = bytearray()
                copy_entry(
                    stream,
                    rewritten,
                    rewritten.entries[0],
                    changed.extend,
                    max_compressed_bytes=512 * 1024**2,
                )
                untouched = bytearray()
                copy_entry(
                    stream,
                    rewritten,
                    rewritten.entries[1],
                    untouched.extend,
                    max_compressed_bytes=512 * 1024**2,
                )
            original_untouched = bytearray()
            copy_entry(
                io.BytesIO(original),
                original_entries,
                original_entries.entries[1],
                original_untouched.extend,
                max_compressed_bytes=512 * 1024**2,
            )
            assert bytes(untouched) == bytes(original_untouched)
            before = bytearray()
            copy_entry(
                io.BytesIO(original),
                original_entries,
                original_entries.entries[0],
                before.extend,
                max_compressed_bytes=512 * 1024**2,
            )

            def decode(data: bytes) -> np.ndarray:
                reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
                try:
                    return np.frombuffer(b"".join(reader.blocks()), dtype=np.float32)
                finally:
                    reader.close()

            before_samples, after_samples = (
                decode(bytes(before)),
                decode(bytes(changed)),
            )
            line = prepared.lines[0]
            for start, end in line.ranges:
                assert np.sqrt(np.mean(before_samples[start:end] ** 2)) > 0.05
                assert np.sqrt(np.mean(after_samples[start:end] ** 2)) < (
                    np.sqrt(np.mean(before_samples[start:end] ** 2)) * 0.2
                )
            assert installer.verify(session.folder).state is InstallationState.INSTALLED
            installer.restore(session.folder)
            assert archive.read_bytes() == original
        finally:
            prepared.close()
    finally:
        service.close()


def test_new_conflicting_mod_archive_invalidates_prepared_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, _archive = _setup(tmp_path, monkeypatch)
    try:
        prepared = session.prepare(
            review,
            exclude=frozenset(
                {
                    next(
                        s.id
                        for s in review.scan.segments
                        if s.id.endswith("other.opus")
                    )
                }
            ),
        )
        assert isinstance(prepared, PreparedInstall)
        try:
            mod_dir = session.folder / "mods"
            mod_dir.mkdir()
            (mod_dir / "other.p3a").write_bytes(
                build_p3a([("voice/opus/line.opus", b"x", 0)])
            )
            result = session.check_prepared(prepared)
            assert isinstance(result, PrepareRefusal)
            assert result.kind is RefusalKind.GAME_CHANGED
            assert result.paths == ("mods/other.p3a",)
        finally:
            prepared.close()
    finally:
        service.close()


def test_rewrite_refuses_conflicting_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(tmp_path, monkeypatch, tool=False)
    original = archive.read_bytes()
    (session.folder / "other.p3a").write_bytes(
        build_p3a([("voice/opus/line.opus", b"other", 0)])
    )
    review = session.scan()
    try:
        result = session.prepare(review)
        assert isinstance(result, PrepareRefusal)
        assert result.kind is RefusalKind.LINES_BLOCKED
        assert result.lines[0].reasons == (LineBlock.MOD_CONFLICT,)
        assert archive.read_bytes() == original
    finally:
        service.close()


def test_check_prepared_rechecks_rewrite_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, _archive = _setup(tmp_path, monkeypatch, tool=False)
    try:
        excluded = next(
            s.id for s in review.scan.segments if s.id.endswith("other.opus")
        )
        prepared = session.prepare(review, exclude=frozenset({excluded}))
        assert isinstance(prepared, PreparedInstall)
        try:
            (session.folder / "other.p3a").write_bytes(
                build_p3a([("voice/opus/line.opus", b"other", 0)])
            )
            result = session.check_prepared(prepared)
            assert isinstance(result, PrepareRefusal)
            assert result.kind is RefusalKind.GAME_CHANGED
            assert result.paths == ("other.p3a",)
        finally:
            prepared.close()
    finally:
        service.close()


def test_rewrite_disk_estimate_includes_archive_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(
        tmp_path, monkeypatch, tool=False, large_stored_entry=True
    )
    real_preflight = getattr(prepare_module, "preflight")
    requested: list[int] = []

    def spy(requirements: Any, *, root: Path) -> Any:
        requested.extend(item.minimum for item in requirements)
        return real_preflight(requirements, root=root)

    monkeypatch.setattr(prepare_module, "preflight", spy)
    try:
        excluded = next(
            s.id for s in review.scan.segments if s.id.endswith("other.opus")
        )
        prepared = session.prepare(review, exclude=frozenset({excluded}))
        assert isinstance(prepared, PreparedInstall)
        assert requested and requested[0] >= 2 * archive.stat().st_size
        prepared.close()
    finally:
        service.close()


def test_mixed_mod_and_rewrite_routes_restore_original_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review, archive = _setup(
        tmp_path, monkeypatch, nested_archive=True
    )
    original = {
        path.relative_to(session.folder).as_posix(): path.read_bytes()
        for path in session.folder.rglob("*")
        if path.is_file()
    }
    try:
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            assert (
                sum(
                    type(operation).__name__ == "AddFile"
                    for operation in prepared.plan.operations
                )
                == 1
            )
            assert (
                sum(
                    type(operation).__name__ == "ReplaceFile"
                    for operation in prepared.plan.operations
                )
                == 1
            )
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert archive.read_bytes() == original["voice.p3a"]
            assert (session.folder / "sub" / "voices.p3a").read_bytes() != original[
                "sub/voices.p3a"
            ]
            assert (session.folder / "mods" / "muteinous.p3a").is_file()
            assert installer.restore(session.folder).complete
            restored = {
                path.relative_to(session.folder).as_posix(): path.read_bytes()
                for path in session.folder.rglob("*")
                if path.is_file()
            }
            assert restored == original
        finally:
            prepared.close()
    finally:
        service.close()
