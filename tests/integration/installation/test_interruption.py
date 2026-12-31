from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, cast

import pytest

from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.core.filtering.settings import AudioSettings
from muteinous.infrastructure.installation import (
    FileState,
    InstallationState,
)
from muteinous.infrastructure.installation import files as installation_files
from muteinous.infrastructure.installation.manifest import load_manifest
from muteinous.infrastructure.installation.plan import AddFile, InstallPlan, ReplaceFile
from muteinous.infrastructure.installation.scope import InstallScope
from muteinous.infrastructure.installation.survey import stamp_game
from muteinous.infrastructure.platform import durable_files
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.models.source import SourceAssetId, SourceFingerprint

from .helpers import make_installer, snapshot

pytestmark = pytest.mark.portable


class Crash(BaseException):
    pass


class CrashAt:
    def __init__(self, target: int | None) -> None:
        self.target = target
        self.count = 0

    def point(self) -> None:
        self.count += 1
        if self.count == self.target:
            raise Crash


def fixture_tree(
    base: Path,
) -> tuple[Path, Path, InstallPlan, tuple[tuple[str, bool, bytes | None], ...]]:
    game = base / "game"
    app = base / "app"
    stage = base / "stage"
    (game / "audio" / "existing").mkdir(parents=True)
    (game / "audio" / "existing" / "one.bin").write_bytes(b"original one")
    (game / "audio" / "two.bin").write_bytes(b"original two")
    (game / "game.exe").write_bytes(b"program")
    start = snapshot(game)
    stage.mkdir()
    first = stage / "first.bin"
    second = stage / "second.bin"
    added = stage / "added.bin"
    first.write_bytes(b"replacement one")
    second.write_bytes(b"replacement two")
    added.write_bytes(b"new large content " * 20_000)
    basis = EditBasis(
        "content-id",
        "b" * 64,
        "b" * 64,
        "b" * 64,
        "b" * 64,
        {SourceAssetId("asset"): SourceFingerprint("blake3:" + "d" * 64)},
    )
    plan = InstallPlan(
        basis,
        AudioSettings(),
        (
            ReplaceFile(
                "audio/existing/one.bin",
                first,
                fingerprint_file(first),
                fingerprint_file(game / "audio" / "existing" / "one.bin"),
            ),
            ReplaceFile(
                "audio/two.bin",
                second,
                fingerprint_file(second),
                fingerprint_file(game / "audio" / "two.bin"),
            ),
            AddFile("mods/deep/new/added.bin", added, fingerprint_file(added)),
        ),
        False,
        stamp_game(game, ("audio/existing/one.bin", "audio/two.bin")),
        InstallScope((), 0, 0, 0, (), 0, 0, 0),
    )
    return game, app, plan, start


def crash_injector(monkeypatch: pytest.MonkeyPatch, crash: CrashAt) -> None:
    files_module = cast(Any, installation_files)
    original_sync_file = files_module.sync_file

    def wrapped_sync_file(fileno: int) -> None:
        crash.point()
        original_sync_file(fileno)
        crash.point()

    monkeypatch.setattr(files_module, "sync_file", wrapped_sync_file)
    for name in (
        "replace",
        "rename_new",
        "sync_file",
        "remove",
        "make_directory",
        "remove_directory",
        "sync_directory",
    ):
        original = getattr(durable_files, name)

        def wrapped(
            *args: Any, _original: Callable[..., Any] = original, **kwargs: Any
        ) -> Any:
            crash.point()
            result = _original(*args, **kwargs)
            crash.point()
            return result

        monkeypatch.setattr(durable_files, name, wrapped)

    real_open = Path.open

    class OutputProxy:
        def __init__(self, stream: Any, inject: bool) -> None:
            self.stream = stream
            self.inject = inject

        def __enter__(self) -> OutputProxy:
            self.stream.__enter__()
            return self

        def __exit__(self, *args: Any) -> Any:
            return self.stream.__exit__(*args)

        def __getattr__(self, name: str) -> Any:
            return getattr(self.stream, name)

        def write(self, value: bytes) -> int:
            result = cast(int, self.stream.write(value))
            if self.inject and value:
                self.inject = False
                crash.point()
            return result

    def opened(path: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        stream = real_open(path, mode, *args, **kwargs)
        copy_output = mode == "xb" and (
            path.name.startswith(".mtn-") or path.name.endswith(".tmp")
        )
        return OutputProxy(stream, copy_output) if copy_output else stream

    monkeypatch.setattr(Path, "open", opened)


def assert_no_owned_temporaries(game: Path) -> None:
    assert not tuple(game.rglob(".mtn-*.tmp"))


def test_apply_crash_points_recover_to_original_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    completed_at = None
    total_points = 0
    for number in range(1, 400):
        monkeypatch.undo()
        game, app, plan, start = fixture_tree(tmp_path / str(number))
        injector = CrashAt(number)
        crash_injector(monkeypatch, injector)
        installer = make_installer(app)
        try:
            installer.apply(game, plan)
        except Crash:
            total_points = max(total_points, injector.count)
        else:
            completed_at = number
            total_points = injector.count
            break
        manifest_path = (
            app / "installations" / installer._key(game.resolve()) / "manifest.json"
        )
        manifest = load_manifest(manifest_path)
        if manifest is not None:
            for record in manifest.files:
                target = game.joinpath(*record.destination.split("/"))
                if record.operation == "replace":
                    saved = (
                        app
                        / "installations"
                        / installer._key(game.resolve())
                        / "originals"
                        / str(record.original).split(":", 1)[1]
                    )
                    assert (
                        target.exists() and fingerprint_file(target) == record.original
                    ) or (saved.exists() and fingerprint_file(saved) == record.original)
            make_installer(app).restore(game, leave_changed_files=True)
        assert snapshot(game) == start
        assert_no_owned_temporaries(game)
    assert completed_at is not None
    assert total_points > 30


def test_restore_crash_points_and_retries_recover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    completed_at = None
    points = 0
    for number in range(1, 400):
        monkeypatch.undo()
        game, app, plan, start = fixture_tree(tmp_path / str(number))
        installer = make_installer(app)
        installer.apply(game, plan)
        injector = CrashAt(number)
        crash_injector(monkeypatch, injector)
        try:
            installer.restore(game, leave_changed_files=True)
        except Crash:
            points = max(points, injector.count)
        else:
            completed_at = number
            points = injector.count
            break
        monkeypatch.undo()
        make_installer(app).restore(game, leave_changed_files=True)
        assert snapshot(game) == start
        assert_no_owned_temporaries(game)
    assert completed_at is not None
    assert points > 15


def test_apply_then_interrupted_restore_then_retry_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    completed_at = None
    points = 0
    for number in range(1, 400):
        monkeypatch.undo()
        game, app, plan, start = fixture_tree(tmp_path / str(number))
        installer = make_installer(app)
        from muteinous.infrastructure.platform import durable_files

        def crash_on_new_file(source: Path, destination: Path) -> None:
            raise Crash

        monkeypatch.setattr(durable_files, "rename_new", crash_on_new_file)

        with pytest.raises(Crash):
            installer.apply(game, plan)
        status = make_installer(app).verify(game)
        assert [item.state for item in status.files] == [
            FileState.INSTALLED,
            FileState.INSTALLED,
            FileState.ORIGINAL,
        ]
        assert status.state is InstallationState.INCOMPLETE
        manifest = status.manifest
        assert manifest is not None
        third_temporary = installer._game_temp_path(
            game.resolve(),
            manifest.token,
            2,
            manifest.files[2].destination,
        )
        assert third_temporary.is_file()
        injector = CrashAt(number)
        crash_injector(monkeypatch, injector)
        try:
            make_installer(app).restore(game, leave_changed_files=True)
        except Crash:
            points = max(points, injector.count)
        else:
            completed_at = number
            points = injector.count
            break
        monkeypatch.undo()
        make_installer(app).restore(game, leave_changed_files=True)
        assert snapshot(game) == start
        assert_no_owned_temporaries(game)
    assert completed_at is not None
    assert points > 15


def test_linked_temporary_and_destination_is_recovered(tmp_path: Path) -> None:
    game, app, plan, start = fixture_tree(tmp_path)
    installer = make_installer(app)
    installer.apply(game, plan)
    manifest = load_manifest(
        app / "installations" / installer._key(game.resolve()) / "manifest.json"
    )
    assert manifest is not None
    destination = game.joinpath(*manifest.files[-1].destination.split("/"))
    temporary = installer._game_temp_path(
        game.resolve(), manifest.token, 2, manifest.files[-1].destination
    )
    data = destination.read_bytes()
    destination.unlink()
    temporary.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_bytes(data)
    destination.hardlink_to(temporary)
    installer.restore(game, leave_changed_files=True)
    assert snapshot(game) == start
    assert_no_owned_temporaries(game)
