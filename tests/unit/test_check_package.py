"""Built-distribution content gate for word-catalog project data (no build process)."""

import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from scripts import check_package

pytestmark = pytest.mark.portable

CATALOG_FILES = (
    "catalog.json",
    "provenance.json",
    "predecessor_review.json",
    "upstream_overlap_review.json",
    "NOTICES.md",
    "monkeyplug-BSD-3-Clause.txt",
    "areebbeigh-BSD-notice.txt",
    "montag-Apache-2.0.txt",
    "public_domain_dev.json",
    "synthetic_dev.json",
    ".gitattributes",
)
PROJECT_DATA = "benchmarks/word_catalog/project_data"


def _wheel(path: Path, names: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, b"")
    return path


def _sdist(path: Path, names: list[str]) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for name in names:
            info = tarfile.TarInfo(f"muteinous-0.1.0/{name}")
            archive.addfile(info, io.BytesIO(b""))
    return path


def test_accepts_artifacts_without_catalog_data(tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "pkg.whl", ["muteinous/__init__.py"])
    sdist = _sdist(
        tmp_path / "pkg.tar.gz",
        [
            "PKG-INFO",
            "MANIFEST.in",
            "benchmarks/word_catalog/README.md",
            "benchmarks/word_catalog/test_project_catalog.py",
        ],
    )

    check_package.validate_catalog_excluded(wheel, sdist)


@pytest.mark.parametrize("name", CATALOG_FILES)
def test_rejects_catalog_file_in_sdist(tmp_path: Path, name: str) -> None:
    wheel = _wheel(tmp_path / "pkg.whl", ["muteinous/__init__.py"])
    sdist = _sdist(tmp_path / "pkg.tar.gz", ["PKG-INFO", f"{PROJECT_DATA}/{name}"])

    with pytest.raises(RuntimeError, match="Source distribution"):
        check_package.validate_catalog_excluded(wheel, sdist)


def test_rejects_directory_entry_in_sdist(tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "pkg.whl", ["muteinous/__init__.py"])
    sdist = tmp_path / "pkg.tar.gz"
    with tarfile.open(sdist, "w:gz") as archive:
        info = tarfile.TarInfo(f"muteinous-0.1.0/{PROJECT_DATA}")
        info.type = tarfile.DIRTYPE
        archive.addfile(info)

    with pytest.raises(RuntimeError, match="Source distribution"):
        check_package.validate_catalog_excluded(wheel, sdist)


def test_rejects_catalog_file_in_wheel(tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "pkg.whl", [f"{PROJECT_DATA}/catalog.json"])
    sdist = _sdist(tmp_path / "pkg.tar.gz", ["PKG-INFO"])

    with pytest.raises(RuntimeError, match="Wheel"):
        check_package.validate_catalog_excluded(wheel, sdist)
