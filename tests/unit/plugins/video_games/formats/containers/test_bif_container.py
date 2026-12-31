import io

import pytest

from muteinous.plugins.video_games.formats.containers.bif import read_bif
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
)
from tests.support.bif import build_bif


def test_reads_file_records_and_masks_locator() -> None:
    archive = build_bif([(0x4007, b"data", 4)])
    entries = read_bif(io.BytesIO(archive), len(archive))
    assert [(entry.index, entry.size, entry.resource_type) for entry in entries] == [
        (7, 4, 4)
    ]


@pytest.mark.parametrize("signature", [b"BIF V1.0", b"BIFCV1.0"])
def test_plain_reader_rejects_compressed_variants_as_unknown(signature: bytes) -> None:
    with pytest.raises(MalformedFormat, match="Unknown BIF signature"):
        read_bif(io.BytesIO(signature + b"\0" * 12), 20)


@pytest.mark.parametrize(
    "archive",
    [
        b"bad!" + b"\0" * 16,
        b"BIFFV1  " + b"\x01\0\0\0" + b"\0" * 8,
        build_bif([(1, b"x", 4), (0x4001, b"y", 4)]),
        b"BIFFV1  " + (0x4001).to_bytes(4, "little") + b"\0" * 8,
        b"BIFFV1  "
        + (1).to_bytes(4, "little")
        + b"\0" * 4
        + (20).to_bytes(4, "little")
        + (35).to_bytes(4, "little")
        + (2).to_bytes(4, "little")
        + (4).to_bytes(2, "little")
        + b"\0" * 2,
    ],
)
def test_rejects_malformed_header_table_and_duplicate_indices(archive: bytes) -> None:
    with pytest.raises(MalformedFormat):
        read_bif(io.BytesIO(archive), len(archive))


def test_cancellation() -> None:
    archive = build_bif([(0, b"x", 4)])
    with pytest.raises(ReadCancelled):
        read_bif(io.BytesIO(archive), len(archive), cancelled=lambda: True)
