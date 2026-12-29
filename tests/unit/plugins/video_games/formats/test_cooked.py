from __future__ import annotations

import struct

import pytest

from muteinous.plugins.video_games.formats.containers.cooked import (
    parse_package,
    parse_soundwave,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.iostore import build_cooked_soundwave


@pytest.mark.parametrize(
    ("layout", "padding"),
    ((44, False), (52, False), (52, True)),
)
def test_cooked_soundwave_layouts_parse(layout: int, padding: bool) -> None:
    package_bytes, bulk = build_cooked_soundwave(layout=layout, bulk_padding=padding)
    package = parse_package(package_bytes)
    assert package is not None
    assert package.names == ("BINKA",)
    audio = parse_soundwave(package_bytes, package)
    assert audio.inline
    assert audio.bulk_size == len(bulk)
    assert audio.bulk_offsets == ((0, len(bulk)),)


def test_cooked_soundwave_rejects_corrupt_audio_tail() -> None:
    package_bytes, _bulk = build_cooked_soundwave()
    package = parse_package(package_bytes)
    assert package is not None
    corrupted = bytearray(package_bytes)
    export_start = package.header_size + (
        package.exports[0][0]
        if package.layout == 52
        else package.exports[0][0] - package.cooked_header_size
    )
    struct.pack_into("<i", corrupted, export_start, 0)
    with pytest.raises(MalformedFormat, match="cooked audio record"):
        parse_soundwave(bytes(corrupted), package)


def test_cooked_soundwave_requires_supported_codec_name() -> None:
    package_bytes, _bulk = build_cooked_soundwave(codec="OPUS")
    package = parse_package(package_bytes)
    assert package is not None
    with pytest.raises(UnsupportedFormat, match="BINKA"):
        parse_soundwave(package_bytes, package)


def test_cooked_soundwave_rejects_more_than_two_channels() -> None:
    package_bytes, _bulk = build_cooked_soundwave(channels=3)
    package = parse_package(package_bytes)
    assert package is not None
    with pytest.raises(UnsupportedFormat, match="mono or stereo"):
        parse_soundwave(package_bytes, package)


@pytest.mark.parametrize("sample_rate", (1 << 31, 0xFFFFFFFF))
def test_cooked_soundwave_rejects_unrepresentable_sample_rate(
    sample_rate: int,
) -> None:
    package_bytes, _bulk = build_cooked_soundwave(sample_rate=sample_rate)
    package = parse_package(package_bytes)
    assert package is not None
    with pytest.raises(MalformedFormat, match="Bink Audio stream header"):
        parse_soundwave(package_bytes, package)


def test_cooked_soundwave_rejects_multiple_exports() -> None:
    package_bytes, _bulk = build_cooked_soundwave(duplicate_export=True)
    package = parse_package(package_bytes)
    assert package is not None
    with pytest.raises(UnsupportedFormat, match="multiple SoundWave"):
        parse_soundwave(package_bytes, package)


def test_cooked_soundwave_accepts_contiguous_bulk_chunks() -> None:
    package_bytes, bulk = build_cooked_soundwave(layout=52, bulk_chunks=2)
    package = parse_package(package_bytes)
    assert package is not None
    audio = parse_soundwave(package_bytes, package)
    assert audio.bulk_size == len(bulk)
    assert len(audio.bulk_offsets) == 2
