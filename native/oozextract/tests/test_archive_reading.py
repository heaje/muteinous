from __future__ import annotations

import io
import struct
from contextlib import contextmanager
from typing import BinaryIO, Iterator

from oodle_streams import mermaid_periodic

from muteinous.plugins.video_games.formats.audio.iostore import iostore_format
from muteinous.plugins.video_games.formats.audio.pak import pak_format
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.containers.pak import (
    copy_entry as copy_pak_entry,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    read_directory as read_pak_directory,
)
from tests.support.iostore import IoStoreFixtureEntry, build_iostore
from tests.support.pak import PakFixtureEntry, build_pak


def _periodic_wav() -> bytes:
    fmt = struct.pack("<HHIIHH", 1, 1, 8000, 8000, 1, 8)
    pcm = bytes(index % 16 for index in range(20_000))
    body = b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt
    body += b"data" + struct.pack("<I", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


def test_real_mermaid_pak_blocks_are_read_by_adapter() -> None:
    wav = _periodic_wav()
    pak = build_pak(
        (
            PakFixtureEntry(
                "voice.wav",
                wav,
                "Oodle",
                4096,
                compressor=lambda block: mermaid_periodic(block, 16),
            ),
        ),
        version=8,
    )
    pak_stream = io.BytesIO(pak)
    pak_directory = read_pak_directory(pak_stream, len(pak))
    pak_audio = bytearray()
    copy_pak_entry(
        pak_stream, pak_directory, pak_directory.entries[0], pak_audio.extend
    )
    assert bytes(pak_audio) == wav

    fmt = pak_format((WAV_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(pak_stream, len(pak), volumes=None)
    assert len(listing.sounds) == 1
    sound = listing.sounds[0]
    copied = bytearray()
    assert fmt.copy_entry is not None
    fmt.copy_entry(pak_stream, sound, copied.extend)
    assert bytes(copied) == wav


def test_real_mermaid_iostore_blocks_are_read_by_adapter() -> None:
    wav = _periodic_wav()
    toc, volume_data = build_iostore(
        (IoStoreFixtureEntry("voice.wav", wav),),
        method="Oodle",
        compressor=lambda block: mermaid_periodic(block, 16),
        block_size=4096,
    )

    @contextmanager
    def volumes(index: int) -> Iterator[tuple[BinaryIO, int]]:
        data = volume_data[index]
        yield io.BytesIO(data), len(data)

    fmt = iostore_format((WAV_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(toc), len(toc), volumes=volumes)
    assert len(listing.sounds) == 1
    sound = listing.sounds[0]
    copied = bytearray()
    assert fmt.copy_entry is not None
    with volumes(0) as (source, _size):
        fmt.copy_entry(source, sound, copied.extend)
    assert bytes(copied) == wav

    assert fmt.open_sound is not None
    with volumes(0) as (source, _size), fmt.open_sound(source, sound) as reader:
        assert b"".join(reader.blocks()) == bytes(index % 16 for index in range(20_000))
