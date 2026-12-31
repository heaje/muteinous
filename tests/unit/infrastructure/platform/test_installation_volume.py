from pathlib import Path

import pytest

from muteinous.infrastructure.platform.installation_volume import volume_problem

pytestmark = pytest.mark.portable


def test_tmp_path_volume_is_supported(tmp_path: Path) -> None:
    assert volume_problem(tmp_path) is None
