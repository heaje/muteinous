"""Synthetic contract coverage for block-preserving ADPCM WAV edits."""

import struct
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
from muteinous.plugins.video_games.formats.audio import adpcm_wav_writer as writer
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled

pytestmark = pytest.mark.portable
_RATE = 22050
_ALIGN = 520


def _chunk(name: bytes, body: bytes) -> bytes:
    return (
        name + struct.pack("<I", len(body)) + body + (b"\0" if len(body) & 1 else b"")
    )


def _data_start(raw: bytes) -> int:
    position = 12
    while position + 8 <= len(raw):
        name, length = struct.unpack_from("<4sI", raw, position)
        if name == b"data":
            return position + 8
        position += 8 + length + (length & 1)
    raise AssertionError("data chunk missing")


def _source_pcm(codec: str, channels: int, frames: int, signal: str) -> np.ndarray:
    t = np.arange(frames) / _RATE
    if signal == "tone":
        mono = 9500 * np.sin(2 * np.pi * 440 * t)
    elif signal == "bursts":
        mono = 11000 * np.sin(2 * np.pi * (240 + 80 * np.sin(t * 3)) * t)
        mono *= (t % 0.42) < 0.29
    else:
        mono = np.random.default_rng(19).normal(0, 4500, frames)
    values = np.stack(
        [mono * (1 - channel * 0.12) for channel in range(channels)], axis=1
    )
    return np.asarray(np.clip(values, -30000, 30000), dtype=np.int16)


def _wav(path: Path, codec: str, channels: int, signal: str = "tone") -> PCMFormat:
    tag = 2 if codec == "adpcm_ms" else 0x11
    block = 1 << (_ALIGN - 1).bit_length()
    capacity = (
        (2 + (_ALIGN - 7 * channels) * 2 // channels)
        if tag == 2
        else (1 + (_ALIGN - 4 * channels) * 2 // channels)
    )
    # Seven complete blocks and a short final block; encoder blocks are independently valid.
    tail = 264
    overhead = 7 * channels if tag == 2 else 4 * channels
    frames = capacity * 7 + (2 if tag == 2 else 1) + (tail - overhead) * 2 // channels
    values = _source_pcm(codec, channels, capacity * 8, signal)
    encoder: Any = av.CodecContext.create(codec, "w")
    encoder.sample_rate = _RATE
    encoder.layout = "mono" if channels == 1 else "stereo"
    planar = codec == "adpcm_ima_wav" or channels == 1
    encoder.format = "s16p" if planar else "s16"
    encoder.options = {"block_size": str(block)}
    encoder.open()
    packets: list[bytes] = []
    for i in range(8):
        portion = np.zeros((encoder.frame_size, channels), np.int16)
        part = values[i * capacity : (i + 1) * capacity]
        portion[: len(part)] = part
        array = portion.T.copy() if planar else portion.reshape(1, -1).copy()
        frame = av.AudioFrame.from_ndarray(
            array, format="s16p" if planar else "s16", layout=encoder.layout.name
        )
        frame.sample_rate = _RATE
        packets.extend(bytes(packet) for packet in encoder.encode(frame))
    packets.extend(bytes(packet) for packet in encoder.encode(None))
    encoded = b"".join(packets)
    data = b"".join(encoded[i * block : i * block + _ALIGN] for i in range(7))
    data += encoded[7 * block : 7 * block + tail]
    extra = (
        struct.pack("<H", 7)
        + b"".join(
            struct.pack("<hh", a, b)
            for a, b in (
                (256, 0),
                (512, -256),
                (0, 0),
                (192, 64),
                (240, 0),
                (460, -208),
                (392, -232),
            )
        )
        if tag == 2
        else b""
    )
    samples_per = capacity
    fmt = struct.pack(
        "<HHIIHHH", tag, channels, _RATE, 0, _ALIGN, 4, 32 if tag == 2 else 2
    )
    fmt += struct.pack("<H", samples_per) + extra
    fact = _chunk(b"fact", struct.pack("<I", frames))
    smpl = _chunk(b"smpl", bytes(36) + struct.pack("<IIIIII", 0, 0, 0, 0, 0, 0))
    pre = _chunk(b"LIST", b"before-data")
    post = _chunk(b"LIST", b"after-data")
    chunks = _chunk(b"fmt ", fmt) + fact + smpl + pre + _chunk(b"data", data) + post
    path.write_bytes(b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks)
    return PCMFormat(_RATE, channels, "s16", frames)


def _instruction(pcm: PCMFormat, spans: tuple[CensorSpan, ...]) -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("c", "s"), AudioStyle.SILENCE, 0, "cosine", spans
    )


def _decode(path: Path, pcm: PCMFormat) -> np.ndarray:
    with path.open("rb") as stream:
        size = path.stat().st_size
        reader = WAV_FORMAT.open(stream, size)
        try:
            return np.concatenate(
                [
                    np.frombuffer(block, dtype="<i2").reshape(-1, pcm.channels)
                    for block in reader.blocks()
                ]
            )
        finally:
            reader.close()


@pytest.mark.parametrize(
    ("codec", "channels"),
    [
        ("adpcm_ms", 1),
        ("adpcm_ms", 2),
        ("adpcm_ima_wav", 1),
        ("adpcm_ima_wav", 2),
    ],
)
@pytest.mark.parametrize("signal", ["tone", "bursts", "noise"])
def test_rewrites_only_intersecting_blocks_and_verifies_audio(
    codec: str, channels: int, signal: str, tmp_path: Path
) -> None:
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    pcm = _wav(source, codec, channels, signal)
    # Center the word in a middle block; padded span remains block-local.
    cap = (
        2 + (_ALIGN - 7 * channels) * 2 // channels
        if codec == "adpcm_ms"
        else (1 + (_ALIGN - 4 * channels) * 2 // channels)
    )
    word_start = 4.8 * (cap / pcm.rate)
    span = CensorSpan(
        word_start - 0.01, word_start, word_start + 0.025, word_start + 0.035
    )
    instruction = _instruction(pcm, (span,))
    source_bytes = source.read_bytes()
    before = _decode(source, pcm)
    write = writer.write_censored_adpcm_wav
    write(source, staged, instruction, fingerprint=fingerprint_file(source), pcm=pcm)
    after = _decode(staged, pcm)
    assert staged.stat().st_size == len(source_bytes)
    assert after.shape == before.shape == (pcm.frames, channels)
    assert WAV_FORMAT.open(staged.open("rb"), staged.stat().st_size).info == pcm
    cuts = span_frames(pcm, instruction.cuts)
    cap = (
        (2 + (_ALIGN - 7 * channels) * 2 // channels)
        if codec == "adpcm_ms"
        else (1 + (_ALIGN - 4 * channels) * 2 // channels)
    )
    rewritten = {
        i
        for i in range(8)
        if any(i * cap < hi and (i + 1) * cap > lo for lo, hi in cuts)
    }
    data_start = _data_start(source_bytes)
    result_bytes = staged.read_bytes()
    for i in range(8):
        if i not in rewritten:
            lo, hi = (
                data_start + i * _ALIGN,
                data_start + i * _ALIGN + (_ALIGN if i < 7 else 264),
            )
            assert result_bytes[lo:hi] == source_bytes[lo:hi]
    lo, hi = span_frames(pcm, (span,))[0]
    assert np.max(np.abs(after[lo + 128 : hi])) <= 64
    mask = np.ones(pcm.frames, dtype=bool)
    mask[lo : hi + 128] = False
    mask &= np.repeat(np.arange(pcm.frames)[:, None] >= 0, channels, axis=1).all(axis=1)
    err = np.sqrt(
        np.mean((after[mask].astype(float) - before[mask].astype(float)) ** 2)
    )
    loud = np.sqrt(np.mean(before[mask].astype(float) ** 2))
    assert err < loud * 0.85


def test_start_end_and_separate_cuts(tmp_path: Path) -> None:
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    pcm = _wav(source, "adpcm_ima_wav", 1)
    spans = (
        CensorSpan(0, 0, 0.01, 0.02),
        CensorSpan(
            pcm.frames / pcm.rate - 0.025,
            pcm.frames / pcm.rate - 0.02,
            pcm.frames / pcm.rate - 0.01,
            pcm.frames / pcm.rate,
        ),
        CensorSpan(0.19, 0.195, 0.205, 0.21),
    )
    writer.write_censored_adpcm_wav(
        source,
        staged,
        _instruction(pcm, spans),
        fingerprint=fingerprint_file(source),
        pcm=pcm,
    )


@pytest.mark.parametrize("signal", ["tone", "bursts", "noise"])
def test_legitimate_signals_are_accepted(signal: str, tmp_path: Path) -> None:
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    pcm = _wav(source, "adpcm_ms", 2, signal)
    span = CensorSpan(0.10, 0.11, 0.13, 0.14)
    writer.write_censored_adpcm_wav(
        source,
        staged,
        _instruction(pcm, (span,)),
        fingerprint=fingerprint_file(source),
        pcm=pcm,
    )


def test_stale_cancelled_and_existing_staged_path(tmp_path: Path) -> None:
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    pcm = _wav(source, "adpcm_ms", 1)
    instruction = _instruction(pcm, ())
    with pytest.raises(StaleSourceEvidenceError):
        writer.write_censored_adpcm_wav(
            source,
            staged,
            instruction,
            fingerprint=SourceFingerprint("stale"),
            pcm=pcm,
        )
    assert not staged.exists()
    with pytest.raises(ReadCancelled):
        writer.write_censored_adpcm_wav(
            source,
            staged,
            instruction,
            fingerprint=fingerprint_file(source),
            pcm=pcm,
            cancelled=lambda: True,
        )
    assert not staged.exists()
    staged.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        writer.write_censored_adpcm_wav(
            source, staged, instruction, fingerprint=fingerprint_file(source), pcm=pcm
        )
    assert staged.read_bytes() == b"existing"


@pytest.mark.parametrize("damage", ["silence", "dropout", "untouched", "uncensored"])
def test_staged_damage_is_rejected_and_removed(
    damage: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    pcm = _wav(source, "adpcm_ms", 1)
    span = CensorSpan(0.20, 0.21, 0.23, 0.24)
    instruction = _instruction(pcm, (span,))
    real_encode = writer._encode
    real_copy = writer._copy
    calls = 0

    def damaged(
        codec: str,
        samples: np.ndarray,
        previous: np.ndarray,
        rate: int,
        block_size: int,
    ) -> bytes:
        nonlocal calls
        calls += 1
        if damage == "silence":
            samples = np.zeros_like(samples)
        elif damage == "dropout" and calls == 1:
            samples = samples.copy()
            cap = 2 + (_ALIGN - 7) * 2
            span_start = int(span.start * pcm.rate)
            block = span_start // cap
            local_start = span_start - block * cap
            cut_lo = local_start
            cut_hi = int(span.end * pcm.rate) - block * cap
            candidates = [(0, cut_lo), (cut_hi, len(samples))]
            zero_lo, zero_hi = next((a, a + 256) for a, b in candidates if b - a >= 256)
            samples[zero_lo:zero_hi] = 0
        elif damage == "uncensored":
            samples = _decode(source, pcm)[: len(samples)]
        return real_encode(codec, samples, previous, rate, block_size)

    def damaged_copy(
        input_stream: Any,
        output_stream: Any,
        start: int,
        end: int,
        cancelled: Any,
    ) -> None:
        real_copy(input_stream, output_stream, start, end, cancelled)
        target = _data_start(source.read_bytes()) + 7 * _ALIGN
        if damage == "untouched" and start == target:
            position = output_stream.tell()
            input_stream.seek(start)
            value = input_stream.read(1)[0]
            output_stream.seek(start)
            output_stream.write(bytes([value ^ 1]))
            output_stream.seek(position)

    monkeypatch.setattr(writer, "_encode", damaged)
    monkeypatch.setattr(writer, "_copy", damaged_copy)
    with pytest.raises(MalformedFormat):
        writer.write_censored_adpcm_wav(
            source, staged, instruction, fingerprint=fingerprint_file(source), pcm=pcm
        )
    assert not staged.exists()
