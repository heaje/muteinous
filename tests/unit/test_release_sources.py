from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import tarfile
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


def test_manifest_component_paths_are_generated_outputs() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    output_paths = {item["path"] for item in manifest["notice_outputs"]}
    output_paths.add(manifest["header_notices"]["path"])
    for component in manifest["components"]:
        assert component["license_file"] in output_paths, component["name"]
        for notice_file in component["notice_files"]:
            assert notice_file in output_paths, (component["name"], notice_file)


def test_manifest_keeps_mingw_license_labels() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    components = {component["name"]: component for component in manifest["components"]}

    assert components["bwlame"]["license"] == "LGPL-2.0-or-later"
    assert components["libwinpthread-1.dll"]["license"] == "MIT and BSD-3-Clause"
    assert (
        "licenses/mingw-winpthreads/COPYING"
        in components["libwinpthread-1.dll"]["notice_files"]
    )
    runtime = components["mingw-w64 C runtime"]
    winpthreads_source = next(
        archive
        for archive in manifest["source_archives"]
        if archive["name"] == "mingw-winpthreads"
    )
    assert runtime["version"] == "14.0.0.r598.ge3d18511f-1"
    assert runtime["version"] == winpthreads_source["version"]
    assert runtime["license"] == "BSD-style; includes additional notices"
    assert runtime["license_file"] == (
        "licenses/mingw-w64-crt/COPYING.MinGW-w64-runtime.txt"
    )
    assert all(
        "licenses/mingw-w64-crt/COPYING.MinGW-w64-runtime.txt"
        not in components[dll]["notice_files"]
        for dll in ("libgcc_s_seh-1.dll", "libstdc++-6.dll")
    )


def test_notice_paths_name_generated_outputs_and_credits_remain() -> None:
    root = MANIFEST.parent
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    notice = (root / "NOTICE.txt").read_text(encoding="utf-8")
    normalized = " ".join(notice.split())

    credits = (
        "This software is based in part on the work of the Independent JPEG Group.",
        "This software is based in part on the work of the FreeType Team.",
    )
    assert all(credit in normalized for credit in credits)
    paths = {
        match.rstrip(".,;:")
        for match in re.findall(r"licenses/[A-Za-z0-9_./-]+", notice)
    }
    assert paths
    output_paths = {item["path"] for item in manifest["notice_outputs"]}
    output_paths.add(manifest["header_notices"]["path"])
    assert all(path in output_paths for path in paths)


def _write_fixture_archive(path: Path, members: dict[str, bytes]) -> None:
    with tarfile.open(path, "w:gz") as archive:
        for name, data in members.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))


def _fixture_manifest(
    root: Path, header_source: bytes, header_member: str = "fixture/src/tiny.h"
) -> Path:
    archive_path = root / "tiny.tar.gz"
    license_source = b"Tiny licence text\n"
    _write_fixture_archive(
        archive_path,
        {
            "fixture/LICENSE": license_source,
            header_member: header_source,
        },
    )
    comment_end = header_source.find(b"*/")
    header_comment = header_source[: comment_end + 2] if comment_end >= 0 else b""
    header = b"===== tiny: src/tiny.h =====\n\n" + header_comment + b"\n"
    manifest = {
        "source_archives": [
            {
                "name": "tiny",
                "filename": archive_path.name,
                "url": "https://example.invalid/tiny.tar.gz",
                "sha256": hashlib.sha256(archive_path.read_bytes()).hexdigest(),
            }
        ],
        "notice_outputs": [
            {
                "path": "NOTICE.txt",
                "source": {
                    "repository_file": "NOTICE.txt",
                },
            },
            {
                "path": "licenses/Tiny/LICENSE",
                "source": {"archive": "tiny", "member": "fixture/LICENSE"},
            },
        ],
        "header_notices": {
            "path": "licenses/THIRD-PARTY-HEADERS.txt",
            "sha256": hashlib.sha256(header).hexdigest(),
            "files": [
                {
                    "package": "tiny",
                    "path": "src/tiny.h",
                    "archive": "tiny",
                    "member": header_member,
                }
            ],
        },
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (root / "NOTICE.txt").write_bytes(b"Tiny notice\r\n")
    return manifest_path


def test_notice_generator_extracts_licence_and_header_block(tmp_path: Path) -> None:
    header_source = b"/* Copyright (c) Tiny authors */\nint tiny(void);\n"
    manifest_path = _fixture_manifest(tmp_path, header_source)
    output = tmp_path / "out"
    output.mkdir()
    (output / "tiny.tar.gz").write_bytes((tmp_path / "tiny.tar.gz").read_bytes())

    written = release_sources.generate_notices(manifest_path, output, output)

    assert len(written) == 3
    notices = output / "notices"
    assert (notices / "NOTICE.txt").read_bytes() == b"Tiny notice\r\n"
    assert (notices / "licenses/Tiny/LICENSE").read_bytes() == b"Tiny licence text\n"
    assert (notices / "licenses/THIRD-PARTY-HEADERS.txt").read_bytes() == (
        b"===== tiny: src/tiny.h =====\n\n/* Copyright (c) Tiny authors */\n"
    )


def test_notice_generator_fails_when_listed_archive_member_is_missing(
    tmp_path: Path,
) -> None:
    manifest_path = _fixture_manifest(tmp_path, b"/* Copyright Tiny */\n")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["notice_outputs"][1]["source"]["member"] = "fixture/MISSING"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "out"
    output.mkdir()
    (output / "tiny.tar.gz").write_bytes((tmp_path / "tiny.tar.gz").read_bytes())

    with pytest.raises(ValueError, match="expected one archive member"):
        release_sources.generate_notices(manifest_path, output, output)


def test_notice_generator_fails_when_header_has_no_rights_comment(
    tmp_path: Path,
) -> None:
    manifest_path = _fixture_manifest(
        tmp_path, b'const char *text = "Copyright (c) is data";\n'
    )
    output = tmp_path / "out"
    output.mkdir()
    (output / "tiny.tar.gz").write_bytes((tmp_path / "tiny.tar.gz").read_bytes())

    with pytest.raises(ValueError, match="no rights notice comment"):
        release_sources.generate_notices(manifest_path, output, output)


def test_notice_generator_rejects_unsafe_output_path(tmp_path: Path) -> None:
    manifest_path = _fixture_manifest(tmp_path, b"/* Copyright Tiny */\n")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["notice_outputs"][1]["path"] = "../escape"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "out"
    output.mkdir()
    (output / "tiny.tar.gz").write_bytes((tmp_path / "tiny.tar.gz").read_bytes())

    with pytest.raises(ValueError, match="unsafe output path"):
        release_sources.generate_notices(manifest_path, output, output)


def test_notice_generator_rejects_direct_url_hash_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest_path = _fixture_manifest(tmp_path, b"/* Copyright Tiny */\n")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["notice_outputs"][1]["source"] = {
        "url": "https://example.invalid/Tiny/LICENSE",
        "sha256": hashlib.sha256(b"pinned bytes").hexdigest(),
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    class Response:
        def __enter__(self) -> Response:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def read(self) -> bytes:
            return b"different bytes"

    monkeypatch.setattr(release_sources, "urlopen", lambda *args, **kwargs: Response())
    output = tmp_path / "out"
    output.mkdir()
    (output / "tiny.tar.gz").write_bytes((tmp_path / "tiny.tar.gz").read_bytes())

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        release_sources.generate_notices(manifest_path, output, output)


def test_notice_generator_rejects_header_hash_mismatch(tmp_path: Path) -> None:
    manifest_path = _fixture_manifest(tmp_path, b"/* Copyright Tiny */\n")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["header_notices"]["sha256"] = hashlib.sha256(b"wrong header").hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "out"
    output.mkdir()
    (output / "tiny.tar.gz").write_bytes((tmp_path / "tiny.tar.gz").read_bytes())

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        release_sources.generate_notices(manifest_path, output, output)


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
