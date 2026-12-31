from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.paths import (
    validate_destinations,
    validate_root,
    walk_destination,
)

pytestmark = pytest.mark.portable


@pytest.mark.parametrize(
    "value",
    [
        "../outside",
        "/absolute",
        "C:/drive",
        "a\\b",
        "CON/file",
        "trailing./file",
    ],
)
def test_destination_rejects_unsafe_relative_paths(value: str) -> None:
    with pytest.raises(InstallationError):
        walk_destination(Path("."), value)


def test_plan_destinations_reject_casefold_duplicates_and_parent_conflicts() -> None:
    with pytest.raises(InstallationError):
        validate_destinations(("Audio/file.bin", "audio/FILE.bin"))
    with pytest.raises(InstallationError):
        validate_destinations(("audio", "audio/file.bin"))


def test_walk_destination_checks_case_and_reports_absence(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    (root / "Audio").mkdir()
    with pytest.raises(InstallationError):
        walk_destination(root, "audio/file.bin")
    result = walk_destination(root, "Audio/file.bin")
    assert result.exists is False
    assert result.path == root / "Audio" / "file.bin"


def test_walk_destination_refuses_hard_link(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    original = root / "original"
    original.write_bytes(b"content")
    os.link(original, root / "linked")
    with pytest.raises(InstallationError):
        walk_destination(root, "linked")


def test_walk_destination_refuses_linked_parent_and_final_file(tmp_path: Path) -> None:
    root = tmp_path / "game"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "file").write_bytes(b"protected")
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(outside), str(root / "junction"))
        with pytest.raises(InstallationError):
            walk_destination(root, "junction/file")
        _winapi.CreateJunction(str(outside), str(root / "junction-final"))
        with pytest.raises(InstallationError):
            walk_destination(root, "junction-final")
    else:
        (root / "junction").symlink_to(outside, target_is_directory=True)
        (root / "linked-file").symlink_to(outside / "file")
        with pytest.raises(InstallationError):
            walk_destination(root, "junction/file")
        with pytest.raises(InstallationError):
            walk_destination(root, "linked-file")
    assert (outside / "file").read_bytes() == b"protected"


def test_root_rejects_application_root_inside_or_around_game(tmp_path: Path) -> None:
    game = tmp_path / "game"
    game.mkdir()
    app_inside = game / "app"
    app_inside.mkdir()
    with pytest.raises(InstallationError):
        validate_root(game, app_inside)

    app = tmp_path / "app"
    app.mkdir()
    child_game = app / "game"
    child_game.mkdir()
    with pytest.raises(InstallationError):
        validate_root(child_game, app)


@pytest.mark.parametrize("stream_name", ["stream"])
def test_windows_alternate_stream_is_refused(tmp_path: Path, stream_name: str) -> None:
    if sys.platform == "win32":
        root = tmp_path / "game"
        root.mkdir()
        destination = root / "file"
        destination.write_bytes(b"ordinary")
        (root / f"file:{stream_name}").write_bytes(b"alternate")
        with pytest.raises(InstallationError):
            walk_destination(root, "file")
