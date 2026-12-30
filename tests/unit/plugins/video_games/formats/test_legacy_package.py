from __future__ import annotations

import pytest

from muteinous.plugins.video_games.formats.containers.legacy_package import (
    parse_package,
    soundwave_export_classes,
    validate_audio_records,
)
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled
from tests.support.legacy_package import build_package


def test_parser_finds_soundwave_export_and_audio_record() -> None:
    fixture = build_package("OPUS", b"\x00\x00")
    package = parse_package(fixture.uasset)
    assert package is not None
    serial_offset, serial_size = package.soundwave_exports[0]
    rel = serial_offset - package.header_size
    body = fixture.uexp[rel : rel + serial_size]
    record = validate_audio_records(
        body,
        package.names,
        package.header_size,
        rel,
        len(fixture.uexp),
        0,
    )
    assert record.codec == "OPUS"
    assert record.chunks[0][0] == "uexp"


def test_audio_record_validation_observes_cancellation() -> None:
    fixture = build_package("OPUS", b"\x00\x00")
    package = parse_package(fixture.uasset)
    assert package is not None
    serial_offset, serial_size = package.soundwave_exports[0]
    rel = serial_offset - package.header_size
    body = fixture.uexp[rel : rel + serial_size]
    with pytest.raises(ReadCancelled):
        validate_audio_records(
            body,
            package.names,
            package.header_size,
            rel,
            len(fixture.uexp),
            0,
            cancelled=lambda: True,
        )


def test_audio_record_rejects_inconsistent_bulk_size() -> None:
    fixture = build_package("OPUS", b"\x00\x00", external=(b"\x01\x02",))
    package = parse_package(fixture.uasset)
    assert package is not None
    serial_offset, serial_size = package.soundwave_exports[0]
    rel = serial_offset - package.header_size
    body = fixture.uexp[rel : rel + serial_size]
    with pytest.raises(MalformedFormat):
        validate_audio_records(
            body,
            package.names,
            package.header_size,
            rel,
            len(fixture.uexp),
            1,
        )


def test_soundwave_export_probe_is_cancellable_and_ignores_unreadable_tables() -> None:
    fixture = build_package("OGG", b"\x00\x00")
    assert soundwave_export_classes(fixture.uasset) == ("SoundWave",)
    with pytest.raises(ReadCancelled):
        soundwave_export_classes(fixture.uasset, cancelled=lambda: True)
    damaged = bytearray(fixture.uasset)
    damaged[60:64] = (len(damaged) + 10).to_bytes(4, "little", signed=True)
    assert not soundwave_export_classes(bytes(damaged))
