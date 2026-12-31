"""Portable contract tests for selective MP3 staging."""

from fractions import Fraction
from io import BytesIO
from pathlib import Path
from typing import Any, cast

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
from muteinous.plugins.video_games.formats.audio import mp3_writer as writer
from muteinous.plugins.video_games.formats.audio.mp3 import MP3_FORMAT, MP3Reader
from muteinous.plugins.video_games.formats.audio.mp3_frames import parse_frames
from muteinous.plugins.video_games.formats.audio.mp3_frames import (
    transplant as _transplant,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

pytestmark = pytest.mark.portable


def _encoded(
    rate: int, channels: int, bitrate: int, signal: str, *, seconds: float = 3.2
) -> bytes:
    spf = 1152 if rate >= 32000 else 576
    frames = int(rate * seconds) // spf
    t = np.arange(frames * spf, dtype=np.float64) / rate
    if signal == "tone":
        mono = 0.3 * (
            0.65 * np.sin(2 * np.pi * 437 * t) + 0.35 * np.sin(2 * np.pi * 731 * t)
        )
    elif signal == "bursts":
        gate = (t % 0.43 < 0.31).astype(np.float64)
        mono = (
            gate
            * 0.3
            * np.sin(2 * np.pi * (330 + 90 * np.sin(2 * np.pi * 0.7 * t)) * t)
        )
    elif signal == "vbr":
        rng = np.random.default_rng(881)
        mono = rng.normal(0, 0.3, len(t))
        block = 20 * spf
        for start in range(0, len(mono), block):
            if (start // block) % 2:
                mono[start : start + block] *= 0.001 / 0.3
    else:
        mono = np.random.default_rng(881).normal(0, 0.3, len(t))
    values = np.stack(
        [mono * (1 - 0.13 * channel) for channel in range(channels)], axis=1
    ).astype(np.float32)
    encoder = av.CodecContext.create("libmp3lame", "w")
    encoder.sample_rate = rate
    encoder.layout = "mono" if channels == 1 else "stereo"
    encoder.format = "fltp"
    encoder.bit_rate = bitrate
    if signal == "vbr":
        encoder.options = {"abr": "1"}
    encoder.open()
    packets = []
    for offset in range(0, len(values), spf):
        frame = av.AudioFrame.from_ndarray(
            values[offset : offset + spf].T.copy(),
            format="fltp",
            layout=encoder.layout.name,
        )
        frame.sample_rate = rate
        frame.pts = offset
        frame.time_base = Fraction(1, rate)
        packets.extend(encoder.encode(frame))
    packets.extend(encoder.encode(None))
    return b"".join(bytes(packet) for packet in packets)


def _tagged() -> bytes:
    rate = 44100
    buffer = BytesIO()
    container = av.open(buffer, mode="w", format="mp3")
    stream = container.add_stream("libmp3lame", rate=rate)
    stream.layout = "stereo"
    for offset in range(0, rate * 3, 1152):
        t = np.arange(offset, offset + 1152, dtype=np.float32) / rate
        mono = 0.2 * np.sin(2 * np.pi * 437 * t)
        values = np.stack((mono, mono * 0.87))
        frame = av.AudioFrame.from_ndarray(values, format="fltp", layout="stereo")
        frame.sample_rate = rate
        frame.pts = offset
        frame.time_base = Fraction(1, rate)
        for packet in stream.encode(frame):
            container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return buffer.getvalue() + b"TAG" + bytes(125)


def _crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def _lame_fields(raw: bytes) -> tuple[int, int, int, int, int]:
    reader = MP3_FORMAT.open(BytesIO(raw), len(raw))
    reader = cast(MP3Reader, reader)
    try:
        frames = parse_frames(raw, reader._start, reader._end, skip_first=False)
    finally:
        reader.close()
    frame = frames[0]
    crc_size = 0 if raw[frame.offset + 1] & 1 else 2
    cursor = frame.offset + 4 + crc_size + (17 if frame.channels == 1 else 32)
    assert raw[cursor : cursor + 4] in (b"Xing", b"Info")
    flags = int.from_bytes(raw[cursor + 4 : cursor + 8], "big")
    cursor += 8
    for bit, length in ((1, 4), (2, 4), (4, 100), (8, 4)):
        if flags & bit:
            cursor += length
    assert raw[cursor : cursor + 4] in (b"LAME", b"Lavf", b"Lavc")
    music_length = int.from_bytes(raw[cursor + 28 : cursor + 32], "big")
    return (
        frame.offset,
        frame.offset + frame.size,
        music_length,
        cursor + 32,
        cursor + 34,
    )


def _pcm(raw: bytes) -> PCMFormat:
    reader = MP3_FORMAT.open(BytesIO(raw), len(raw))
    try:
        return reader.info
    finally:
        reader.close()


def _decode(raw: bytes) -> np.ndarray:
    reader = MP3_FORMAT.open(BytesIO(raw), len(raw))
    try:
        return np.concatenate(
            [
                np.frombuffer(block, dtype="<f4").reshape(-1, reader.info.channels)
                for block in reader.blocks()
            ]
        )
    finally:
        reader.close()


def _instruction(
    pcm: PCMFormat, cuts: tuple[tuple[float, float], ...] = ((1.24, 1.55),)
) -> AudioInstruction:
    spans = tuple(
        CensorSpan(
            max(0, start - 0.025), start, end, min(end + 0.025, pcm.frames / pcm.rate)
        )
        for start, end in cuts
    )
    return AudioInstruction(
        SegmentKey("c", "s"), AudioStyle.SILENCE, 0, "linear", spans
    )


def _word_samples(cut: Any, pcm: PCMFormat) -> tuple[int, int]:
    return (
        int((cut.word_start + 0.01) * pcm.rate),
        int((cut.word_end - 0.01) * pcm.rate),
    )


def _write(
    source: Path,
    staged: Path,
    pcm: PCMFormat,
    instruction: AudioInstruction,
    **kwargs: Any,
) -> None:
    writer.write_censored_mp3(
        source,
        staged,
        instruction,
        fingerprint=fingerprint_file(source),
        pcm=pcm,
        **kwargs,
    )


@pytest.mark.parametrize(
    ("rate", "channels", "bitrates"),
    [(44100, 2, (64000, 320000)), (22050, 1, (32000, 160000))],
)
@pytest.mark.parametrize("signal", ["tone", "noise", "bursts"])
def test_signal_bitrate_matrix(
    rate: int, channels: int, bitrates: tuple[int, int], signal: str, tmp_path: Path
) -> None:
    for index, bitrate in enumerate(bitrates):
        raw = _encoded(rate, channels, bitrate, signal)
        pcm = _pcm(raw)
        source, staged = (
            tmp_path / f"source-{index}.mp3",
            tmp_path / f"staged-{index}.mp3",
        )
        source.write_bytes(raw)
        before = _decode(raw)
        _write(source, staged, pcm, _instruction(pcm))
        after = _decode(staged.read_bytes())
        assert staged.stat().st_size == len(raw)
        assert len(after) == len(before) == pcm.frames
        lo, hi = _word_samples(_instruction(pcm).cuts[0], pcm)
        assert np.sqrt(np.mean(after[lo:hi] ** 2)) < 0.03 * np.sqrt(
            np.mean(before[lo:hi] ** 2)
        )
        spf = 1152 if rate >= 32000 else 576
        margin = 5 * spf
        padded_lo, padded_hi = span_frames(pcm, _instruction(pcm).cuts)[0]
        mask = np.ones(len(before), dtype=bool)
        mask[max(0, padded_lo - margin) : min(len(before), padded_hi + margin)] = False
        np.testing.assert_array_equal(after[mask], before[mask])


@pytest.mark.parametrize(("rate", "channels"), [(48000, 1), (44100, 2)])
def test_vbr_or_abr(rate: int, channels: int, tmp_path: Path) -> None:
    raw = _encoded(rate, channels, 128000 if rate == 44100 else 64000, "vbr")
    frames = parse_frames(raw, 0, len(raw), skip_first=False)
    assert len({frame.size for frame in frames}) > 1
    pcm = _pcm(raw)
    source, staged = tmp_path / "source.mp3", tmp_path / "staged.mp3"
    source.write_bytes(raw)
    instruction = _instruction(pcm)
    _write(source, staged, pcm, instruction)
    after = _decode(staged.read_bytes())
    assert len(after) == pcm.frames
    lo, hi = _word_samples(instruction.cuts[0], pcm)
    before = _decode(raw)
    assert np.sqrt(np.mean(after[lo:hi] ** 2)) < 0.03 * np.sqrt(
        np.mean(before[lo:hi] ** 2)
    )


def test_boundaries_and_multiple_cuts(tmp_path: Path) -> None:
    raw = _encoded(44100, 2, 128000, "tone")
    pcm = _pcm(raw)
    source, staged = tmp_path / "source.mp3", tmp_path / "staged.mp3"
    source.write_bytes(raw)
    instruction = _instruction(
        pcm,
        (
            (0, 0.12),
            (0.95, 1.12),
            (pcm.frames / pcm.rate - 0.12, pcm.frames / pcm.rate),
        ),
    )
    _write(source, staged, pcm, instruction)
    before = _decode(raw)
    after = _decode(staged.read_bytes())
    assert staged.stat().st_size == len(raw)
    assert len(after) == pcm.frames
    excluded = np.zeros(pcm.frames, dtype=bool)
    for cut in instruction.cuts:
        lo, hi = _word_samples(cut, pcm)
        assert np.sqrt(np.mean(after[lo:hi] ** 2)) < 0.03 * np.sqrt(
            np.mean(before[lo:hi] ** 2)
        )
        excluded[max(0, lo - 5 * 1152) : min(pcm.frames, hi + 5 * 1152)] = True
    np.testing.assert_array_equal(after[~excluded], before[~excluded])


def test_reservoir_is_present_and_kept_frame_can_depend_on_it(tmp_path: Path) -> None:
    raw = _encoded(44100, 2, 128000, "tone")
    pcm = _pcm(raw)
    frames = parse_frames(raw, 0, len(raw), skip_first=False)
    assert any(frame.begin > 0 for frame in frames)
    source = tmp_path / "source.mp3"
    source.write_bytes(raw)
    found = False
    for index, start in enumerate((1.0, 1.24, 1.6)):
        staged = tmp_path / f"staged-{index}.mp3"
        instruction = _instruction(pcm, ((start, start + 0.2),))
        _write(source, staged, pcm, instruction)
        result = staged.read_bytes()
        changed = [
            frame_index
            for frame_index, frame in enumerate(frames)
            if result[frame.offset : frame.offset + frame.size]
            != raw[frame.offset : frame.offset + frame.size]
        ]
        if changed:
            first_kept = next(
                (
                    frame_index
                    for frame_index in range(max(changed) + 1, len(frames))
                    if result[
                        frames[frame_index].offset : frames[frame_index].offset
                        + frames[frame_index].size
                    ]
                    == raw[
                        frames[frame_index].offset : frames[frame_index].offset
                        + frames[frame_index].size
                    ]
                ),
                None,
            )
            found = found or (first_kept is not None and frames[first_kept].begin > 0)
    assert found


def test_tagged_metadata_and_trailer_are_preserved(tmp_path: Path) -> None:
    raw = _tagged()
    tag_start, tag_end, music_length, music_crc_pos, tag_crc_pos = _lame_fields(raw)
    music_start = tag_end
    music_end = tag_start + music_length
    assert _crc16(raw[music_start:music_end]) == int.from_bytes(
        raw[music_crc_pos : music_crc_pos + 2], "big"
    )
    assert _crc16(raw[tag_start:tag_crc_pos]) == int.from_bytes(
        raw[tag_crc_pos : tag_crc_pos + 2], "big"
    )
    pcm = _pcm(raw)
    source, staged = tmp_path / "source.mp3", tmp_path / "staged.mp3"
    source.write_bytes(raw)
    instruction = _instruction(pcm)
    _write(source, staged, pcm, instruction)
    result = staged.read_bytes()
    assert result[:10] == raw[:10]
    assert raw[0:3] == b"ID3"
    assert b"Info" in raw[:2000] or b"Xing" in raw[:2000]
    assert result[-128:] == raw[-128:]
    signature = b"Info" if b"Info" in raw[:2000] else b"Xing"
    position = raw.index(signature)
    assert result[position : position + 4] == raw[position : position + 4]
    assert _crc16(result[music_start:music_end]) == int.from_bytes(
        result[music_crc_pos : music_crc_pos + 2], "big"
    )
    assert _crc16(result[tag_start:tag_crc_pos]) == int.from_bytes(
        result[tag_crc_pos : tag_crc_pos + 2], "big"
    )
    changed = {
        index for index in range(tag_start, tag_end) if raw[index] != result[index]
    }
    assert changed <= set(range(music_crc_pos, music_crc_pos + 2)) | set(
        range(tag_crc_pos, tag_crc_pos + 2)
    )
    lo, hi = _word_samples(instruction.cuts[0], pcm)
    before, after = _decode(raw), _decode(result)
    assert np.sqrt(np.mean(after[lo:hi] ** 2)) < 0.03 * np.sqrt(
        np.mean(before[lo:hi] ** 2)
    )


def test_crc_protected_xing_tag_is_refused(tmp_path: Path) -> None:
    raw = _tagged()
    reader = MP3_FORMAT.open(BytesIO(raw), len(raw))
    reader = cast(MP3Reader, reader)
    try:
        frames = parse_frames(raw, reader._start, reader._end, skip_first=False)
    finally:
        reader.close()
    first = frames[0]
    damaged = bytearray(raw)
    damaged[first.offset + 1] &= 0xFE
    damaged[first.offset + 4 : first.offset + 4] = b"\0\0"
    del damaged[first.offset + first.size : first.offset + first.size + 2]
    pcm = _pcm(bytes(damaged))
    source, staged = tmp_path / "crc-protected.mp3", tmp_path / "staged.mp3"
    source.write_bytes(damaged)
    with pytest.raises(UnsupportedFormat):
        _write(source, staged, pcm, _instruction(pcm, ((0.01, 0.2),)))
    assert not staged.exists()


def test_stale_cancelled_and_existing_staged_path(tmp_path: Path) -> None:
    raw = _encoded(44100, 2, 128000, "tone")
    pcm = _pcm(raw)
    source, staged = tmp_path / "source.mp3", tmp_path / "staged.mp3"
    source.write_bytes(raw)
    instruction = _instruction(pcm)
    with pytest.raises(StaleSourceEvidenceError):
        writer.write_censored_mp3(
            source, staged, instruction, fingerprint=SourceFingerprint("stale"), pcm=pcm
        )
    assert not staged.exists()
    with pytest.raises(ReadCancelled):
        _write(source, staged, pcm, instruction, cancelled=lambda: True)
    assert not staged.exists()
    staged.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        _write(source, staged, pcm, instruction)
    assert staged.read_bytes() == b"existing"


@pytest.mark.parametrize("damage", ["silence", "dropout", "kept-bytes", "uncensored"])
def test_damaged_stage_is_rejected_and_removed(
    damage: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = _encoded(44100, 1, 128000, "tone", seconds=4)
    pcm = _pcm(raw)
    source, staged = tmp_path / "source.mp3", tmp_path / "staged.mp3"
    source.write_bytes(raw)
    cuts = ((1.5, 1.7), (1.85, 2.05)) if damage == "dropout" else ((1.65, 2.05),)
    instruction = _instruction(pcm, cuts)
    real_encode, real_transplant = writer._encode_run, _transplant

    def encode(
        feed: np.ndarray, rate: int, channels: int, joint: bool, bitrate: int
    ) -> list[bytes]:
        changed = feed.copy()
        if damage == "silence":
            changed[:] = 0
        elif damage == "dropout":
            zero = np.all(changed == 0, axis=1)
            edges = np.diff(np.r_[False, zero, False].astype(np.int8))
            runs = list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))
            runs = [(start, end) for start, end in runs if end - start > 1000]
            assert len(runs) == 2
            changed[runs[0][1] : runs[1][0]] = 0
        return real_encode(changed, rate, channels, joint, bitrate)

    def transplant(
        output: bytearray, frames: list[Any], first: int, replacements: list[bytes]
    ) -> list[tuple[int, int]]:
        ranges = real_transplant(output, frames, first, replacements)
        if damage == "kept-bytes":
            for kept in frames[
                first + len(replacements) + 1 : first + len(replacements) + 5
            ]:
                lo, hi = kept.area_offset, kept.offset + kept.size
                for offset in range(lo, hi):
                    output[offset] ^= 0xFF
                ranges.append((lo, hi))
        return ranges

    monkeypatch.setattr(writer, "_encode_run", encode)
    monkeypatch.setattr(writer, "transplant", transplant)

    def uncensored(
        _reader: Any,
        _pcm: PCMFormat,
        _instruction: AudioInstruction,
        windows: list[tuple[int, int, np.ndarray]],
        trim: int,
    ) -> int:
        return writer._fill_windows([_decode(raw)], windows, trim)

    if damage == "uncensored":
        monkeypatch.setattr(writer, "_collect_rendered_windows", uncensored)
    with pytest.raises(MalformedFormat):
        _write(source, staged, pcm, instruction)
    assert not staged.exists()
