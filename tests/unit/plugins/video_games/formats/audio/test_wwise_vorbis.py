"""Contracts for packet-preserving Wwise Vorbis edits."""

from __future__ import annotations

import io
import os
import struct
from pathlib import Path

import numpy as np
import pytest

import muteinous.plugins.video_games.formats.audio.wwise_vorbis as vorbis
from muteinous.core.audio.pcm import CensorSpan
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio.wwise_vorbis import (
    _decoded_piece_is_silent,
    censored_vorbis_blocks,
    read_vorbis_layout,
    verify_decoded,
    verify_silenced_bytes,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.wwise import stand_in_provider
from tests.support.wwise_vorbis import build_vorbis_wem, packet_pairs

pytestmark = pytest.mark.portable

_REAL = os.environ.get("MUTEINOUS_VGMSTREAM")
_BACKENDS = ("stand-in", "real") if _REAL else ("stand-in",)


def test_float_negative_zero_is_silent_but_tiny_float_is_not() -> None:
    assert _decoded_piece_is_silent(struct.pack("<f", -0.0), "f32")
    assert not _decoded_piece_is_silent(struct.pack("<f", 1e-30), "f32")


def _instruction() -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("content", "segment"),
        AudioStyle.SILENCE,
        0.0,
        "linear",
        (CensorSpan(0.012, 0.012, 0.024, 0.024),),
    )


def _bytes(data: bytes, instruction: AudioInstruction | None = None) -> bytes:
    return b"".join(
        censored_vorbis_blocks(
            io.BytesIO(data), 0, len(data), instruction or _instruction()
        )
    )


def _decoder(backend: str) -> VgmstreamDecoder:
    if backend == "stand-in":
        return stand_in_provider()()
    assert _REAL is not None
    return VgmstreamDecoder((_REAL,))


def _peak_in_cut(
    source: Path, decoder: VgmstreamDecoder, channels: int, directory: Path
) -> int:
    directory.mkdir()
    decoded = decoder.decode(source, directory)
    first, last = 576, 1152
    representation = decoded.pcm.representation
    width = decoded.pcm.width
    with decoded.path.open("rb") as stream:
        stream.seek(decoded.data_offset + first * channels * width)
        raw = stream.read((last - first) * channels * width)
    if representation == "s16":
        samples = np.frombuffer(raw, dtype="<i2").astype(np.int64)
        return int(np.max(np.abs(samples), initial=0))
    if representation == "s24":
        samples = np.frombuffer(
            b"".join(
                raw[index : index + 3] + (b"\xff" if raw[index + 2] & 0x80 else b"\0")
                for index in range(0, len(raw), 3)
            ),
            dtype="<i4",
        )
        return int(np.max(np.abs(samples), initial=0) >> 8)
    if representation == "s32":
        samples = np.frombuffer(raw, dtype="<i4").astype(np.int64)
        return int(np.max(np.abs(samples), initial=0) >> 16)
    samples = np.frombuffer(raw, dtype="<f4")
    return int(np.max(np.abs(np.clip(samples * 32768, -32768, 32767)), initial=0))


def test_layout_and_silencing_changes_only_selected_payloads() -> None:
    data = build_vorbis_wem()
    layout = read_vorbis_layout(io.BytesIO(data), 0, len(data))
    assert (layout.channels, layout.rate, layout.frames) == (1, 48000, 4032)
    assert layout.blocksizes == (256, 2048)
    result = _bytes(data)
    assert len(result) == len(data)
    pairs = packet_pairs(data)
    changed = [
        index
        for index, (left, right) in enumerate(zip(data, result, strict=True))
        if left != right
    ]
    assert changed
    assert all(
        any(start <= index < start + size for start, size in pairs) for index in changed
    )


def test_packet_crossing_64k_window_is_silenced_and_verified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    modes = (0, 1, 0, 1, 0, 1, 0, 1) * 200
    base = build_vorbis_wem(modes=modes)
    base_layout = read_vorbis_layout(io.BytesIO(base), 0, len(base))
    first_packet = int(base_layout.offsets[0])
    shift = next(
        amount
        for amount in range(42)
        if 0 < (65536 - first_packet - 8 - amount) % 42 < 40
    )
    data = build_vorbis_wem(modes=modes, extra_chunks=((b"JUNK", bytes(shift)),))
    layout = read_vorbis_layout(io.BytesIO(data), 0, len(data))
    packet_index, packet_start = next(
        (index, int(start))
        for index, start in enumerate(layout.offsets)
        if int(start) < 65536 < int(start) + int(layout.sizes[index])
    )
    monkeypatch.setattr(vorbis, "_selection", lambda *_args: {packet_index})
    instruction = _instruction()
    original = io.BytesIO(data)
    result = b"".join(censored_vorbis_blocks(original, 0, len(data), instruction))
    assert (
        result[packet_start : packet_start + layout.sizes[packet_index]]
        != data[packet_start : packet_start + layout.sizes[packet_index]]
    )
    verify_silenced_bytes(
        io.BytesIO(data),
        0,
        io.BytesIO(result),
        0,
        len(data),
        layout,
        instruction,
    )


def test_byte_verification_full_prefetch_and_failures() -> None:
    data = build_vorbis_wem()
    result = _bytes(data)
    layout = read_vorbis_layout(io.BytesIO(data), 0, len(data))
    verify_silenced_bytes(
        io.BytesIO(data), 0, io.BytesIO(result), 0, len(data), layout, _instruction()
    )
    verify_silenced_bytes(
        io.BytesIO(data),
        0,
        io.BytesIO(result),
        0,
        len(data) - 7,
        layout,
        _instruction(),
    )
    changed = bytearray(result)
    changed[0] ^= 1
    with pytest.raises(MalformedFormat):
        verify_silenced_bytes(
            io.BytesIO(data),
            0,
            io.BytesIO(changed),
            0,
            len(data),
            layout,
            _instruction(),
        )
    changed = bytearray(result)
    pairs = packet_pairs(data)
    selected = pairs[1]
    changed[selected[0] + 1] ^= 1
    with pytest.raises(MalformedFormat):
        verify_silenced_bytes(
            io.BytesIO(data),
            0,
            io.BytesIO(changed),
            0,
            len(data),
            layout,
            _instruction(),
        )


def test_non_silence_is_unsupported() -> None:
    instruction = _instruction()
    instruction = AudioInstruction(
        instruction.segment_key,
        AudioStyle.BEEP,
        instruction.fade,
        instruction.curve,
        instruction.cuts,
    )
    data = build_vorbis_wem()
    with pytest.raises(UnsupportedFormat):
        list(censored_vorbis_blocks(io.BytesIO(data), 0, len(data), instruction))


@pytest.mark.parametrize("channels", [1, 2])
@pytest.mark.parametrize("backend", _BACKENDS)
def test_decoded_censorship_and_defeated_packet(
    tmp_path: Path, channels: int, backend: str
) -> None:
    data = build_vorbis_wem(channels=channels)
    original, censored = tmp_path / "original.wem", tmp_path / "censored.wem"
    original.write_bytes(data)
    censored_bytes = bytearray(_bytes(data))
    censored.write_bytes(censored_bytes)
    layout = read_vorbis_layout(io.BytesIO(data), 0, len(data))
    decoder = _decoder(backend)
    before_peak = _peak_in_cut(original, decoder, channels, tmp_path / "measure-before")
    after_peak = _peak_in_cut(censored, decoder, channels, tmp_path / "measure-after")
    assert before_peak > 100
    assert after_peak == 0
    verify_decoded(original, censored, layout, _instruction(), decoder)

    # Restore one selected payload while leaving the other selected packet silent.
    first, packet_size = packet_pairs(data)[1]
    censored_bytes[first : first + packet_size] = data[first : first + packet_size]
    censored.write_bytes(censored_bytes)
    with pytest.raises(MalformedFormat):
        verify_decoded(original, censored, layout, _instruction(), decoder)


@pytest.mark.parametrize(
    "mutation",
    [
        "fmt",
        "blocks",
        "setup",
        "packet",
        "modified",
        "mode",
        "frames",
        "vorb",
        "meta",
        "rifx",
    ],
)
def test_refuses_unsupported_or_malformed_layouts(mutation: str) -> None:
    data = bytearray(
        build_vorbis_wem((0, 1, 2)) if mutation == "mode" else build_vorbis_wem()
    )
    if mutation == "fmt":
        struct.pack_into("<I", data, 16, 0x41)
    elif mutation == "blocks":
        fmt = data.index(b"fmt ") + 8
        data[fmt + 0x41] = data[fmt + 0x40]
    elif mutation == "setup":
        fmt = data.index(b"fmt ") + 8
        struct.pack_into(
            "<I", data, fmt + 0x2C, struct.unpack_from("<I", data, fmt + 0x2C)[0] + 1
        )
    elif mutation == "packet":
        packet_offset = packet_pairs(bytes(data))[0][0]
        struct.pack_into("<H", data, packet_offset - 2, 0xFFFF)
    elif mutation == "modified":
        for packet_offset, _ in packet_pairs(bytes(data)):
            data[packet_offset] &= 0xFE
    elif mutation == "mode":
        packet_offset, _ = packet_pairs(bytes(data))[-1]
        data[packet_offset] = (data[packet_offset] & 0xFC) | 0x03
    elif mutation == "frames":
        fmt = data.index(b"fmt ") + 8
        struct.pack_into("<I", data, fmt + 0x18, 10000)
    elif mutation in {"vorb", "meta"}:
        data = bytearray(build_vorbis_wem(extra_chunks=((mutation.encode(), b"x"),)))
    else:
        data[:4] = b"RIFX"
    with pytest.raises((MalformedFormat, UnsupportedFormat)):
        read_vorbis_layout(io.BytesIO(data), 0, len(data))
