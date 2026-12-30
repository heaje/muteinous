from pathlib import Path

import pytest

from muteinous.core.archive_key import ArchiveKey
from muteinous.infrastructure.persistence.archive_keys import (
    ArchiveKeyError,
    load_archive_key,
    save_archive_key,
)


def test_archive_key_storage_round_trip_and_installation_separation(
    tmp_path: Path,
) -> None:
    root = tmp_path / "app"
    first = tmp_path / "one"
    second = tmp_path / "two"
    key = ArchiveKey(bytes(range(32)))
    save_archive_key(root, first, key)
    loaded = load_archive_key(root, first)
    assert loaded is not None and loaded.value == key.value
    assert load_archive_key(root, second) is None


def test_invalid_archive_key_file_is_refused_without_content_leak(
    tmp_path: Path,
) -> None:
    root = tmp_path / "app"
    root.mkdir()
    secret = "TOP-SECRET-KEY-CONTENT"
    (root / "archive-keys.json").write_text(secret, encoding="utf-8")
    with pytest.raises(ArchiveKeyError) as error:
        load_archive_key(root, tmp_path / "game")
    assert secret not in str(error.value)
    assert error.value.__cause__ is None
