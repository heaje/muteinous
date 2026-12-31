from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from muteinous.core.filtering.settings import AudioSettings
from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.manifest import (
    Manifest,
    ManifestFile,
    load_manifest,
    parse_manifest,
    serialize_manifest,
    write_manifest,
)
from muteinous.infrastructure.installation.scope import InstallScope
from muteinous.infrastructure.storage._filesystem import canonical_json
from muteinous.models.source import SourceFingerprint

pytestmark = pytest.mark.portable

FP = SourceFingerprint("blake3:" + "a" * 64)


def sample_manifest() -> Manifest:
    return Manifest(
        game_root="/game",
        content_id="content",
        state="installed",
        experimental=False,
        audio=AudioSettings(),
        audio_settings="a" * 64,
        language_rules="b" * 64,
        language_outcome="c" * 64,
        edit_outcome="d" * 64,
        sources={"asset": FP},
        token="0123456789abcdef",
        files=(ManifestFile("audio/file.bin", "replace", FP, 12, FP, 11),),
        created_directories=("audio",),
        left_unchanged=(),
        scope=InstallScope(
            ("wav:excluded.wav",),
            3,
            1,
            1,
            (("unaligned", 1),),
            1,
            0,
            2,
        ),
    )


def test_manifest_round_trip_and_load_distinguishes_missing(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    manifest = sample_manifest()

    assert load_manifest(path) is None
    write_manifest(path, manifest)
    assert load_manifest(path) == manifest
    assert parse_manifest(serialize_manifest(manifest)) == manifest


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda d: d.update(version=1), "version"),
        (lambda d: d["files"][0].update(destination="../outside"), "destination"),
        (lambda d: d["files"][0].update(installed="sha256:bad"), "fingerprint"),
    ],
)
def test_manifest_refuses_tampered_content(
    mutation: Callable[[dict[str, object]], None], message: str
) -> None:
    data = json.loads(serialize_manifest(sample_manifest()))
    mutation(data)
    with pytest.raises(InstallationError, match=message):
        parse_manifest(canonical_json(data))


@pytest.mark.parametrize("raw", [b"{", b'{"version":1}'])
def test_manifest_refuses_truncated_or_missing_fields(raw: bytes) -> None:
    with pytest.raises(InstallationError):
        parse_manifest(raw)


def test_manifest_refuses_noncanonical_json() -> None:
    raw = serialize_manifest(sample_manifest())
    with pytest.raises(InstallationError):
        parse_manifest(raw + b" ")


def test_manifest_unreadable_is_not_treated_as_missing(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    path.write_bytes(b"{")
    with pytest.raises(InstallationError):
        load_manifest(path)
