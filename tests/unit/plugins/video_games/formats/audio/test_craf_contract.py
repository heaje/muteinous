from __future__ import annotations

import io
import struct
import zlib

import pytest

from muteinous.plugins.video_games.formats.audio.base import Sound
from muteinous.plugins.video_games.formats.audio.craf import craf_format
from muteinous.plugins.video_games.formats.audio.embedded import EmbeddedSound
from muteinous.plugins.video_games.formats.audio.sead import sead_format
from muteinous.plugins.video_games.formats.containers import craf as craf_container
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.audio_banks import sead_bank
from tests.support.craf import build_craf


def test_craf_lists_and_copies_raw_and_multichunk_banks() -> None:
    banks = [sead_bank(), sead_bank(b"mabf")]
    archive, positions = build_craf(
        [(banks[0], False), (banks[1], True)], chunk_size=24
    )
    fmt = craf_format(sead_format())
    listing = fmt.sounds
    assert listing is not None
    result = listing(io.BytesIO(archive), len(archive))
    assert [sound.offset for sound in result.sounds] == list(positions)
    assert [sound.key for sound in result.sounds] == [
        f"{position}::0" for position in positions
    ]
    assert fmt.copy_entry is not None
    for sound, bank in zip(result.sounds, banks, strict=True):
        assert isinstance(sound, EmbeddedSound)
        output = bytearray()
        view = io.BytesIO(archive[sound.offset : sound.offset + sound.size])
        fmt.copy_entry(view, sound.entry, output.extend)
        assert bytes(output) == bank


def test_craf_ignores_nonbank_zlib_and_stray_magic() -> None:
    archive = b"CRAF" + zlib.compress(b"not a bank") + b"sabf stray"
    listing = craf_format(sead_format()).sounds
    assert listing is not None
    assert listing(io.BytesIO(archive), len(archive)).sounds == ()


def test_craf_reports_incomplete_candidate_and_finds_later_bank() -> None:
    bank = sead_bank()
    valid, positions = build_craf([(bank, False)])
    archive = b"CRAF" + zlib.compress(b"sabf" + bytes(30))[:-3] + valid[4:]
    listing = craf_format(sead_format()).sounds
    assert listing is not None
    result = listing(io.BytesIO(archive), len(archive))
    problem = next(problem for problem in result.problems if problem.key == "4")
    assert isinstance(problem.error, MalformedFormat)
    assert any(sound.key.endswith("::0") for sound in result.sounds)
    assert positions


@pytest.mark.parametrize("compressed", [False, True])
def test_craf_finds_signature_crossing_search_boundary(
    monkeypatch: pytest.MonkeyPatch, compressed: bool
) -> None:
    bank = sead_bank()
    block = 64
    position = 4 + block - 2
    archive = (
        b"CRAF" + bytes(block - 2) + bank
        if not compressed
        else b"CRAF" + bytes(block - 10) + b"chunkhdr" + zlib.compress(bank)
    )
    monkeypatch.setattr(craf_container, "SEARCH_BLOCK", block)
    listing = craf_format(sead_format()).sounds
    assert listing is not None
    assert listing(io.BytesIO(archive), len(archive)).sounds[0].offset == position


def test_craf_cancellation_and_nonarchive_refusal() -> None:
    listing = craf_format(sead_format()).sounds
    assert listing is not None
    with pytest.raises(UnsupportedFormat):
        listing(io.BytesIO(b"not CRAF"), 8)
    with pytest.raises(ReadCancelled):
        listing(io.BytesIO(b"CRAF" + bytes(50)), 54, cancelled=lambda: True)


def test_craf_ignores_big_endian_raw_and_reports_oversized_compressed_bank() -> None:
    bank = bytearray(sead_bank())
    bank[6:8] = b"\x00\x01"
    archive, _ = build_craf([(bytes(bank), False)])
    oversized = bytearray(16)
    oversized[:4] = b"sabf"
    struct.pack_into("<I", oversized, 12, 2 * 1024**3 + 1)
    archive += zlib.compress(oversized)
    listing = craf_format(sead_format()).sounds
    assert listing is not None
    result = listing(io.BytesIO(archive), len(archive))
    assert result.sounds == ()
    problem = next(problem for problem in result.problems if problem.key)
    assert isinstance(problem.error, UnsupportedFormat)
    assert "limit" in str(problem.error)


def test_craf_copy_rejects_wrong_entry_type() -> None:
    fmt = craf_format(sead_format())
    assert fmt.copy_entry is not None
    with pytest.raises(MalformedFormat):
        fmt.copy_entry(io.BytesIO(), Sound("x", 0, 0), lambda _: None)
