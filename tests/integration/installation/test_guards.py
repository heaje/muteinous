from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from muteinous.infrastructure.installation import guards
from muteinous.infrastructure.installation.errors import (
    ConfirmationRequired,
    InstallBlocked,
    RestoreBlocked,
)
from muteinous.infrastructure.installation.installer import Installer
from muteinous.infrastructure.installation.manifest import load_manifest
from muteinous.infrastructure.installation.results import (
    BlockKind,
    ConfirmationKind,
    GuardReport,
    WarningKind,
)
from muteinous.infrastructure.installation.survey import GameSurvey as Survey
from muteinous.infrastructure.installation.survey import stamp_game
from muteinous.infrastructure.platform.windows_access import Access
from muteinous.infrastructure.platform.windows_processes import RunningProcess
from tests.integration.installation.helpers import FakeSystem, make_plan

pytestmark = pytest.mark.portable


def _kinds(report: GuardReport) -> set[BlockKind]:
    return {item.kind for item in report.blocks}


def test_running_detection_uncertain_and_location_cases(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    process = RunningProcess(1, "game.exe", str(game / "game.exe"))
    assert BlockKind.GAME_RUNNING in _kinds(
        Installer(tmp_path / "app", system=FakeSystem((process,))).check_apply(
            game, plan
        )
    )
    assert BlockKind.RUNNING_UNKNOWN in _kinds(
        Installer(
            tmp_path / "app", system=FakeSystem(OSError("unreadable"))
        ).check_apply(game, plan)
    )
    assert BlockKind.RUNNING_UNKNOWN in _kinds(
        Installer(
            tmp_path / "app", system=FakeSystem((RunningProcess(2, "game.exe", None),))
        ).check_apply(game, plan)
    )
    assert (
        not Installer(
            tmp_path / "app", system=FakeSystem((RunningProcess(3, "else.exe", None),))
        )
        .check_apply(game, plan)
        .blocks
    )
    outside = tmp_path / "outside" / "game.exe"
    outside.parent.mkdir()
    outside.touch()
    assert (
        not Installer(
            tmp_path / "app",
            system=FakeSystem((RunningProcess(4, "game.exe", str(outside)),)),
        )
        .check_apply(game, plan)
        .blocks
    )
    (game / "game.exe").unlink()
    no_program_plan = make_plan(game, tmp_path / "stage2", add=False)
    (game / "game.exe").unlink()
    assert BlockKind.RUNNING_UNKNOWN in _kinds(
        Installer(tmp_path / "app", system=FakeSystem()).check_apply(
            game, no_program_plan
        )
    )


def test_system_and_drive_blocks_are_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    assert BlockKind.UNSUPPORTED_SYSTEM in _kinds(
        Installer(tmp_path / "app", system=FakeSystem(supported=False)).check_apply(
            game, plan
        )
    )
    monkeypatch.setattr(
        "muteinous.infrastructure.installation.paths.volume_problem",
        lambda path: "not supported",
    )
    assert BlockKind.UNSUPPORTED_DRIVE in _kinds(
        Installer(tmp_path / "app", system=FakeSystem()).check_apply(game, plan)
    )


@pytest.mark.parametrize(
    ("access", "expected"),
    [
        (Access.DENIED, BlockKind.ADMINISTRATOR_RIGHTS),
        (Access.IN_USE, BlockKind.FILE_IN_USE),
        (Access.UNKNOWN, BlockKind.ACCESS_UNKNOWN),
    ],
)
def test_access_blocks_prevent_apply(
    access: Access, expected: BlockKind, tmp_path: Path
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    before = (game / "audio" / "original.bin").read_bytes()
    installer = Installer(tmp_path / "app", system=FakeSystem(access=access))
    assert expected in _kinds(installer.check_apply(game, plan))
    with pytest.raises(InstallBlocked):
        installer.apply(game, plan)
    assert (game / "audio" / "original.bin").read_bytes() == before


def test_read_only_and_unreadable_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    target = game / "audio" / "original.bin"
    target.chmod(0o444)
    assert BlockKind.FILE_READ_ONLY in _kinds(
        Installer(tmp_path / "app", system=FakeSystem()).check_apply(game, plan)
    )
    monkeypatch.setattr(
        guards,
        "survey_game",
        lambda root: Survey((), (), ("unreadable",)),
    )
    report = Installer(tmp_path / "app", system=FakeSystem()).check_apply(game, plan)
    assert BlockKind.FOLDER_UNREADABLE in _kinds(report)


def test_update_since_scan_program_source_and_replacement(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = Installer(tmp_path / "app", system=FakeSystem())
    (game / "game.exe").write_bytes(b"updated program")
    assert BlockKind.GAME_UPDATED in _kinds(installer.check_apply(game, plan))


def test_update_since_scan_source_and_replaced_content(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = Installer(tmp_path / "app", system=FakeSystem())
    source = game / "audio" / "original.bin"
    source.write_bytes(b"changed source bytes")
    assert BlockKind.GAME_UPDATED in _kinds(installer.check_apply(game, plan))

    game2 = tmp_path / "game2"
    game2.mkdir()
    plan2 = make_plan(game2, tmp_path / "stage2", add=False)
    target = game2 / "audio" / "original.bin"
    target.write_bytes(b"updated replaced file")
    assert BlockKind.GAME_UPDATED in _kinds(
        Installer(tmp_path / "app2", system=FakeSystem()).check_apply(game2, plan2)
    )


def test_update_since_scan_detects_unreplaced_stamped_source(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=True, replace=False)
    source = game / "data.bin"
    source.write_bytes(b"before")
    plan = replace(plan, scanned=stamp_game(game, ("data.bin",)))
    source.write_bytes(b"after with a different length")
    assert BlockKind.GAME_UPDATED in _kinds(
        Installer(tmp_path / "app", system=FakeSystem()).check_apply(game, plan)
    )


def test_old_stamp_of_restored_replaced_source_is_not_a_change(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    installer = Installer(tmp_path / "app", system=FakeSystem())
    source = game / "audio" / "original.bin"
    later = make_plan(game, tmp_path / "stage2", add=True, replace=False)
    first_plan = make_plan(game, tmp_path / "stage", add=False)
    old_stamp = first_plan.scanned
    installer.apply(game, first_plan)
    installer.restore(game)
    old_plan = replace(later, scanned=old_stamp)
    assert not installer.check_apply(game, old_plan).blocks
    assert source.read_bytes() == b"verified original bytes"


def test_restore_then_apply_accepts_stamp_of_original_files(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, plan)
    installer.restore(game)
    next_plan = make_plan(game, tmp_path / "stage2", add=False)
    assert not installer.check_apply(game, next_plan).blocks


def test_confirmations_anticheat_and_unproven_loading(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "BattlEye").mkdir()
    (game / "BEClient.dll").write_bytes(b"anti-cheat")
    plan = make_plan(game, tmp_path / "stage", experimental=True, add=False)
    installer = Installer(tmp_path / "app", system=FakeSystem())
    report = installer.check_apply(game, plan)
    kinds = {item.kind for item in report.confirmations}
    assert kinds == {ConfirmationKind.ANTI_CHEAT, ConfirmationKind.UNPROVEN_LOADING}
    anti_cheat = next(
        item
        for item in report.confirmations
        if item.kind is ConfirmationKind.ANTI_CHEAT
    )
    assert {"BattlEye", "BEClient.dll"} <= set(anti_cheat.items)
    with pytest.raises(ConfirmationRequired):
        installer.apply(game, plan)
    installer.apply(
        game,
        plan,
        confirmed={ConfirmationKind.ANTI_CHEAT, ConfirmationKind.UNPROVEN_LOADING},
    )


def test_warning_and_restore_never_overwrites_updated_file(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, plan)
    target = game / "audio" / "original.bin"
    target.write_bytes(b"changed by update")
    report = installer.check_restore(game)
    assert any(
        item.kind is WarningKind.GAME_UPDATED_SINCE_INSTALL for item in report.warnings
    )
    assert any(
        item.kind is WarningKind.GAME_UPDATED_SINCE_INSTALL
        for item in installer.verify(game).warnings
    )
    with pytest.raises(RestoreBlocked):
        installer.restore(game)
    assert target.read_bytes() == b"changed by update"


def test_program_change_warns_even_when_managed_file_is_intact(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, make_plan(game, tmp_path / "stage", add=False))
    managed = game / "audio" / "original.bin"
    installed = managed.read_bytes()
    (game / "game.exe").write_bytes(b"updated executable")
    assert managed.read_bytes() == installed
    assert any(
        item.kind is WarningKind.GAME_UPDATED_SINCE_INSTALL
        for item in installer.verify(game).warnings
    )


def test_restore_access_checks_only_writable_managed_destinations(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=False)
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, plan)
    blocked = Installer(tmp_path / "app", system=FakeSystem(access=Access.DENIED))
    assert BlockKind.ADMINISTRATOR_RIGHTS in _kinds(blocked.check_restore(game))
    with pytest.raises(InstallBlocked):
        blocked.restore(game)


def test_unrelated_unreadable_folder_does_not_block_restore_or_fake_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, make_plan(game, tmp_path / "stage", add=False))
    unreadable = game / "protected-launcher"
    unreadable.mkdir()
    original_scandir = os.scandir

    def guarded_scandir(
        path: str | os.PathLike[str],
    ) -> Any:
        if Path(path).resolve() == unreadable.resolve():
            raise PermissionError(path)
        return original_scandir(path)

    monkeypatch.setattr(os, "scandir", guarded_scandir)

    assert not any(
        item.kind is WarningKind.GAME_UPDATED_SINCE_INSTALL
        for item in installer.check_restore(game).warnings
    )
    assert not any(
        item.kind is WarningKind.GAME_UPDATED_SINCE_INSTALL
        for item in installer.verify(game).warnings
    )
    assert installer.restore(game).complete


def test_unreadable_destination_parent_blocks_restore_even_leaving_changed_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, make_plan(game, tmp_path / "stage", add=False))
    target = game / "audio" / "original.bin"
    manifest_path = installer._manifest_path(tmp_path / "app", game)
    before_target = target.read_bytes()
    before_manifest = manifest_path.read_bytes()
    audio = game / "audio"
    original_scandir = os.scandir

    def guarded_scandir(
        path: str | os.PathLike[str],
    ) -> Any:
        if Path(path).resolve() == audio.resolve():
            raise PermissionError(path)
        return original_scandir(path)

    monkeypatch.setattr(os, "scandir", guarded_scandir)

    report = installer.check_restore(game)
    assert BlockKind.FOLDER_UNREADABLE in _kinds(report)
    with pytest.raises(InstallBlocked):
        installer.restore(game, leave_changed_files=True)
    assert target.read_bytes() == before_target
    assert manifest_path.read_bytes() == before_manifest
    manifest = load_manifest(manifest_path)
    assert manifest is not None
    assert manifest.state == "installed"


def test_unreadable_folder_does_not_hide_listed_program_updates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    protected = game / "protected"
    protected.mkdir()
    (protected / "hidden.exe").write_bytes(b"initial")
    (game / "game.exe").write_bytes(b"initial")
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, make_plan(game, tmp_path / "stage", add=False))
    (game / "game.exe").write_bytes(b"updated executable")
    original_scandir = os.scandir

    def guarded_scandir(path: str | os.PathLike[str]) -> Any:
        if Path(path).resolve() == protected.resolve():
            raise PermissionError(path)
        return original_scandir(path)

    monkeypatch.setattr(os, "scandir", guarded_scandir)
    assert any(
        item.kind is WarningKind.GAME_UPDATED_SINCE_INSTALL
        for item in installer.check_restore(game).warnings
    )


def test_program_under_unreadable_folder_does_not_create_update_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    protected = game / "protected"
    protected.mkdir()
    (protected / "hidden.exe").write_bytes(b"initial")
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, make_plan(game, tmp_path / "stage", add=False))
    (protected / "hidden.exe").write_bytes(b"updated executable")
    original_scandir = os.scandir

    def guarded_scandir(path: str | os.PathLike[str]) -> Any:
        if Path(path).resolve() == protected.resolve():
            raise PermissionError(path)
        return original_scandir(path)

    monkeypatch.setattr(os, "scandir", guarded_scandir)
    assert not any(
        item.kind is WarningKind.GAME_UPDATED_SINCE_INSTALL
        for item in installer.check_restore(game).warnings
    )


def test_game_starting_during_apply_marks_recovery_and_restore_recovers(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage", add=True)
    second = plan.operations[1].destination

    class StartsDuringApply(FakeSystem):
        count = 0
        running = True

        def processes(self) -> tuple[RunningProcess, ...]:
            self.count += 1
            if (
                self.running
                and (game / "audio" / "original.bin").read_bytes()
                == b"replacement bytes"
            ):
                return (RunningProcess(7, "game.exe", str(game / "game.exe")),)
            return ()

    system = StartsDuringApply()
    installer = Installer(tmp_path / "app", system=system, recheck_seconds=0)
    with pytest.raises(InstallBlocked) as error:
        installer.apply(game, plan)
    assert error.value.recovery_needed
    assert not (game / second).exists()
    system.running = False
    assert installer.restore(game).complete
    assert (game / "audio" / "original.bin").read_bytes() == b"verified original bytes"


def test_restore_uses_recorded_program_name_after_exe_removed(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    installer = Installer(tmp_path / "app", system=FakeSystem())
    installer.apply(game, make_plan(game, tmp_path / "stage", add=False))
    (game / "game.exe").unlink()
    running = Installer(
        tmp_path / "app",
        system=FakeSystem((RunningProcess(8, "game.exe", None),)),
    )
    assert BlockKind.RUNNING_UNKNOWN in _kinds(running.check_restore(game))
    with pytest.raises(InstallBlocked):
        running.restore(game)
