from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.core.filtering.settings import AudioSettings
from muteinous.core.scan import ScanResult
from muteinous.infrastructure.installation.installer import Installer
from muteinous.infrastructure.installation.manifest import (
    load_manifest,
    write_manifest,
)
from muteinous.infrastructure.installation.originals import (
    OriginalUnavailable,
    OriginalView,
)
from muteinous.infrastructure.installation.plan import AddFile, InstallPlan, ReplaceFile
from muteinous.infrastructure.installation.scope import InstallScope
from muteinous.infrastructure.installation.survey import stamp_game
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.originals import SourceOriginals
from muteinous.plugins.video_games.scanning.job import submit_scan
from tests.integration.installation.helpers import make_installer
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.vpk import build_vpk
from tests.support.wwise import stand_in_provider

_SHA = "b" * 64
pytestmark = pytest.mark.portable


def _install(
    game: Path,
    app: Path,
    staging: Path,
    *,
    replace_audio: bool = True,
    add_audio: bool = True,
) -> None:
    (game / "game.exe").touch(exist_ok=True)
    staging.mkdir(parents=True, exist_ok=True)
    operations: list[ReplaceFile | AddFile] = []
    if replace_audio:
        destination = game / "voice.wav"
        replacement = staging / "replacement.wav"
        write_wav(replacement, tag=1, data=b"\x00\x00" * 32)
        operations.append(
            ReplaceFile(
                "voice.wav",
                replacement,
                fingerprint_file(replacement),
                fingerprint_file(destination),
            )
        )
    if add_audio:
        added = staging / "added.wav"
        write_wav(added, tag=1, data=b"\x01\x00" * 32)
        operations.append(AddFile("mods/added.wav", added, fingerprint_file(added)))
    basis = EditBasis("content", _SHA, _SHA, _SHA, _SHA, {})
    make_installer(app).apply(
        game,
        InstallPlan(
            basis,
            AudioSettings(),
            tuple(operations),
            False,
            stamp_game(game, ("voice.wav",) if replace_audio else ()),
            InstallScope((), 0, 0, 0, (), 0, 0, 0),
        ),
    )


def _manifest_path(game: Path, app: Path) -> Path:
    return Installer(app)._manifest_path(app, game)


def test_original_view_passthrough_and_apply_restore_states(tmp_path: Path) -> None:
    game = tmp_path / "game"
    app = tmp_path / "app"
    game.mkdir()
    (game / "game.exe").touch()
    original = game / "voice.wav"
    original.write_bytes(b"original")
    assert OriginalView(game).path(Path("voice.wav")).read_bytes() == b"original"

    stage = tmp_path / "stage"
    stage.mkdir()
    replacement = stage / "replacement"
    replacement.write_bytes(b"installed")
    add = stage / "add"
    add.write_bytes(b"added")
    basis = EditBasis("content", _SHA, _SHA, _SHA, _SHA, {})
    plan = InstallPlan(
        basis,
        AudioSettings(),
        (
            ReplaceFile(
                "voice.wav",
                replacement,
                fingerprint_file(replacement),
                fingerprint_file(original),
            ),
            AddFile("mods/added.wav", add, fingerprint_file(add)),
        ),
        False,
        stamp_game(game, ("voice.wav",)),
        InstallScope((), 0, 0, 0, (), 0, 0, 0),
    )
    installer = make_installer(app)
    installer.apply(game, plan)
    view = OriginalView(game, app)
    assert view.path(Path("voice.wav")).read_bytes() == b"original"
    assert view.is_added(Path("mods/added.wav"))
    assert view.managed_destinations == frozenset({"voice.wav", "mods/added.wav"})
    with pytest.raises(FileNotFoundError):
        view.path(Path("mods/added.wav"))

    installer.restore(game)
    restored = OriginalView(game, app)
    assert restored.path(Path("voice.wav")).read_bytes() == b"original"
    assert restored.managed_destinations == frozenset()


def test_missing_corrupt_and_changed_originals_refuse_reads(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "voice.wav").write_bytes(b"original")
    app = tmp_path / "app"
    _install(game, app, tmp_path / "stage", add_audio=False)
    view = OriginalView(game, app)
    record = load_manifest(_manifest_path(game, app)).files[0]  # type: ignore[union-attr]
    assert record.original is not None
    saved = Installer._original_path(Installer(app)._folder(app, game), record.original)
    saved.unlink()
    with pytest.raises(OriginalUnavailable, match="voice.wav"):
        view.path(Path("voice.wav"))
    (game / "voice.wav").unlink()
    with pytest.raises(OriginalUnavailable, match="voice.wav"):
        OriginalView(game, app).path(Path("voice.wav"))
    restored_manifest = load_manifest(_manifest_path(game, app))
    assert restored_manifest is not None
    write_manifest(
        _manifest_path(game, app), replace(restored_manifest, state="restored")
    )
    assert not OriginalView(game, app).is_added(Path("voice.wav"))
    with pytest.raises(FileNotFoundError) as missing_restored:
        OriginalView(game, app).path(Path("voice.wav"))
    assert not isinstance(missing_restored.value, OriginalUnavailable)

    corrupt_game = tmp_path / "corrupt-game"
    corrupt_game.mkdir()
    (corrupt_game / "voice.wav").write_bytes(b"original")
    corrupt_app = tmp_path / "corrupt-app"
    _install(corrupt_game, corrupt_app, tmp_path / "stage2", add_audio=False)
    view = OriginalView(corrupt_game, corrupt_app)
    record = load_manifest(_manifest_path(corrupt_game, corrupt_app)).files[0]  # type: ignore[union-attr]
    assert record.original is not None
    saved = Installer._original_path(
        Installer(corrupt_app)._folder(corrupt_app, corrupt_game), record.original
    )
    saved.write_bytes(b"corrupt")
    with pytest.raises(OriginalUnavailable, match="voice.wav"):
        view.path(Path("voice.wav"))


def test_changed_replaced_and_added_files_are_not_trusted(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "voice.wav").write_bytes(b"original")
    app = tmp_path / "app"
    _install(game, app, tmp_path / "stage")
    (game / "voice.wav").write_bytes(b"unexpected")
    with pytest.raises(OriginalUnavailable):
        OriginalView(game, app).path(Path("voice.wav"))

    make_installer(app).restore(game, leave_changed_files=True)
    (game / "voice.wav").write_bytes(b"original")
    _install(game, app, tmp_path / "stage2")
    (game / "mods" / "added.wav").write_bytes(b"modified")
    with pytest.raises(OriginalUnavailable):
        OriginalView(game, app).is_added(Path("mods/added.wav"))
    (game / "mods" / "added.wav").unlink()
    missing_added = OriginalView(game, app)
    assert not missing_added.is_added(Path("mods/added.wav"))
    with pytest.raises(FileNotFoundError) as missing_added_read:
        missing_added.path(Path("mods/added.wav"))
    assert not isinstance(missing_added_read.value, OriginalUnavailable)


def test_incomplete_overlap_and_manifest_change_are_refused(tmp_path: Path) -> None:
    game = tmp_path / "parent"
    nested = game / "nested"
    nested.mkdir(parents=True)
    (nested / "voice.wav").write_bytes(b"original")
    app = tmp_path / "app"
    _install(nested, app, tmp_path / "stage", add_audio=False)
    view = OriginalView(nested, app)
    manifest_path = _manifest_path(nested, app)
    manifest = load_manifest(manifest_path)
    assert manifest is not None
    write_manifest(manifest_path, replace(manifest, state="applying"))
    with pytest.raises(OriginalUnavailable, match="Restore"):
        OriginalView(nested, app)

    write_manifest(manifest_path, replace(manifest, state="installed"))
    with pytest.raises(OriginalUnavailable, match="open the folder"):
        OriginalView(game, app)
    view.require_unchanged()
    write_manifest(manifest_path, replace(manifest, state="restored"))
    with pytest.raises(OriginalUnavailable):
        view.require_unchanged()


def test_apply_preserves_scan_and_preview_of_original_wav(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "game.exe").touch()
    write_wav(game / "voice.wav", tag=1, data=b"\x10\x00" * 64)
    app = tmp_path / "app"
    formats = audio_formats(stand_in_provider())

    def scan(app_root: Path | None) -> ScanResult:
        with make_queue() as queue:
            job = submit_scan(
                queue,
                namespace=ProvisionalNamespace("video-games", "known-originals"),
                root=game,
                app_root=app_root,
                check_original=originals,
                formats=formats,
            )
            assert queue.drain(30)
            snapshot = queue.snapshot(job)
            assert snapshot.detail is None, snapshot.detail
            result = snapshot.result
        assert isinstance(result, ScanResult)
        return result

    before = scan(None)
    assert len(before.segments) == 1
    before_provider = SourceOriginals(
        before, game, formats, tmp_path / "scratch-before"
    )
    segment_key = SegmentKey(before.content_id, before.segments[0].id)
    with before_provider.open(segment_key) as audio:
        preview_before = b"".join(audio.blocks())

    _install(game, app, tmp_path / "stage")
    after = scan(app)
    assert after.segments == before.segments
    assert after.fingerprints == before.fingerprints
    assert after.dependencies == before.dependencies
    assert after.failures == before.failures
    assert after.enumeration_failures == before.enumeration_failures
    assert "mods/added.wav" not in {str(asset) for asset in after.fingerprints}
    after_provider = SourceOriginals(
        after, game, formats, tmp_path / "scratch-after", app
    )
    with after_provider.open(
        SegmentKey(after.content_id, after.segments[0].id)
    ) as audio:
        assert b"".join(audio.blocks()) == preview_before


def test_apply_reads_saved_numbered_vpk_volume(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "game.exe").touch()
    source_audio = write_wav(tmp_path / "source.wav", data=b"\x10\x00" * 3000)
    directory, chunk = build_vpk(
        "voices/voice.wav", source_audio, version=2, preload_size=24, chunked=True
    )
    (game / "voices_dir.vpk").write_bytes(directory)
    assert chunk is not None
    volume = game / "voices_000.vpk"
    volume.write_bytes(chunk)
    app = tmp_path / "app"
    formats = audio_formats(stand_in_provider())

    def scan(app_root: Path | None) -> ScanResult:
        with make_queue() as queue:
            job = submit_scan(
                queue,
                namespace=ProvisionalNamespace("video-games", "known-originals"),
                root=game,
                app_root=app_root,
                check_original=originals,
                formats=formats,
            )
            assert queue.drain(30)
            snapshot = queue.snapshot(job)
            assert snapshot.detail is None, snapshot.detail
            result = snapshot.result
        assert isinstance(result, ScanResult)
        return result

    before = scan(None)
    replacement = tmp_path / "replacement-volume"
    replacement.write_bytes(bytes(len(chunk)))
    installer = make_installer(app)
    installer.apply(
        game,
        InstallPlan(
            EditBasis("content", _SHA, _SHA, _SHA, _SHA, {}),
            AudioSettings(),
            (
                ReplaceFile(
                    "voices_000.vpk",
                    replacement,
                    fingerprint_file(replacement),
                    fingerprint_file(volume),
                ),
            ),
            False,
            stamp_game(game),
            InstallScope((), 0, 0, 0, (), 0, 0, 0),
        ),
    )
    after = scan(app)
    assert after.segments == before.segments
    assert after.fingerprints == before.fingerprints
    assert after.dependencies == before.dependencies
