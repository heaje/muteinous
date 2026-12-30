"""Reader changes require an explicit revision decision."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
# If a merge conflicts here and both sides raised READER_REVISION, raise it above main's.
PINNED_DIGEST = "b8276093a2ee2926742bc052b7a772979aaa89ae65305d3a0f310e745cdc9482"


def test_reader_sources_are_pinned() -> None:
    paths = sorted(
        (
            *(ROOT / "src/muteinous/plugins/video_games/formats").rglob("*.py"),
            *(
                ROOT / "src/muteinous/plugins/video_games/scanning" / f"{name}.py"
                for name in ("inventory", "job", "readers", "reuse", "volumes")
            ),
            ROOT / "src/muteinous/core/audio/pcm.py",
            ROOT / "src/muteinous/infrastructure/tools/vgmstream.py",
        ),
        key=lambda path: path.relative_to(ROOT).as_posix(),
    )
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(b"\n")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    actual = digest.hexdigest()
    assert actual == PINNED_DIGEST, (
        "Reader code changed; if a scan of unchanged files could now report "
        "anything differently (including decoded samples), raise READER_REVISION "
        "in supported.py; either way, update the pinned digest to "
        f"{actual}."
    )
