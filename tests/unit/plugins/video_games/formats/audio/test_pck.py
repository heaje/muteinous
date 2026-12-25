from __future__ import annotations

import io

import pytest

from muteinous.plugins.video_games.formats.audio.pck import PackageEntry, read_package
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.wwise_packages import build_package


def test_lists_package_entries_with_absolute_offsets_and_u64_external_id() -> None:
    package = build_package(
        banks=((11, 0, 1),),
        streams=((22, 0, 2),),
        externals=((0x1234567889ABCDEF, 0, 3),),
        block_size=4,
    )

    entries = read_package(io.BytesIO(package), len(package))

    assert entries == (
        PackageEntry("bank", "English", 11, 132, 1),
        PackageEntry("stream", "English", 22, 136, 1),
        PackageEntry("external", "English", 0x1234567889ABCDEF, 140, 1),
    )


def test_rejects_non_akpk_magic_and_truncated_index() -> None:
    with pytest.raises(UnsupportedFormat):
        read_package(io.BytesIO(b"x"), 1)
    with pytest.raises(MalformedFormat):
        read_package(io.BytesIO(b"AKPK"), 4)
    with pytest.raises(UnsupportedFormat):
        read_package(io.BytesIO(b"NOPE" + bytes(24)), 28)
    package = build_package(banks=((1, 0, 1),))
    with pytest.raises(MalformedFormat):
        read_package(io.BytesIO(package[:-1]), len(package) - 1)


def test_rejects_out_of_range_entries_and_unknown_languages() -> None:
    package = bytearray(build_package(banks=((1, 0, 1),)))
    # First bank row start block at table row field offset 28 + language map + 16.
    language_size = int.from_bytes(package[12:16], "little")
    row = 28 + language_size + 4
    package[row + 12 : row + 16] = (0xFFFFFFFF).to_bytes(4, "little")
    with pytest.raises(MalformedFormat):
        read_package(io.BytesIO(package), len(package))

    unknown_language_package = build_package(banks=((1, 9, 1),))
    with pytest.raises(MalformedFormat):
        read_package(
            io.BytesIO(unknown_language_package), len(unknown_language_package)
        )


def test_rejects_duplicate_identity_and_honors_cancellation() -> None:
    package = build_package(banks=((7, 0, 1), (7, 0, 2)))
    with pytest.raises(MalformedFormat):
        read_package(io.BytesIO(package), len(package))
    with pytest.raises(ReadCancelled):
        read_package(
            io.BytesIO(build_package()), len(build_package()), cancelled=lambda: True
        )


def test_lists_more_than_four_thousand_entries() -> None:
    package = build_package(banks=tuple((file_id, 0, 1) for file_id in range(4001)))

    entries = read_package(io.BytesIO(package), len(package))

    assert len(entries) == 4001
    assert entries[0].file_id == 0
    assert entries[-1].file_id == 4000
