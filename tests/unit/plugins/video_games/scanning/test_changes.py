from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from muteinous.plugins.video_games.scanning.changes import could_hold_speech
from tests.support.scanning import FAKE_FORMAT

pytestmark = pytest.mark.portable


def test_unstable_unrecognized_file_is_ignored_but_claimed_file_is_reported(
    tmp_path: Path,
) -> None:
    def changing_matcher(claimed: bool) -> Callable[[bytes], bool]:
        def matches_head(_head: bytes) -> bool:
            with path.open("ab") as changed:
                changed.write(b"changed")
            return claimed

        return matches_head

    path = tmp_path / "save.log"
    path.write_bytes(b"unrecognized")
    fmt = replace(
        FAKE_FORMAT,
        suffixes=frozenset({".wav"}),
        matches_head=changing_matcher(False),
    )
    assert not could_hold_speech(tmp_path, path.relative_to(tmp_path), (fmt,), set())

    path = tmp_path / "audio.wav"
    path.write_bytes(b"recognized")
    fmt = replace(fmt, matches_head=changing_matcher(True))
    assert could_hold_speech(tmp_path, path.relative_to(tmp_path), (fmt,), set())
