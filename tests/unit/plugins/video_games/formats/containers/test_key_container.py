from io import BytesIO

import pytest

from muteinous.plugins.video_games.formats.containers.key import read_key
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.key import build_key


def test_reads_normalized_names_and_skips_tilesets_and_empty_names() -> None:
    data = build_key(
        [b"DATA\\voices.bif"],
        [
            (0, 7, 0x1234, b"HELLO"),
            (0, 8, 0x1234, b""),
            (0, 9 | (1 << 14), 0x1234, b"NO"),
        ],
    )
    assert read_key(BytesIO(data), len(data)) == {
        "data/voices.bif": {7: ("HELLO", 0x1234)}
    }


@pytest.mark.parametrize("data", [b"wrong", b"KEY V1  "])
def test_rejects_wrong_or_truncated_header(data: bytes) -> None:
    with pytest.raises(MalformedFormat):
        read_key(BytesIO(data), len(data))


def test_conflicting_duplicate_resource_has_no_name() -> None:
    data = build_key(
        [b"data/voices.bif"],
        [(0, 2, 1, b"FIRST"), (0, 2, 1, b"OTHER")],
    )
    assert read_key(BytesIO(data), len(data)) == {"data/voices.bif": {}}


def test_table_count_limit_is_unsupported_but_out_of_range_table_is_malformed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from muteinous.plugins.video_games.formats.containers import key

    monkeypatch.setattr(key, "MAX_BIF_COUNT", 0)
    valid = build_key([b"data/voices.bif"], [])
    with pytest.raises(UnsupportedFormat, match="table count"):
        read_key(BytesIO(valid), len(valid))
    malformed = bytearray(valid)
    malformed[12:16] = (len(valid) + 1).to_bytes(4, "little")
    with pytest.raises(MalformedFormat):
        read_key(BytesIO(malformed), len(malformed))
