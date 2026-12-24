from __future__ import annotations

import hashlib
import importlib.util
import json
import re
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
        for notice_file in component["notice_files"]:
            assert (root / notice_file).is_file(), (component["name"], notice_file)


def test_manifest_tracks_compiled_vendored_notices_and_mingw_license_labels() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    components = {component["name"]: component for component in manifest["components"]}

    expected_notices = {
        "FFmpeg": {"licenses/THIRD-PARTY-HEADERS.txt"},
        "x265": {"licenses/THIRD-PARTY-HEADERS.txt"},
        "opus": {"licenses/THIRD-PARTY-HEADERS.txt"},
        "dav1d": {"licenses/THIRD-PARTY-HEADERS.txt"},
        "SVT-AV1": {
            "licenses/THIRD-PARTY-HEADERS.txt",
            "licenses/svtav1/third_party/fastfeat/LICENSE",
            "licenses/svtav1/third_party/safestringlib/LICENSE",
        },
        "FreeType": {"licenses/THIRD-PARTY-HEADERS.txt"},
        "HarfBuzz": {
            "licenses/THIRD-PARTY-HEADERS.txt",
            "licenses/harfbuzz/src/ms-use/COPYING",
        },
        "AMF headers": {"licenses/THIRD-PARTY-HEADERS.txt"},
        "libass": {"licenses/THIRD-PARTY-HEADERS.txt"},
        "libvmaf": {
            "licenses/THIRD-PARTY-HEADERS.txt",
            "licenses/vmaf/MIT.txt",
        },
        "nv-codec-headers": {"licenses/THIRD-PARTY-HEADERS.txt"},
        "libvpx": {"licenses/vpx/third_party/x86inc/LICENSE"},
    }
    root = MANIFEST.parent
    header_text = (root / "licenses/THIRD-PARTY-HEADERS.txt").read_text(
        encoding="utf-8"
    )
    expected_sections = {
        "amf-headers: AMF/core/Factory.h",
        "libass: libass/ass_strtod.c",
        "nv-codec-headers: include/ffnvcodec/dynlink_loader.h",
        "libvmaf: libvmaf/src/feature/ciede.c",
        "libvmaf: libvmaf/src/feature/iqa/convolve.c",
        "libvmaf: libvmaf/src/feature/iqa/convolve.h",
        "libvmaf: libvmaf/src/feature/iqa/decimate.c",
        "libvmaf: libvmaf/src/feature/iqa/decimate.h",
        "libvmaf: libvmaf/src/feature/iqa/iqa.h",
        "libvmaf: libvmaf/src/feature/iqa/iqa_options.h",
        "libvmaf: libvmaf/src/feature/iqa/iqa_os.h",
        "libvmaf: libvmaf/src/feature/iqa/math_utils.c",
        "libvmaf: libvmaf/src/feature/iqa/math_utils.h",
        "libvmaf: libvmaf/src/feature/iqa/ssim_tools.c",
        "libvmaf: libvmaf/src/feature/iqa/ssim_tools.h",
        "libvmaf: libvmaf/src/feature/mkdirp.c",
        "libvmaf: libvmaf/src/feature/third_party/xiph/psnr_hvs.c",
        "libvmaf: libvmaf/src/svm.h",
        "libvmaf: libvmaf/src/x86/cpu.c",
        "libvmaf: libvmaf/src/x86/cpuid.asm",
    }

    for component_name, paths in expected_notices.items():
        component = components[component_name]
        assert paths <= set(component["notice_files"]) | {component["license_file"]}
    assert all(
        (root / path).is_file() for paths in expected_notices.values() for path in paths
    ) and all(f"===== {section} =====" in header_text for section in expected_sections)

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


def test_notice_credits_and_named_license_paths_exist() -> None:
    root = MANIFEST.parent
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
    assert all((root / path).exists() for path in paths)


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
