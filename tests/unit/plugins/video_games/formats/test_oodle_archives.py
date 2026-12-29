from __future__ import annotations

import io
import struct
import sys
import zlib
from contextlib import contextmanager
from types import ModuleType
from typing import BinaryIO, Iterator

import pytest

from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    OpenVolume,
    SoundListing,
)
from muteinous.plugins.video_games.formats.audio.iostore import iostore_format
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.iostore import IoStoreFixtureEntry, build_iostore


def _fake_oodle(monkeypatch: pytest.MonkeyPatch, output: bytes | None = None) -> None:
    module = ModuleType("muteinous_oozextract")

    def decompress(data: bytes, output_size: int) -> bytes:
        return output if output is not None else zlib.decompress(data)

    setattr(module, "decompress", decompress)
    monkeypatch.setitem(sys.modules, module.__name__, module)


def _wav(data: bytes = b"\x01\x02") -> bytes:
    fmt = struct.pack("<HHIIHH", 1, 1, 8000, 8000, 1, 8)
    body = b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt
    body += b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _listing(
    toc: bytes, volumes: dict[int, bytes]
) -> tuple[AudioFormat, SoundListing, OpenVolume]:
    @contextmanager
    def open_volume(index: int) -> Iterator[tuple[BinaryIO, int]]:
        yield io.BytesIO(volumes[index]), len(volumes[index])

    fmt = iostore_format((WAV_FORMAT,))
    assert fmt.sounds is not None
    return fmt, fmt.sounds(io.BytesIO(toc), len(toc), volumes=open_volume), open_volume


def test_iostore_oodle_absence_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "muteinous_oozextract", None)
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("voice.wav", _wav()),),
        method="Oodle",
        compressor=zlib.compress,
    )
    _fmt, listing, _open_volume = _listing(toc, volumes)
    assert listing.problems
    assert isinstance(listing.problems[0].error, UnsupportedFormat)
    assert "pak" not in str(listing.problems[0].error).casefold()


def test_fake_oodle_reads_iostore_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _wav(b"\x01\x02")
    _fake_oodle(monkeypatch)
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("voice.wav", payload),),
        method="Oodle",
        compressor=zlib.compress,
    )
    fmt, listing, open_volume = _listing(toc, volumes)
    assert listing.sounds[0].size == len(payload)
    copied = bytearray()
    with open_volume(0) as (source, _size):
        assert fmt.copy_entry is not None
        fmt.copy_entry(source, listing.sounds[0], copied.extend)
    assert bytes(copied) == payload


def test_iostore_rejects_same_size_wrong_oodle_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _wav(b"\x01\x02")
    wrong = _wav(b"\x03\x04")
    _fake_oodle(monkeypatch, wrong)
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("voice.wav", payload),),
        method="Oodle",
        compressor=zlib.compress,
    )
    fmt, listing, open_volume = _listing(toc, volumes)
    with (
        open_volume(0) as (source, _size),
        pytest.raises(MalformedFormat, match="hash"),
    ):
        assert fmt.copy_entry is not None
        fmt.copy_entry(source, listing.sounds[0], lambda _data: None)
