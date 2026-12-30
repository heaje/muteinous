from __future__ import annotations

import builtins
import os
import struct
import wave
from pathlib import Path
from typing import Any

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.infrastructure.tools.vgmstream import DecodedWave
from muteinous.plugins.video_games.formats.audio.decoded import (
    DecodedPCMReader,
    is_vgmstream_native_encoding,
)
from muteinous.plugins.video_games.formats.errors import MalformedFormat


@pytest.mark.parametrize(
    "encoding",
    [
        "wwise-vorbis",
        "fsb-ima-adpcm",
        "fmod-pcm",
        "unity-atrac9",
        "isb-ima-adpcm",
        "sead-pcm16",
    ],
)
def test_vgmstream_reader_encoding_prefixes(encoding: str) -> None:
    assert is_vgmstream_native_encoding(encoding)


@pytest.mark.parametrize(
    "encoding",
    ["wav-pcm-s16", "wav-extensible-pcm-s16", "ast-pcm16", "vorbis", "mp3"],
)
def test_non_vgmstream_encoding_does_not_match(encoding: str) -> None:
    assert not is_vgmstream_native_encoding(encoding)


def _wave(path: Path) -> DecodedWave:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(struct.pack("<hh", 1, -1))
    return DecodedWave(
        path,
        44,
        PCMFormat(8000, 1, "s16", 2, 0),
        None,
        "synthetic",
        "synthetic",
    )


def test_decoded_reader_takes_output_file_and_preserves_pcm(tmp_path: Path) -> None:
    decoded = _wave(tmp_path / "decoded.wav")
    reader = DecodedPCMReader(decoded, "synthetic")
    assert not decoded.path.exists()
    assert tuple(reader.blocks()) == (struct.pack("<hh", 1, -1),)
    reader.close()


def test_decoded_reader_falls_back_when_replace_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    decoded = _wave(tmp_path / "decoded.wav")
    replace = os.replace

    def fail_decoder_move(
        source: str | bytes | Path, destination: str | bytes | Path
    ) -> None:
        if isinstance(source, (str, Path)) and Path(source) == decoded.path:
            raise OSError("synthetic replace failure")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_decoder_move)
    reader = DecodedPCMReader(decoded, "synthetic")
    assert tuple(reader.blocks()) == (struct.pack("<hh", 1, -1),)
    reader.close()


def test_decoded_reader_restores_output_when_reopen_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    decoded = _wave(tmp_path / "decoded.wav")
    real_open = builtins.open
    fail_once = True

    def fail_reopen(file: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal fail_once
        if (
            fail_once
            and not decoded.path.exists()
            and isinstance(file, (str, Path))
            and Path(file).name.startswith("muteinous-pcm-")
        ):
            fail_once = False
            raise OSError("synthetic reopen failure")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fail_reopen)
    real_os_open = os.open

    def fail_os_reopen(file: Any, *args: Any, **kwargs: Any) -> int:
        nonlocal fail_once
        if (
            fail_once
            and not decoded.path.exists()
            and isinstance(file, (str, Path))
            and Path(file).name.startswith("muteinous-pcm-")
        ):
            fail_once = False
            raise OSError("synthetic reopen failure")
        return real_os_open(file, *args, **kwargs)

    monkeypatch.setattr(os, "open", fail_os_reopen)
    reader = DecodedPCMReader(decoded, "synthetic")
    assert not decoded.path.exists()
    assert tuple(reader.blocks()) == (struct.pack("<hh", 1, -1),)
    reader.close()


def test_decoded_reader_checks_truncation_after_data_offset(tmp_path: Path) -> None:
    decoded = _wave(tmp_path / "decoded.wav")
    decoded.path.write_bytes(decoded.path.read_bytes()[:47])
    with pytest.raises(MalformedFormat, match="truncated decoded PCM"):
        DecodedPCMReader(decoded, "synthetic")
