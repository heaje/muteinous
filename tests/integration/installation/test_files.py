from __future__ import annotations

from pathlib import Path

import pytest

from muteinous.infrastructure.installation.files import copy_verified
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.models.source import SourceFingerprint

pytestmark = pytest.mark.portable


def test_verified_copy_matches_and_never_overwrites(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.write_bytes(b"source payload" * 50000)
    expected = fingerprint_file(source)

    copied_size = copy_verified(source, destination, expected)

    assert copied_size == source.stat().st_size
    assert destination.read_bytes() == source.read_bytes()
    with pytest.raises(FileExistsError):
        copy_verified(source, destination, expected)
    assert destination.read_bytes() == source.read_bytes()


def test_verified_copy_refuses_wrong_fingerprint_without_replacing(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.write_bytes(b"source payload")
    wrong = SourceFingerprint("blake3:" + "0" * 64)

    with pytest.raises(StorageError):
        copy_verified(source, destination, wrong)

    assert not destination.exists()
