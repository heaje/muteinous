import pytest

from muteinous.infrastructure.installation.survey import (
    GameStamp,
    StampedFile,
    deserialize_game_stamp,
    serialize_game_stamp,
)

pytestmark = pytest.mark.portable


def test_schema_one_round_trips_byte_identically() -> None:
    raw = b'{"programs":[],"schema":1,"sources":[]}'
    stamp = deserialize_game_stamp(raw)
    assert stamp.files is None
    assert serialize_game_stamp(stamp) == raw


def test_schema_two_accepts_odd_file_metadata_and_ignores_files_in_equality() -> None:
    stamp = GameStamp((), (), (StampedFile("odd\\udcff.name", 0, -1),))
    encoded = serialize_game_stamp(stamp)
    assert b'"schema":2' in encoded
    decoded = deserialize_game_stamp(encoded)
    assert decoded.files == stamp.files
    assert decoded == GameStamp((), ())
