"""Contract tests for legacy Unreal pak mod writing."""

from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.plugins.video_games.formats.containers import pak_writer
from muteinous.plugins.video_games.formats.containers.pak import read_directory
from muteinous.plugins.video_games.formats.containers.pak_writer import write_mod_pak
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled
from tests.support.pak import PakFixtureEntry, build_pak, build_v11_pak


@pytest.mark.parametrize("source_version", (3, 7, 11))
def test_round_trip_preserves_paths_mount_and_content(
    tmp_path: Path, source_version: int
) -> None:
    name = "folder/voice.dat"
    mount = "../../../Game/Content/"
    if source_version >= 10:
        source_bytes = build_v11_pak(name, b"source", version=source_version)
    else:
        source_bytes = build_pak(
            (PakFixtureEntry(name, b"source"),),
            version=source_version,
            mount=mount,
        )
    source = tmp_path / "source.pak"
    source.write_bytes(source_bytes)
    with source.open("rb") as stream:
        source_directory = read_directory(stream, source.stat().st_size)
    # V10+ stores the full virtual path in its full-directory index; the
    # legacy index stores that same path directly beside its mount.
    assert source_directory.entries[0].path == name

    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"replacement payload")
    staged = tmp_path / "mod.pak"
    result = write_mod_pak(
        staged,
        source_version=source_version,
        mount=source_directory.mount,
        files=((name, replacement),),
    )
    assert result
    with staged.open("rb") as stream:
        directory = read_directory(stream, staged.stat().st_size)
    assert directory.mount == source_directory.mount
    assert directory.footer.version == min(source_version, 7)
    assert [entry.path for entry in directory.entries] == [name]


def test_non_ascii_name_round_trips(tmp_path: Path) -> None:
    replacement = tmp_path / "input"
    replacement.write_bytes("voice".encode())
    staged = tmp_path / "mod.pak"
    write_mod_pak(
        staged,
        source_version=7,
        mount="../../../",
        files=(("音声/file.dat", replacement),),
    )
    with staged.open("rb") as stream:
        directory = read_directory(stream, staged.stat().st_size)
    assert [entry.path for entry in directory.entries] == ["音声/file.dat"]


def test_duplicate_paths_are_rejected(tmp_path: Path) -> None:
    replacement = tmp_path / "input"
    replacement.write_bytes(b"content")
    with pytest.raises(ValueError, match="duplicate"):
        write_mod_pak(
            tmp_path / "mod.pak",
            source_version=7,
            mount="../../../",
            files=(("file.dat", replacement), ("file.dat", replacement)),
        )


def test_cancellation_removes_created_staged_file(tmp_path: Path) -> None:
    replacement = tmp_path / "input"
    replacement.write_bytes(b"content")
    staged = tmp_path / "mod.pak"
    checks = 0

    def cancelled() -> bool:
        nonlocal checks
        checks += 1
        return checks == 4

    with pytest.raises(ReadCancelled):
        write_mod_pak(
            staged,
            source_version=7,
            mount="../../../",
            files=(("file.dat", replacement),),
            cancelled=cancelled,
        )
    assert not staged.exists()


def test_failed_staged_content_check_removes_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replacement = tmp_path / "input"
    replacement.write_bytes(b"expected")
    staged = tmp_path / "mod.pak"

    def omit_contents(
        _stream: BinaryIO,
        _directory: object,
        _entry: object,
        _write: object,
        **_kw: object,
    ) -> None:
        return None

    monkeypatch.setattr(pak_writer, "copy_pak_entry", omit_contents)
    with pytest.raises(MalformedFormat):
        write_mod_pak(
            staged,
            source_version=7,
            mount="../../../",
            files=(("file.dat", replacement),),
        )
    assert not staged.exists()
