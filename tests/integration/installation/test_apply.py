from __future__ import annotations

import errno
import importlib
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, cast

import pytest

from muteinous.infrastructure.installation import InstallationError, Installer
from muteinous.infrastructure.installation.manifest import load_manifest
from muteinous.infrastructure.installation.plan import InstallPlan, ReplaceFile
from muteinous.infrastructure.platform.file_lock import lock_exclusive
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.storage._filesystem import InsufficientSpace
from muteinous.models.source import SourceFingerprint

from .helpers import copy_game, make_installer, make_plan, snapshot

pytestmark = pytest.mark.portable


@pytest.mark.skipif(sys.platform != "win32", reason="requires the real Windows system")
def test_default_windows_system_applies_and_restores_synthetic_game(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    installer = Installer(tmp_path / "app")

    applied = installer.apply(game, plan)

    assert applied.state.value == "INSTALLED"
    assert applied.warnings == ()
    restored = installer.restore(game)
    assert restored.complete
    assert restored.status.state.value == "RESTORED"
    assert (game / "audio" / "original.bin").read_bytes() == b"verified original bytes"
    assert not (game / "mods" / "new" / "new-mod.bin").exists()


def test_apply_verify_replaces_adds_and_saves_originals(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    app = tmp_path / "app"
    staging = tmp_path / "staging"
    plan = make_plan(game, staging)
    original = game / "audio" / "original.bin"
    original_bytes = original.read_bytes()
    installer = make_installer(app)

    applied = installer.apply(game, plan)

    assert applied.state.value == "INSTALLED"
    assert installer.verify(game) == applied
    assert (
        game / "mods" / "new" / "new-mod.bin"
    ).read_bytes() == b"standalone mod bytes"
    manifest = load_manifest(
        app / "installations" / installer._key(game.resolve()) / "manifest.json"
    )
    assert manifest is not None
    assert manifest.state == "installed"
    assert manifest.content_id == "content-id"
    assert len(manifest.files) == 2
    saved = app / "installations" / installer._key(game.resolve()) / "originals"
    saved_files = list(saved.iterdir())
    assert len(saved_files) == 1
    assert saved_files[0].read_bytes() == original_bytes


def test_apply_refuses_changed_original_before_writing(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    target = game / "audio" / "original.bin"
    before = snapshot(game)
    target.write_bytes(b"third party update")
    expected = snapshot(game)
    with pytest.raises(InstallationError, match="changed since scan"):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected
    assert before != expected


def test_destination_mutation_is_detected_without_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    target = game / "audio" / "original.bin"

    original = Installer._stage_game_temporaries

    def change_before_commit(
        self: Installer, root: Path, current_plan: InstallPlan, token: str
    ) -> tuple[Path, ...]:
        result = original(self, root, current_plan, token)
        target.write_bytes(b"changed while awaiting commit")
        return result

    monkeypatch.setattr(Installer, "_stage_game_temporaries", change_before_commit)

    with pytest.raises(InstallationError):
        make_installer(tmp_path / "app").apply(game, plan)
    assert target.read_bytes() == b"changed while awaiting commit"


def test_case_mismatch_after_validation_is_refused_before_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    target = game / "audio" / "original.bin"
    original = Installer._stage_game_temporaries

    def rename_before_commit(
        self: Installer, root: Path, current_plan: InstallPlan, token: str
    ) -> tuple[Path, ...]:
        result = original(self, root, current_plan, token)
        intermediate = target.with_name("case-change.tmp")
        target.rename(intermediate)
        intermediate.rename(target.with_name("Original.bin"))
        return result

    monkeypatch.setattr(Installer, "_stage_game_temporaries", rename_before_commit)

    with pytest.raises(InstallationError, match="Case-mismatched destination"):
        make_installer(tmp_path / "app").apply(game, plan)
    assert (target.parent / "Original.bin").read_bytes() == b"verified original bytes"


def test_junction_swapped_after_validation_is_not_used_for_replace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    audio = game / "audio"
    outside = tmp_path / "outside"
    outside.mkdir()
    external = outside / "original.bin"
    external.write_bytes(b"outside data")
    original = Installer._stage_game_temporaries

    def swap_before_commit(
        self: Installer, root: Path, current_plan: InstallPlan, token: str
    ) -> tuple[Path, ...]:
        result = original(self, root, current_plan, token)
        audio.rename(game / "audio-saved")
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(outside), str(audio))
        else:
            audio.symlink_to(outside, target_is_directory=True)
        return result

    monkeypatch.setattr(Installer, "_stage_game_temporaries", swap_before_commit)

    with pytest.raises(InstallationError):
        make_installer(tmp_path / "app").apply(game, plan)
    assert external.read_bytes() == b"outside data"
    assert (
        game / "audio-saved" / "original.bin"
    ).read_bytes() == b"verified original bytes"


def test_preexisting_add_destination_is_refused(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", replace=False)
    target = game / "mods" / "new" / "new-mod.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"third-party data")
    expected = snapshot(game)
    with pytest.raises(InstallationError, match="already exists"):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected


def test_preflight_lack_of_space_refuses_without_game_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer_module = cast(
        Any, importlib.import_module("muteinous.infrastructure.installation.installer")
    )

    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    expected = snapshot(game)
    monkeypatch.setattr(
        installer_module,
        "preflight",
        lambda requirements: (_ for _ in ()).throw(InsufficientSpace("full")),
    )
    with pytest.raises(InsufficientSpace):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected


def test_enospc_while_saving_original_leaves_game_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer_module = cast(
        Any, importlib.import_module("muteinous.infrastructure.installation.installer")
    )

    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    expected = snapshot(game)

    def fail_copy(
        source: Path,
        destination: Path,
        fingerprint: object,
    ) -> int:
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(installer_module, "copy_verified", fail_copy)
    with pytest.raises(InsufficientSpace):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected


def test_enospc_copying_to_game_leaves_game_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer_module = cast(
        Any, importlib.import_module("muteinous.infrastructure.installation.installer")
    )

    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    expected = snapshot(game)
    real_copy = cast(Callable[..., int], installer_module.copy_verified)

    def fail_game_copy(
        source: Path,
        destination: Path,
        fingerprint: object,
    ) -> int:
        if destination.parent.is_relative_to(game):
            raise OSError(errno.ENOSPC, "full")
        return real_copy(
            source,
            destination,
            cast(SourceFingerprint, fingerprint),
        )

    monkeypatch.setattr(installer_module, "copy_verified", fail_game_copy)
    installer = make_installer(tmp_path / "app")
    with pytest.raises(InsufficientSpace):
        installer.apply(game, plan)
    assert snapshot(game) == expected
    monkeypatch.setattr(installer_module, "copy_verified", real_copy)
    assert installer.restore(game).complete is True
    assert snapshot(game) == expected


def test_readonly_destination_is_refused(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    target = game / "audio" / "original.bin"
    target.chmod(0o444)
    expected = snapshot(game)
    with pytest.raises(InstallationError, match="read-only"):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected


def test_permission_error_message_is_actionable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    target = game / "audio" / "original.bin"
    expected = snapshot(game)
    original_open = cast(Callable[..., Any], Path.open)

    def fail_target(path: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if path == target and mode == "r+b":
            raise PermissionError("blocked")
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_target)
    with pytest.raises(InstallationError, match="administrator rights or is in use"):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected


def test_experimental_requires_approval(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", experimental=True)
    expected = snapshot(game)
    from muteinous.infrastructure.installation.errors import ConfirmationRequired

    with pytest.raises(ConfirmationRequired):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected


def test_running_process_blocks_before_any_game_change(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    expected = snapshot(game)

    from muteinous.infrastructure.installation.errors import InstallBlocked
    from muteinous.infrastructure.platform.windows_processes import RunningProcess
    from tests.integration.installation.helpers import FakeSystem

    system = FakeSystem((RunningProcess(2, "game.exe", str(game / "game.exe")),))
    with pytest.raises(InstallBlocked):
        Installer(tmp_path / "app", system=system).apply(game, plan)
    assert snapshot(game) == expected


def test_apply_while_installed_is_refused(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    app = tmp_path / "app"
    plan = make_plan(game, tmp_path / "stage")
    installer = make_installer(app)
    installer.apply(game, plan)
    expected = snapshot(game)
    next_plan = make_plan(game, tmp_path / "stage2")
    next_operation = next_plan.operations[0]
    assert isinstance(next_operation, ReplaceFile)
    next_operation.staged.write_bytes(b"a second distinct replacement")
    next_plan = InstallPlan(
        next_plan.basis,
        next_plan.audio,
        (
            ReplaceFile(
                next_operation.destination,
                next_operation.staged,
                fingerprint_file(next_operation.staged),
                next_operation.original_fingerprint,
            ),
            *next_plan.operations[1:],
        ),
        next_plan.experimental,
        next_plan.scanned,
    )
    with pytest.raises(InstallationError, match="restore first"):
        installer.apply(game, next_plan)
    assert snapshot(game) == expected


@pytest.mark.parametrize("transfer", ["copied", "moved"])
def test_copied_or_moved_installed_folder_is_refused(
    tmp_path: Path, transfer: str
) -> None:
    app = tmp_path / "app"
    first = tmp_path / "first-game"
    first.mkdir()
    first_plan = make_plan(first, tmp_path / "stage", add=False)
    installer = make_installer(app)
    installer.apply(first, first_plan)

    copied = tmp_path / "copied-game"
    if transfer == "copied":
        copy_game(first, copied)
    else:
        first.rename(copied)
    target = copied / "audio" / "original.bin"
    staged = tmp_path / "new-staging.bin"
    staged.write_bytes(b"fresh changed bytes")
    copied_plan = InstallPlan(
        first_plan.basis,
        first_plan.audio,
        (
            ReplaceFile(
                "audio/original.bin",
                staged,
                fingerprint_file(staged),
                fingerprint_file(target),
            ),
        ),
        False,
        first_plan.scanned,
    )
    expected = snapshot(copied)
    with pytest.raises(InstallationError, match="previously installed"):
        installer.apply(copied, copied_plan)
    assert snapshot(copied) == expected


def test_corrupt_manifest_is_refused(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    app = tmp_path / "app"
    installer = make_installer(app)
    key = installer._key(game.resolve())
    folder = app / "installations" / key
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_bytes(b"{")
    plan = make_plan(game, tmp_path / "stage")
    expected = snapshot(game)
    with pytest.raises(InstallationError):
        installer.apply(game, plan)
    assert snapshot(game) == expected


def test_lock_held_refuses_apply(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    app = tmp_path / "app"
    installations = app / "installations"
    installations.mkdir(parents=True)
    lock_path = installations / "lock"
    lock_path.write_bytes(b"lock")
    plan = make_plan(game, tmp_path / "stage")
    expected = snapshot(game)
    with lock_path.open("r+b") as stream:
        lock_exclusive(stream)
        with pytest.raises(InstallationError, match="Another installation"):
            make_installer(app).apply(game, plan)
    assert snapshot(game) == expected


def test_unsupported_volume_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths_module = cast(
        Any, importlib.import_module("muteinous.infrastructure.installation.paths")
    )

    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    expected = snapshot(game)
    monkeypatch.setattr(paths_module, "volume_problem", lambda path: "unsupported")
    from muteinous.infrastructure.installation.errors import InstallBlocked
    from muteinous.infrastructure.installation.results import BlockKind

    with pytest.raises(InstallBlocked) as error:
        make_installer(tmp_path / "app").apply(game, plan)
    assert error.value.report.blocks[0].kind is BlockKind.UNSUPPORTED_DRIVE
    assert snapshot(game) == expected


def test_app_root_inside_game_is_refused(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    app = game / "app"
    app.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    expected = snapshot(game)
    with pytest.raises(InstallationError, match="must be separate"):
        make_installer(app).apply(game, plan)
    assert snapshot(game) == expected


def test_staged_file_inside_game_is_refused(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    operation = plan.operations[0]
    assert isinstance(operation, ReplaceFile)
    staged = game / "staged.bin"
    staged.write_bytes(operation.staged.read_bytes())
    plan = InstallPlan(
        plan.basis,
        plan.audio,
        (
            ReplaceFile(
                operation.destination,
                staged,
                fingerprint_file(staged),
                operation.original_fingerprint,
            ),
        ),
        plan.experimental,
        plan.scanned,
    )
    expected = snapshot(game)
    with pytest.raises(InstallationError, match="inside the game folder"):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected


def test_staged_link_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    operation = plan.operations[0]
    assert isinstance(operation, ReplaceFile)
    linked = tmp_path / "linked-stage"
    if os.name == "nt":
        actual_lstat = Path.lstat

        def report_reparse(path: Path) -> Any:
            info = actual_lstat(path)
            if path == linked:
                return SimpleNamespace(
                    st_mode=info.st_mode,
                    st_nlink=info.st_nlink,
                    st_size=info.st_size,
                    st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                )
            return info

        monkeypatch.setattr(Path, "lstat", report_reparse)
        linked.write_bytes(operation.staged.read_bytes())
    else:
        linked.symlink_to(operation.staged)
    plan = InstallPlan(
        plan.basis,
        plan.audio,
        (
            ReplaceFile(
                operation.destination,
                linked,
                operation.staged_fingerprint,
                operation.original_fingerprint,
            ),
        ),
        False,
        plan.scanned,
    )
    expected = snapshot(game)
    with pytest.raises(InstallationError, match="ordinary unlinked"):
        make_installer(tmp_path / "app").apply(game, plan)
    assert snapshot(game) == expected
