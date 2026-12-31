"""Verified bounded-memory copies for installation originals and staged files."""

from __future__ import annotations

from pathlib import Path

from muteinous.infrastructure.platform.durable_files import sync_file
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    fingerprint_file,
    open_stable_source,
)
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.models.source import SourceFingerprint


def copy_verified(
    source: Path,
    destination: Path,
    expected: SourceFingerprint,
) -> int:
    """Copy to a new file, syncing and verifying both copied and read-back bytes."""
    copied_hasher = SourceHasher()
    copied_size = 0
    created = False
    try:
        with open_stable_source(source) as (input_file, expected_size):
            with destination.open("xb") as output_file:
                created = True
                while block := input_file.read(256 * 1024):
                    copied_hasher.update(block)
                    copied_size += len(block)
                    output_file.write(block)
                output_file.flush()
                sync_file(output_file.fileno())
            if copied_size != expected_size or copied_hasher.fingerprint() != expected:
                raise StorageError(
                    f"Copied bytes do not match expected fingerprint: {source}"
                )
        if fingerprint_file(destination) != expected:
            raise StorageError(f"Read-back fingerprint does not match: {destination}")
    except Exception:
        if created:
            try:
                destination.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return copied_size
