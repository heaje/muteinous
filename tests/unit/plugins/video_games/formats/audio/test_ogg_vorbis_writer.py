"""Contract checks for packet-preserving Vorbis censorship."""

from __future__ import annotations

import io
import struct
from fractions import Fraction
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio import ogg_vorbis_writer
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT, ogg_checksum
from muteinous.plugins.video_games.formats.audio.ogg_vorbis_writer import (
    write_censored_vorbis,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.vorbis import synthetic_vorbis

pytestmark = pytest.mark.portable


def _info(data: bytes) -> PCMFormat:
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        return reader.info
    finally:
        reader.close()


def _decode(data: bytes) -> np.ndarray:
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        return np.frombuffer(b"".join(reader.blocks()), dtype="<f4").reshape(
            -1, reader.info.channels
        )
    finally:
        reader.close()


def _instruction(
    info: PCMFormat,
    cuts: tuple[CensorSpan, ...],
    style: AudioStyle = AudioStyle.SILENCE,
) -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("content", "segment"), style, 0.0, "cosine", cuts
    )


def _run(
    tmp_path: Path,
    data: bytes,
    cuts: tuple[CensorSpan, ...],
    style: AudioStyle = AudioStyle.SILENCE,
) -> tuple[Path, Path, PCMFormat, SourceFingerprint]:
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(data)
    info = _info(data)
    result = write_censored_vorbis(
        source,
        staged,
        _instruction(info, cuts, style),
        fingerprint=fingerprint_file(source),
        pcm=info,
    )
    return source, staged, info, result


def _header_packets(data: bytes) -> list[bytes]:
    packets: list[bytes] = []
    packet = bytearray()
    position = 0
    while position < len(data):
        count = data[position + 26]
        lacing = data[position + 27 : position + 27 + count]
        offset = position + 27 + count
        payload = data[offset : offset + sum(lacing)]
        cursor = 0
        for length in lacing:
            packet.extend(payload[cursor : cursor + length])
            cursor += length
            if length < 255:
                packets.append(bytes(packet))
                packet.clear()
        position = offset + len(payload)
        if len(packets) == 3:
            break
    return packets


def _packet_lengths(data: bytes) -> list[int]:
    lengths: list[int] = []
    packet_length = 0
    position = 0
    while position < len(data):
        count = data[position + 26]
        lacing = data[position + 27 : position + 27 + count]
        position += 27 + count + sum(lacing)
        for amount in lacing:
            packet_length += amount
            if amount < 255:
                lengths.append(packet_length)
                packet_length = 0
    return lengths


def _pages(data: bytes) -> list[bytes]:
    result = []
    position = 0
    while position < len(data):
        count = data[position + 26]
        end = position + 27 + count + sum(data[position + 27 : position + 27 + count])
        result.append(data[position:end])
        position = end
    return result


def _relabel(data: bytes, serial: int) -> bytes:
    result = bytearray()
    for page in _pages(data):
        changed = bytearray(page)
        struct.pack_into("<I", changed, 14, serial)
        changed[22:26] = bytes(4)
        struct.pack_into("<I", changed, 22, ogg_checksum(bytes(changed)))
        result.extend(changed)
    return bytes(result)


@pytest.mark.parametrize(
    ("channels", "packed_books", "silent_packets"),
    [
        (1, False, ()),
        (2, False, ()),
        (1, True, ()),
        (1, False, (4, 5, 30, 31)),
        (2, False, (4, 5, 30, 31)),
    ],
)
def test_censors_mixed_block_fixture_and_preserves_outside_audio(
    tmp_path: Path,
    channels: int,
    packed_books: bool,
    silent_packets: tuple[int, ...],
) -> None:
    data = synthetic_vorbis(
        channels=channels,
        packed_books=packed_books,
        silent_packets=silent_packets,
    )
    source_decoded = _decode(data)
    assert len(source_decoded) == _info(data).frames
    packet_lengths = _packet_lengths(data)
    assert all(packet_lengths[index + 3] == 1 for index in silent_packets)
    duration = _info(data).frames / _info(data).rate
    cut = CensorSpan(0.35, 0.4, min(0.55, duration - 0.2), min(0.65, duration - 0.1))
    source, staged, info, fingerprint = _run(tmp_path, data, (cut,))
    original, edited = source_decoded, _decode(staged.read_bytes())
    start, end = span_frames(info, (cut,))[0]
    assert np.any(original[start:end] != 0)
    assert np.all(edited[start:end] == 0)
    margin = 2048
    keep = np.ones(info.frames, dtype=bool)
    keep[max(0, start - margin) : min(info.frames, end + margin)] = False
    assert np.array_equal(original[keep], edited[keep])
    assert _info(staged.read_bytes()) == info
    assert staged.stat().st_size == source.stat().st_size
    assert _header_packets(staged.read_bytes()) == _header_packets(data)
    assert source.read_bytes() == data
    assert fingerprint_file(staged) == fingerprint


@pytest.mark.parametrize("case", ["start", "end", "separate", "spanning-pages"])
def test_edge_and_multiple_spans(tmp_path: Path, case: str) -> None:
    data = synthetic_vorbis(
        trim=120 if case == "end" else 0,
        packets_per_page=1 if case == "spanning-pages" else 4,
        max_segments_per_page=1 if case == "spanning-pages" else 255,
    )
    if case == "spanning-pages":
        assert any(page[5] & 1 for page in _pages(data))
    info = _info(data)
    duration = info.frames / info.rate
    cuts = {
        "start": (CensorSpan(0.0, 0.0, 0.2, 0.3),),
        "end": (CensorSpan(duration - 0.3, duration - 0.2, duration - 0.1, duration),),
        "separate": (
            CensorSpan(0.4, 0.5, 0.7, 0.8),
            CensorSpan(0.95, 1.0, 1.1, 1.2),
        ),
        "spanning-pages": (CensorSpan(0.4, 0.5, 0.7, 0.8),),
    }[case]
    _, staged, info, _ = _run(tmp_path, data, cuts)
    decoded = _decode(staged.read_bytes())
    for start, end in span_frames(info, cuts):
        assert np.all(decoded[start:end] == 0)


def test_staged_validation_rejects_missing_or_outside_silence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = synthetic_vorbis()
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(data)
    info = _info(data)
    instruction = _instruction(info, (CensorSpan(0.7, 0.8, 1.0, 1.1),))
    monkeypatch.setattr(ogg_vorbis_writer, "_select_packets", lambda *args: set())
    with pytest.raises(MalformedFormat):
        write_censored_vorbis(
            source, staged, instruction, fingerprint=fingerprint_file(source), pcm=info
        )
    assert not staged.exists()
    monkeypatch.undo()

    real_select = ogg_vorbis_writer._select_packets

    def select_with_far_packet(positions: Any, ranges: Any, frames: int) -> set[int]:
        chosen = real_select(positions, ranges, frames)
        chosen.add(len(positions) - 1)
        return chosen

    monkeypatch.setattr(ogg_vorbis_writer, "_select_packets", select_with_far_packet)
    with pytest.raises(MalformedFormat):
        write_censored_vorbis(
            source, staged, instruction, fingerprint=fingerprint_file(source), pcm=info
        )
    assert not staged.exists()


def test_refuses_stale_or_non_silence_edits(tmp_path: Path) -> None:
    data = synthetic_vorbis()
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(data)
    info = _info(data)
    cut = (CensorSpan(0.5, 0.6, 0.8, 0.9),)
    with pytest.raises(UnsupportedFormat):
        write_censored_vorbis(
            source,
            staged,
            _instruction(info, cut, AudioStyle.BEEP),
            fingerprint=fingerprint_file(source),
            pcm=info,
        )
    with pytest.raises(StaleSourceEvidenceError):
        write_censored_vorbis(
            source,
            staged,
            _instruction(info, cut),
            fingerprint=SourceFingerprint("blake3:wrong"),
            pcm=info,
        )
    assert not staged.exists()


def _opus() -> bytes:
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream: Any = container.add_stream("libopus", rate=48000)
    stream.codec_context.layout = "stereo"
    frame = av.AudioFrame.from_ndarray(
        np.full((2, 9600), 0.1, np.float32), format="fltp", layout="stereo"
    )
    frame.sample_rate = 48000
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def test_refuses_opus(tmp_path: Path) -> None:
    data = _opus()
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(data)
    info = _info(data)
    with pytest.raises(UnsupportedFormat):
        write_censored_vorbis(
            source,
            staged,
            _instruction(info, (CensorSpan(0.05, 0.1, 0.15, 0.2),)),
            fingerprint=fingerprint_file(source),
            pcm=info,
        )
    assert not staged.exists()


def _pyav_stereo() -> bytes:
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream: Any = container.add_stream("vorbis", rate=48000)
    stream.codec_context.layout = "stereo"
    stream.codec_context.options = {"strict": "experimental"}
    rng = np.random.default_rng(9321)
    samples = rng.normal(0, 0.12, (2, 96000)).astype(np.float32)
    for start in range(0, samples.shape[1], 4096):
        frame = av.AudioFrame.from_ndarray(
            samples[:, start : start + 4096].copy(), format="fltp", layout="stereo"
        )
        frame.sample_rate = 48000
        frame.pts = start
        frame.time_base = Fraction(1, 48000)
        for packet in stream.encode(frame):
            container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def test_pyav_stereo_censor_property(tmp_path: Path) -> None:
    data = _pyav_stereo()
    info = _info(data)
    duration = info.frames / info.rate
    cut = CensorSpan(0.3, 0.4, min(0.6, duration - 0.1), min(0.7, duration))
    source, staged, info, result = _run(tmp_path, data, (cut,))
    before, after = _decode(data), _decode(staged.read_bytes())
    start, end = span_frames(info, (cut,))[0]
    assert np.any(before[start:end] != 0)
    assert np.all(after[start:end] == 0)
    keep = np.ones(info.frames, dtype=bool)
    keep[max(0, start - 2048) : min(info.frames, end + 2048)] = False
    assert np.array_equal(before[keep], after[keep])
    assert _header_packets(data) == _header_packets(staged.read_bytes())
    assert source.read_bytes() == data
    assert staged.stat().st_size == len(data)
    assert fingerprint_file(staged) == result


@pytest.mark.parametrize(
    ("kind", "error"),
    [("chain", MalformedFormat), ("multiplex", UnsupportedFormat)],
)
def test_refuses_chained_or_multiplexed_stream(
    tmp_path: Path, kind: str, error: type[Exception]
) -> None:
    first = synthetic_vorbis()
    other = _relabel(synthetic_vorbis(seed=2), 0x99887766)
    if kind == "chain":
        data = _relabel(first, 0x12345678) + other
    else:
        pages = _pages(_relabel(first, 0x12345678))
        data = b"".join((pages[0], _pages(other)[1], *pages[1:]))
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(data)
    info = _info(synthetic_vorbis())
    with pytest.raises(error):
        write_censored_vorbis(
            source,
            staged,
            _instruction(info, (CensorSpan(0.2, 0.3, 0.4, 0.5),)),
            fingerprint=fingerprint_file(source),
            pcm=info,
        )
    assert not staged.exists()
