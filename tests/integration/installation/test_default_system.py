from __future__ import annotations

import sys
from pathlib import Path

import pytest

from muteinous.infrastructure.installation import Installer

from .helpers import make_plan


@pytest.mark.skipif(sys.platform != "win32", reason="requires the real Windows system")
def test_default_windows_system_applies_and_restores_synthetic_game(
    tmp_path: Path,
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    plan = make_plan(game, tmp_path / "stage")
    installer = Installer(tmp_path / "app")

    applied = installer.apply(game, plan)

    assert applied.state.value == "INSTALLED"
    assert applied.warnings == ()
    restored = installer.restore(game)
    assert restored.complete
    assert restored.status.state.value == "RESTORED"
    assert (game / "audio" / "original.bin").read_bytes() == b"verified original bytes"
    assert not (game / "mods" / "new" / "new-mod.bin").exists()
