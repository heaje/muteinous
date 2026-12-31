from pathlib import Path

import pytest

from muteinous.plugins.video_games.formats.containers.p3a import (
    copy_entry,
    read_p3a,
)
from muteinous.plugins.video_games.formats.containers.p3a_writer import (
    write_p3a,
    xxh64,
)
from muteinous.plugins.video_games.formats.errors import (
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.p3a import build_p3a

pytestmark = pytest.mark.portable


def test_xxh64_vectors_and_reference() -> None:
    assert xxh64(b"") == 0xEF46DB3751D8E999
    assert xxh64(b"a") == 0xD24EC4F1A98C6E5B
    assert xxh64(b"abc") == 0x44BC2CF5AD770999
    from tests.support.p3a import xxh64 as reference

    for size in (3, 4, 7, 8, 31, 32, 33, 100_003):
        data = bytes(index % 251 for index in range(size))
        assert xxh64(data) == reference(data)


def test_write_matches_builder_and_reads(tmp_path: Path) -> None:
    contents = {"z/empty": b"", "a/file": b"alpha", "m": b"omega" * 20}
    sources: dict[str, Path] = {}
    for name, data in contents.items():
        source = tmp_path / f"source-{len(sources)}"
        source.write_bytes(data)
        sources[name] = source
    output = tmp_path / "archive.p3a"
    write_p3a(output, [(name, sources[name]) for name in ("z/empty", "m", "a/file")])
    expected = build_p3a([(name, contents[name], 0) for name in sorted(contents)])
    assert output.read_bytes() == expected
    with output.open("rb") as stream:
        directory = read_p3a(stream, output.stat().st_size)
        assert directory.version == 1200
        assert not directory.problems
        for entry in directory.entries:
            result = bytearray()
            copy_entry(
                stream,
                directory,
                entry,
                result.extend,
                max_compressed_bytes=1_000_000,
            )
            assert bytes(result) == contents[entry.name]


@pytest.mark.parametrize(
    "names",
    [
        [("../x", b"a")],
        [("x" * 256, b"a")],
        [("A", b"a"), ("a", b"b")],
        [],
    ],
)
def test_refusals_leave_no_file(tmp_path: Path, names: list[tuple[str, bytes]]) -> None:
    entries = []
    for index, (name, data) in enumerate(names):
        source = tmp_path / f"source-{index}"
        source.write_bytes(data)
        entries.append((name, source))
    output = tmp_path / "archive.p3a"
    with pytest.raises(UnsupportedFormat):
        write_p3a(output, entries)
    assert not output.exists()


def test_existing_destination_and_cancellation(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.write_bytes(b"content")
    output = tmp_path / "archive.p3a"
    output.write_bytes(b"preserve")
    with pytest.raises(FileExistsError):
        write_p3a(output, [("entry", source)])
    assert output.read_bytes() == b"preserve"

    output.unlink()
    with pytest.raises(ReadCancelled):
        write_p3a(output, [("entry", source)], cancelled=lambda: True)
    assert not output.exists()
