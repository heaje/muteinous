from pathlib import PurePosixPath

import pytest

from muteinous.plugins.video_games.formats.audio.archive_claims import suffix


@pytest.mark.parametrize(
    "name",
    (
        "a.tar.gz",
        ".hidden",
        "..hidden.wav",
        "..hidden",
        "...a",
        ".a.b",
        "...",
        "a.",
        "a..",
        "..",
        ".",
        "",
        "/",
        "dir.x/file",
        "file.wav/",
        "a.b/.",
        "a//b.WAV",
        "a/./b.wav",
        "//a.b///",
    ),
)
def test_suffix_matches_pure_posix_path(name: str) -> None:
    assert suffix(name) == PurePosixPath(name).suffix.casefold()
