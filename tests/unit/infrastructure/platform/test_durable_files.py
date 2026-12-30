from __future__ import annotations

from pathlib import Path

import pytest

from muteinous.infrastructure.platform import durable_files

pytestmark = pytest.mark.portable


def test_replace_replaces_destination(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.write_bytes(b"new bytes")
    destination.write_bytes(b"old bytes")

    durable_files.replace(source, destination)

    assert destination.read_bytes() == b"new bytes"
    assert not source.exists()


def test_rename_new_does_not_replace_existing_destination(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.write_bytes(b"source")
    destination.write_bytes(b"existing")

    with pytest.raises(FileExistsError):
        durable_files.rename_new(source, destination)

    assert source.read_bytes() == b"source"
    assert destination.read_bytes() == b"existing"


def test_rename_new_creates_destination(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.write_bytes(b"content")

    durable_files.rename_new(source, destination)

    assert destination.read_bytes() == b"content"
    assert not source.exists()


def test_remove_and_directory_operations(tmp_path: Path) -> None:
    directory = tmp_path / "directory"
    durable_files.make_directory(directory)
    path = directory / "file"
    path.write_bytes(b"content")

    durable_files.remove(path)
    durable_files.remove_directory(directory)

    assert not path.exists()
    assert not directory.exists()


def test_sync_file(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_bytes(b"content")
    with path.open("r+b") as stream:
        durable_files.sync_file(stream.fileno())


def test_sync_directory(tmp_path: Path) -> None:
    durable_files.sync_directory(tmp_path)
