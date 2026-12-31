import io
import wave
from collections.abc import Callable

import pytest

from muteinous.plugins.video_games.formats.audio.bif import bif_format
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.containers.bif_compressed import (
    DecompressedBIF,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.bif import (
    build_bif,
    build_block_compressed_bif,
    build_compressed_bif,
)


def _wav() -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(b"\0\0" * 20)
    return stream.getvalue()


def test_lists_and_opens_audio_by_content_and_reports_only_wav_type() -> None:
    wav = _wav()
    archive = build_bif([(12, wav, 99), (4, b"not wav", 4), (5, b"ignored", 3)])
    fmt = bif_format(audio_formats())
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert [sound.key for sound in listing.sounds] == ["12"]
    assert [problem.key for problem in listing.problems] == ["4"]
    assert fmt.open_sound is not None
    with fmt.open_sound(io.BytesIO(wav), listing.sounds[0]) as reader:
        assert reader.info.frames == 20


@pytest.mark.parametrize("builder", [build_compressed_bif, build_block_compressed_bif])
def test_compressed_variants_list_and_open_audio(
    builder: Callable[[list[tuple[int, bytes, int]]], bytes],
) -> None:
    wav = _wav()
    archive = builder([(12, wav, 99), (4, b"not wav", 4), (5, b"ignored", 3)])
    fmt = bif_format(audio_formats())
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert [sound.key for sound in listing.sounds] == ["12"]
    assert [problem.key for problem in listing.problems] == ["4"]
    assert listing.release is not None
    assert fmt.open_sound is not None
    with fmt.open_sound(io.BytesIO(b"ignored"), listing.sounds[0]) as reader:
        assert reader.info.frames == 20
    listing.release()


@pytest.mark.parametrize("builder", [build_compressed_bif, build_block_compressed_bif])
@pytest.mark.parametrize("damage", ["truncated", "corrupt", "mismatch"])
def test_compressed_damage_is_malformed(
    builder: Callable[[list[tuple[int, bytes, int]]], bytes], damage: str
) -> None:
    archive = builder([(12, _wav(), 99)])
    if damage == "truncated":
        archive = archive[:-2]
    elif damage == "corrupt":
        archive = archive[:-1] + bytes([archive[-1] ^ 0xFF])
    else:
        damaged = bytearray(archive)
        damaged[8:12] = (100).to_bytes(4, "little")
        archive = bytes(damaged)
    fmt = bif_format(audio_formats())
    assert fmt.sounds is not None
    with pytest.raises(MalformedFormat):
        fmt.sounds(io.BytesIO(archive), len(archive))


def test_compressed_declared_limit_and_cancellation() -> None:
    archive = (
        b"BIF V1.0"
        + (1).to_bytes(4, "little")
        + b"x"
        + (0x80000001).to_bytes(4, "little")
        + (1).to_bytes(4, "little")
        + b"x"
    )
    with pytest.raises(UnsupportedFormat):
        DecompressedBIF(io.BytesIO(archive), len(archive), 0x80000000)
    valid = build_compressed_bif([(1, _wav(), 99)])
    with pytest.raises(ReadCancelled):
        DecompressedBIF(io.BytesIO(valid), len(valid), 1024, lambda: True).finish()
