from pathlib import Path

import pytest

from muteinous.infrastructure.platform.installation_volume import volume_problem

pytestmark = pytest.mark.portable


def test_tmp_path_volume_is_supported(tmp_path: Path) -> None:
    assert volume_problem(tmp_path) is None
    assert volume_problem(tmp_path / "not-created-yet" / "nested") is None


def test_tmpfs_is_not_supported_when_available() -> None:
    import sys

    if sys.platform != "linux":
        return
    path = Path("/dev/shm")
    if path.exists():
        assert volume_problem(path) is not None
