from __future__ import annotations

import json
from pathlib import Path

import pytest

from muteinous.infrastructure.installation import (
    FileState,
    InstallationError,
    InstallationState,
    Installer,
    RestoreBlocked,
)
from muteinous.infrastructure.installation.manifest import load_manifest
from muteinous.infrastructure.installation.plan import AddFile, InstallPlan
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.storage._filesystem import canonical_json
from muteinous.models.source import SourceFingerprint

from .helpers import make_installer, make_plan, snapshot

pytestmark = pytest.mark.portable


def app_folder(installer: Installer, app: Path, game: Path) -> Path:
    return app / "installations" / installer._key(game.resolve())


def test_restore_round_trip_reapply_preserves_original_once_and_history(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "audio").mkdir()
    (game / "audio" / "existing.bin").write_bytes(b"existing directory original")
    plan = make_plan(game, tmp_path / "stage")
    staged = tmp_path / "stage" / "large.bin"
    staged.write_bytes(b"0123456789abcdef" * 50_000)
    plan = InstallPlan(
        plan.basis,
        plan.audio,
        (
            *plan.operations,
            AddFile("audio/large.bin", staged, fingerprint_file(staged)),
        ),
        False,
        plan.scanned,
        plan.scope,
    )
    before = snapshot(game)
    app = tmp_path / "app"
    installer = make_installer(app)

    installer.apply(game, plan)
    report = installer.restore(game)

    assert report.complete is True
    assert report.status.state is InstallationState.RESTORED
    assert snapshot(game) == before
    folder = app_folder(installer, app, game)
    saved = list((folder / "originals").iterdir())
    assert len(saved) == 1

    installer.apply(game, plan)
    second = installer.restore(game)
    assert second.complete is True
    assert snapshot(game) == before
    assert len(list((folder / "originals").iterdir())) == 1
    assert len(list((folder / "history").glob("*.json"))) == 1


@pytest.mark.parametrize("change", ["changed", "deleted"])
def test_restore_blocks_third_party_change_without_modifying_tree(
    tmp_path: Path, change: str
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    target = game / "audio" / "original.bin"
    if change == "changed":
        target.write_bytes(b"third party update")
    else:
        target.unlink()
    before = snapshot(game)

    with pytest.raises(RestoreBlocked) as blocked:
        installer.restore(game)

    assert snapshot(game) == before
    assert blocked.value.report.status.files[0].state in {
        FileState.CHANGED,
        FileState.MISSING,
    }
    assert len(blocked.value.report.status.files) == 2


def test_leave_changed_files_restores_others_and_reports_left_unchanged(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    installer = make_installer(tmp_path / "app")
    before = snapshot(game)
    installer.apply(game, plan)
    target = game / "audio" / "original.bin"
    target.write_bytes(b"third party update")

    report = installer.restore(game, leave_changed_files=True)

    assert target.read_bytes() == b"third party update"
    assert not (game / "mods" / "new" / "new-mod.bin").exists()
    assert report.left_unchanged == ("audio/original.bin",)
    assert report.status.state is InstallationState.RESTORED
    assert report.complete is True
    assert snapshot(game) != before


@pytest.mark.parametrize("corrupt", [False, True])
def test_missing_or_corrupt_original_blocks_then_repaired_restore_completes(
    tmp_path: Path, corrupt: bool
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    original_bytes = (game / "audio" / "original.bin").read_bytes()
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    folder = app_folder(installer, tmp_path / "app", game)
    manifest = load_manifest(folder / "manifest.json")
    assert manifest is not None
    saved = folder / "originals" / str(manifest.files[0].original).split(":", 1)[1]
    if corrupt:
        saved.write_bytes(b"corrupt")
    else:
        saved.unlink()
    with pytest.raises(RestoreBlocked):
        installer.restore(game)

    incomplete = installer.restore(game, leave_changed_files=True)
    assert incomplete.complete is False
    assert incomplete.status.state is InstallationState.INCOMPLETE
    saved.write_bytes(original_bytes)

    repaired = installer.restore(game)
    assert repaired.complete is True
    assert repaired.status.state is InstallationState.RESTORED
    assert (game / "audio" / "original.bin").read_bytes() == original_bytes


def test_changed_add_is_left_alone_when_other_files_restore(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    added = game / "mods" / "new" / "new-mod.bin"
    added.write_bytes(b"third-party replacement")

    report = installer.restore(game, leave_changed_files=True)

    assert added.read_bytes() == b"third-party replacement"
    assert report.left_unchanged == ("mods/new/new-mod.bin",)
    assert report.complete is True


def test_game_update_is_never_overwritten_with_saved_original(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    target = game / "audio" / "original.bin"
    target.write_bytes(b"game update")
    before = snapshot(game)

    with pytest.raises(RestoreBlocked):
        installer.restore(game)

    assert snapshot(game) == before
    assert target.read_bytes() == b"game update"


def test_restore_recovers_applying_manifest_after_interrupted_apply(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    before = snapshot(game)
    installer = make_installer(tmp_path / "app")

    def interrupted(*args: object, **kwargs: object) -> None:
        raise RuntimeError("interrupted before game writes")

    monkeypatch.setattr(installer, "_prepare_game_folder", interrupted)
    with pytest.raises(RuntimeError):
        installer.apply(game, plan)
    manifest = load_manifest(
        app_folder(installer, tmp_path / "app", game) / "manifest.json"
    )
    assert manifest is not None and manifest.state == "applying"
    before = snapshot(game)

    report = installer.restore(game)

    assert report.complete is True
    assert report.status.state is InstallationState.RESTORED
    assert snapshot(game) == before


def test_leftover_owned_temp_is_removed_before_classification(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    before = snapshot(game)
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    manifest = load_manifest(
        app_folder(installer, tmp_path / "app", game) / "manifest.json"
    )
    assert manifest is not None
    temporary = installer._game_temp_path(
        game.resolve(), manifest.token, 0, manifest.files[0].destination
    )
    temporary.write_bytes(b"owned stale temp")
    report = installer.restore(game)

    assert report.complete is True
    assert snapshot(game) == before
    assert not temporary.exists()


def test_running_game_blocks_restore_before_manifest_or_game_change(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    before = snapshot(game)

    from muteinous.infrastructure.installation.errors import InstallBlocked
    from muteinous.infrastructure.platform.windows_processes import RunningProcess
    from tests.integration.installation.helpers import FakeSystem

    running = Installer(
        tmp_path / "app",
        system=FakeSystem((RunningProcess(10, "game.exe", str(game / "game.exe")),)),
    )
    with pytest.raises(InstallBlocked):
        running.restore(game)
    assert snapshot(game) == before
    status = installer.verify(game)
    assert status.state is InstallationState.INSTALLED
    assert installer.restore(game).complete is True


def test_readonly_destination_is_refused_without_game_changes(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    target = game / "audio" / "original.bin"
    target.chmod(0o444)
    before = snapshot(game)

    from muteinous.infrastructure.installation.errors import InstallBlocked
    from muteinous.infrastructure.installation.results import BlockKind

    with pytest.raises(InstallBlocked) as error:
        installer.restore(game)
    assert BlockKind.FILE_READ_ONLY in {item.kind for item in error.value.report.blocks}

    assert snapshot(game) == before


def test_tampered_manifest_destination_is_refused(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    app = tmp_path / "app"
    installer = make_installer(app)
    installer.apply(game, plan)
    manifest_path = app_folder(installer, app, game) / "manifest.json"
    data = json.loads(manifest_path.read_bytes())
    data["files"][0]["destination"] = "../outside"
    manifest_path.write_bytes(canonical_json(data))
    before = snapshot(game)

    with pytest.raises(InstallationError):
        installer.restore(game)

    assert snapshot(game) == before


def test_restore_when_nothing_is_installed_does_not_change_tree(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    installer.restore(game)
    before = snapshot(game)

    report = installer.restore(game)

    assert report.complete is True
    assert report.status.state is InstallationState.RESTORED
    assert snapshot(game) == before


def test_unreadable_installed_file_refuses_restore_without_forgetting_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    app = tmp_path / "app"
    installer = make_installer(app)
    installer.apply(game, plan)
    target = game / "audio" / "original.bin"
    before = snapshot(game)
    manifest_path = app_folder(installer, app, game) / "manifest.json"
    manifest_before = manifest_path.read_bytes()

    def unreadable(path: Path) -> SourceFingerprint:
        if path == target:
            raise PermissionError("locked")
        return fingerprint_file(path)

    monkeypatch.setattr(
        "muteinous.infrastructure.installation.installer.fingerprint_file", unreadable
    )
    with pytest.raises(InstallationError, match="administrator rights or is in use"):
        installer.verify(game)
    with pytest.raises(InstallationError, match="administrator rights or is in use"):
        installer.restore(game, leave_changed_files=True)
    assert snapshot(game) == before
    assert manifest_path.read_bytes() == manifest_before


def test_recorded_directory_changed_to_file_is_skipped(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    installer = make_installer(tmp_path / "app")
    installer.apply(game, plan)
    (game / "mods" / "new" / "new-mod.bin").unlink()
    (game / "mods" / "new").rmdir()
    (game / "mods" / "new").write_bytes(b"third-party directory replacement")

    report = installer.restore(game, leave_changed_files=True)

    assert report.complete is True
    assert (game / "mods" / "new").read_bytes() == b"third-party directory replacement"


def test_blocked_restore_after_owned_temp_cleanup_has_no_recovery_suffix(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    app = tmp_path / "app"
    installer = make_installer(app)
    installer.apply(game, make_plan(game, tmp_path / "stage", add=False))
    manifest = load_manifest(app_folder(installer, app, game) / "manifest.json")
    assert manifest is not None
    temporary = installer._game_temp_path(
        game.resolve(), manifest.token, 0, manifest.files[0].destination
    )
    temporary.write_bytes(b"stale owned temporary")
    target = game / "audio" / "original.bin"
    target.write_bytes(b"third-party update")

    with pytest.raises(RestoreBlocked) as blocked:
        installer.restore(game)

    assert "Run Restore to recover" not in str(blocked.value)
    assert not temporary.exists()
    assert target.read_bytes() == b"third-party update"


def test_restore_refuses_while_installation_lock_is_held(tmp_path: Path) -> None:
    from muteinous.infrastructure.platform.file_lock import lock_exclusive

    game = tmp_path / "game"
    game.mkdir()
    app = tmp_path / "app"
    installer = make_installer(app)
    installer.apply(game, make_plan(game, tmp_path / "stage"))
    before = snapshot(game)
    lock_path = app / "installations" / "lock"
    with lock_path.open("r+b") as stream:
        lock_exclusive(stream)
        with pytest.raises(InstallationError, match="Another installation"):
            installer.restore(game)
    assert snapshot(game) == before


def test_restore_refuses_unsupported_volume_without_game_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib

    paths = importlib.import_module("muteinous.infrastructure.installation.paths")
    game = tmp_path / "game"
    game.mkdir()
    installer = make_installer(tmp_path / "app")
    installer.apply(game, make_plan(game, tmp_path / "stage"))
    before = snapshot(game)
    monkeypatch.setattr(paths, "volume_problem", lambda path: "unsupported volume")

    from muteinous.infrastructure.installation.errors import InstallBlocked
    from muteinous.infrastructure.installation.results import BlockKind

    with pytest.raises(InstallBlocked) as error:
        installer.restore(game)
    assert error.value.report.blocks[0].kind is BlockKind.UNSUPPORTED_DRIVE

    assert snapshot(game) == before
