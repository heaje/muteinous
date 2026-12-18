"""Built-distribution content gate for word-catalog data (no build process)."""

import io
import shutil
import tarfile
import zipfile
from pathlib import Path

import pytest

from scripts import check_package

pytestmark = pytest.mark.portable

ROOT = Path(__file__).parents[2]
PACKAGE_DATA = "muteinous/core/filtering/data/word_catalog"


def _expected() -> dict[str, bytes]:
    return {
        f"{PACKAGE_DATA}/{name}": (
            ROOT / "src/muteinous/core/filtering/data/word_catalog" / name
        ).read_bytes()
        for name in check_package.CATALOG_FILES
    }


def _wheel(path: Path, files: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, contents in files.items():
            archive.writestr(name, contents)
    return path


def _sdist(path: Path, files: dict[str, bytes]) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for name, contents in files.items():
            info = tarfile.TarInfo(f"muteinous-0.1.0/src/{name}")
            info.size = len(contents)
            archive.addfile(info, io.BytesIO(contents))
        info = tarfile.TarInfo("muteinous-0.1.0/PKG-INFO")
        archive.addfile(info, io.BytesIO(b""))
    return path


def _artifacts(tmp_path: Path) -> tuple[Path, Path]:
    files = _expected()
    return (
        _wheel(tmp_path / "pkg.whl", files),
        _sdist(tmp_path / "pkg.tar.gz", files),
    )


def test_accepts_complete_artifacts(tmp_path: Path) -> None:
    wheel, sdist = _artifacts(tmp_path)
    check_package.validate_catalog(wheel, sdist, ROOT)


@pytest.mark.parametrize("kind", ["wheel", "sdist"])
@pytest.mark.parametrize("failure", ["missing", "altered"])
def test_rejects_incomplete_or_altered_artifact(
    tmp_path: Path, kind: str, failure: str
) -> None:
    file = f"{PACKAGE_DATA}/catalog.json"
    invalid = _expected()
    if failure == "missing":
        del invalid[file]
    else:
        invalid[file] = b"altered"
    complete = _expected()
    wheel = _wheel(tmp_path / "pkg.whl", invalid if kind == "wheel" else complete)
    sdist = _sdist(tmp_path / "pkg.tar.gz", invalid if kind == "sdist" else complete)
    with pytest.raises(RuntimeError, match="missing|incorrect"):
        check_package.validate_catalog(wheel, sdist, ROOT)


def _root_copy(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    source = ROOT / "src/muteinous/core/filtering/data/word_catalog"
    target = root / "src/muteinous/core/filtering/data/word_catalog"
    shutil.copytree(source, target)
    return root


def test_rejects_repository_catalog_with_wrong_digest(tmp_path: Path) -> None:
    root = _root_copy(tmp_path)
    catalog = root / "src/muteinous/core/filtering/data/word_catalog/catalog.json"
    catalog.write_bytes(catalog.read_bytes() + b" ")
    wheel, sdist = _artifacts(tmp_path)

    with pytest.raises(RuntimeError, match="digest"):
        check_package.validate_catalog(wheel, sdist, root)


def test_rejects_notices_missing_upstream_credit(tmp_path: Path) -> None:
    root = _root_copy(tmp_path)
    notices = root / "src/muteinous/core/filtering/data/word_catalog/NOTICES.md"
    notices.write_text("Credits omitted.\n", encoding="utf-8")
    wheel, sdist = _artifacts(tmp_path)

    with pytest.raises(RuntimeError, match="do not name"):
        check_package.validate_catalog(wheel, sdist, root)
