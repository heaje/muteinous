from pathlib import Path

import pytest

from muteinous.plugins.video_games.formats.audio.pak_copies import PakMod, PakModFile
from muteinous.plugins.video_games.formats.audio.pak_mod import write_pak_mod
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from tests.support.pak import PakFixtureEntry, build_pak


def test_patch_range_hash_mismatch_removes_staged_file(tmp_path: Path) -> None:
    source = tmp_path / "source.pak"
    source.write_bytes(build_pak((PakFixtureEntry("voice.ogg", b"OggS-original"),)))
    replacement = tmp_path / "replacement.ogg"
    replacement.write_bytes(b"OggS-replaced")
    staged = tmp_path / "staged.pak"
    mod = PakMod(
        "source.pak",
        "source_muteinous_999_P.pak",
        5,
        "../../../",
        (PakModFile("voice.ogg", "source.pak", b"not-the-original-digest", 0, 12),),
    )

    with pytest.raises(MalformedFormat, match="identity mismatch"):
        write_pak_mod(
            mod,
            lambda _name: source,
            {b"not-the-original-digest": replacement},
            staged,
            work=tmp_path / "work",
        )

    assert not staged.exists()
