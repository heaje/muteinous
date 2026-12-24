from __future__ import annotations

import hashlib
import importlib.util
import json
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "third_party/pyav-19.1.0-win_amd64/manifest.json"
SPEC = importlib.util.spec_from_file_location(
    "release_sources", ROOT / "scripts/release_sources.py"
)
assert SPEC is not None and SPEC.loader is not None
release_sources = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_sources)


def test_manifest_tracks_locked_pyav_version_and_wheel_hash() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")

    av_dependency = next(
        dependency
        for dependency in pyproject["project"]["dependencies"]
        if dependency.lower().startswith("av")
    )
    assert av_dependency == f"av=={manifest['wheel']['version']}"
    assert manifest["wheel"]["sha256"] == (
        "08f65c244f6101d295d0562d7fccec842322c6835559054408d5a07a47b85bd7"
    )
    assert f'name = "av"\nversion = "{manifest["wheel"]["version"]}"' in lock
    assert manifest["wheel"]["sha256"] in lock


def test_every_manifest_component_has_its_licence_file() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    root = MANIFEST.parent

    for component in manifest["components"]:
        assert (root / component["license_file"]).is_file(), component["name"]


def test_source_downloader_rejects_unresolved_entry_before_writing(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "source_archives": [
                    {
                        "name": "missing",
                        "filename": "missing.tar.gz",
                        "url": "https://example.invalid/missing.tar.gz",
                        "sha256": "UNRESOLVED",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "out"

    with pytest.raises(ValueError, match="unresolved"):
        release_sources.download_sources(manifest_path, output)
    assert not output.exists()


def test_source_downloader_rejects_hash_mismatch(tmp_path: Path) -> None:
    payload = b"not the pinned archive"
    manifest = {
        "source_archives": [
            {
                "name": "test",
                "filename": "test.tar.gz",
                "url": "https://example.invalid/test.tar.gz",
                "sha256": hashlib.sha256(b"different bytes").hexdigest(),
            }
        ]
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    class Response:
        def __enter__(self) -> Response:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def read(self) -> bytes:
            return payload

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(
            release_sources, "urlopen", lambda *args, **kwargs: Response()
        )
        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            release_sources.download_sources(manifest_path, tmp_path / "out")
    assert not (tmp_path / "out/test.tar.gz").exists()
