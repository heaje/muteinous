"""Contract checks for selective staged Ogg Opus censorship."""

import io
import struct
import zlib
from fractions import Fraction
from pathlib import Path
from typing import Any, cast

import av
import numpy as np
import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio import ogg_opus_writer
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.ogg_opus_writer import (
    write_censored_opus,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.unit.plugins.video_games.formats.audio.test_ogg import (
    encoded_ogg,
    page_ranges,
)

pytestmark = pytest.mark.portable


def _instruction(
    info: PCMFormat,
    cuts: tuple[CensorSpan, ...],
    style: AudioStyle = AudioStyle.SILENCE,
) -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("content", "segment"), style, 0.0, "cosine", cuts
    )


def _info(data: bytes) -> PCMFormat:
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        return reader.info
    finally:
        reader.close()


def _packets(data: bytes) -> list[bytes]:
    result = []
    packet = bytearray()
    for start, end in page_ranges(data):
        page = data[start:end]
        count = page[26]
        payload_start = 27 + count
        offset = payload_start
        for length in page[27:payload_start]:
            packet.extend(page[offset : offset + length])
            offset += length
            if length < 255:
                result.append(bytes(packet))
                packet.clear()
    return result


def _samples_per_packet(packet: bytes) -> int:
    config = packet[0] >> 3
    if config < 12:
        frame = (480, 960, 1920, 2880)[config & 3]
    elif config < 16:
        frame = (480, 960)[config & 1]
    else:
        frame = (120, 240, 480, 960)[config & 3]
    code = packet[0] & 3
    count = 1 if code == 0 else 2 if code in (1, 2) else packet[1] & 63
    return frame * count


def _synthetic_ogg(
    *,
    channels: int = 1,
    application: str = "audio",
    bitrate: int = 64000,
    duration: int = 20,
) -> tuple[bytes, np.ndarray]:
    frames = 4 * 48000
    time = np.arange(frames, dtype=np.float64) / 48000
    signal = (
        0.24 * np.sin(2 * np.pi * 173 * time)
        + 0.10 * np.sin(2 * np.pi * 347 * time)
        + 0.04 * np.sin(2 * np.pi * 701 * time)
    )
    signal *= np.sin(2 * np.pi * 1.7 * time) > -0.2
    signal += np.random.default_rng(9321).normal(0, 0.003, frames)
    if channels == 2:
        values = np.column_stack((signal, np.roll(signal, 13))).astype(np.float32)
        layout = "stereo"
    else:
        values = signal[:, None].astype(np.float32)
        layout = "mono"
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream: Any = container.add_stream("libopus", rate=48000)
    stream.codec_context.layout = layout
    stream.codec_context.bit_rate = bitrate
    stream.codec_context.options = {
        "application": application,
        "frame_duration": str(duration),
    }
    packet_frames = duration * 48
    for start in range(0, frames, packet_frames):
        samples = values[start : start + packet_frames]
        frame = av.AudioFrame.from_ndarray(
            samples.T.copy(), format="fltp", layout=layout
        )
        frame.sample_rate = 48000
        frame.pts = start
        frame.time_base = Fraction(1, 48000)
        for packet in stream.encode(frame):
            container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue(), values


def _decode(data: bytes) -> np.ndarray:
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        return np.frombuffer(b"".join(reader.blocks()), dtype="<f4").reshape(
            -1, reader.info.channels
        )
    finally:
        reader.close()


def _page_metadata(data: bytes) -> list[int]:
    return [
        struct.unpack_from("<Q", data, start + 6)[0] for start, _ in page_ranges(data)
    ]


def _crc(data: bytes) -> int:
    reverse = bytes.maketrans(
        bytes(range(256)), bytes(int(f"{value:08b}"[::-1], 2) for value in range(256))
    )
    value = zlib.crc32(data.translate(reverse), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int(f"{value:032b}"[::-1], 2)


def _page(
    payload: bytes, lacing: list[int], *, flags: int, granule: int, sequence: int
) -> bytes:
    header = bytearray(
        b"OggS" + bytes((0, flags)) + struct.pack("<QII", granule, 0x12345678, sequence)
    )
    header.extend(bytes(4))
    header.append(len(lacing))
    raw = header + bytes(lacing) + payload
    struct.pack_into("<I", raw, 22, _crc(bytes(raw)))
    return bytes(raw)


def _split_packet_pages(
    data: bytes, packet_index: int, *, preceding_packet: bool = False
) -> bytes:
    packets = _packets(data)
    original_pages = page_ranges(data)
    final_granule = struct.unpack_from("<Q", data, original_pages[-1][0] + 6)[0]
    pre_skip = struct.unpack_from("<H", packets[0], 10)[0]
    pages = [
        _page(packets[0], [len(packets[0])], flags=2, granule=0, sequence=0),
        _page(packets[1], [len(packets[1])], flags=0, granule=0, sequence=1),
    ]
    sequence = 2
    decoded = 0
    for index, packet in enumerate(packets[2:]):
        if preceding_packet and index == packet_index - 1:
            decoded += _samples_per_packet(packet)
            continue
        if index == packet_index:
            first = packet[:255]
            rest = packet[255:]
            first_payload = first
            first_lacing = [255]
            first_granule = 0xFFFFFFFFFFFFFFFF
            if preceding_packet:
                previous = packets[index + 1]
                first_payload = previous + first
                first_lacing = [255] * (len(previous) // 255) + [
                    len(previous) % 255,
                    255,
                ]
                first_granule = decoded + pre_skip
            pages.append(
                _page(
                    first_payload,
                    first_lacing,
                    flags=0,
                    granule=first_granule,
                    sequence=sequence,
                )
            )
            sequence += 1
            lengths = [255] * (len(rest) // 255) + [len(rest) % 255]
            decoded += _samples_per_packet(packet)
            final_packet = index == len(packets[2:]) - 1
            pages.append(
                _page(
                    rest,
                    lengths,
                    flags=5 if final_packet else 1,
                    granule=final_granule if final_packet else decoded + pre_skip,
                    sequence=sequence,
                )
            )
            sequence += 1
        else:
            lengths = [255] * (len(packet) // 255) + [len(packet) % 255]
            decoded += _samples_per_packet(packet)
            eos = index == len(packets[2:]) - 1
            granule = final_granule if eos else decoded + pre_skip
            pages.append(
                _page(
                    packet,
                    lengths,
                    flags=4 if eos else 0,
                    granule=granule,
                    sequence=sequence,
                )
            )
            sequence += 1
    return b"".join(pages)


def _mixed_duration_ogg() -> bytes:
    twenty, _ = _synthetic_ogg(duration=20)
    forty, _ = _synthetic_ogg(duration=40)
    packets20, packets40 = _packets(twenty), _packets(forty)
    selected = packets20[2:62] + packets40[2:72]
    pre_skip = struct.unpack_from("<H", packets20[0], 10)[0]
    pages = [
        _page(packets20[0], [len(packets20[0])], flags=2, granule=0, sequence=0),
        _page(packets20[1], [len(packets20[1])], flags=0, granule=0, sequence=1),
    ]
    granule = 0
    sequence = 2
    for index, packet in enumerate(selected):
        granule += _samples_per_packet(packet)
        final = index == len(selected) - 1
        pages.append(
            _page(
                packet,
                [255] * (len(packet) // 255) + [len(packet) % 255],
                flags=4 if final else 0,
                granule=granule + pre_skip,
                sequence=sequence,
            )
        )
        sequence += 1
    return b"".join(pages)


def _set_output_gain(data: bytes, gain: int) -> bytes:
    result = bytearray(data)
    page_start, page_end = page_ranges(data)[0]
    packet_start = page_start + 27 + result[page_start + 26]
    struct.pack_into("<h", result, packet_start + 16, gain)
    result[page_start + 22 : page_start + 26] = bytes(4)
    struct.pack_into(
        "<I", result, page_start + 22, _crc(bytes(result[page_start:page_end]))
    )
    return bytes(result)


def _quality(
    source: np.ndarray, staged: np.ndarray, span: CensorSpan
) -> tuple[float, float, float]:
    start = int(span.word_start * 48000)
    end = int(span.word_end * 48000)
    original_word = source[start:end]
    staged_word = staged[start:end]
    reference_rms = float(np.sqrt(np.mean(original_word**2)))
    quiet_rms = float(np.sqrt(np.mean(staged_word**2))) / max(reference_rms, 1e-12)
    residual_peak = float(np.max(np.abs(staged_word))) / max(
        float(np.max(np.abs(original_word))), 1e-12
    )
    after = int((span.end + 0.2) * 48000)
    compared = source[after : after + 4800] - staged[after : after + 4800]
    reference = source[after : after + 4800]
    snr = (
        10 * np.log10(np.mean(reference**2) / max(np.mean(compared**2), 1e-20))
        if reference.size
        else float("inf")
    )
    return quiet_rms, residual_peak, float(snr)


def _write(
    tmp_path: Path,
    data: bytes,
    cuts: tuple[CensorSpan, ...],
    *,
    style: AudioStyle = AudioStyle.SILENCE,
    fingerprint: SourceFingerprint | None = None,
) -> tuple[Path, Path, PCMFormat]:
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(data)
    info = _info(data)
    write_censored_opus(
        source,
        staged,
        _instruction(info, cuts, style),
        fingerprint=fingerprint or fingerprint_file(source),
        pcm=info,
    )
    return source, staged, info


@pytest.mark.parametrize(
    ("channels", "application", "bitrate", "duration", "no_margins"),
    [
        (1, "audio", 64000, 20, False),
        (2, "audio", 96000, 20, False),
        (1, "voip", 12000, 20, False),
        (1, "audio", 96000, 60, False),
        (1, "audio", 64000, 20, True),
        (1, "voip", 12000, 20, True),
    ],
)
def test_reencodes_expected_window_and_checks_decoded_quality(
    tmp_path: Path,
    channels: int,
    application: str,
    bitrate: int,
    duration: int,
    no_margins: bool,
) -> None:
    cut = (
        CensorSpan(1.3, 1.3, 1.4, 1.4) if no_margins else CensorSpan(1.2, 1.3, 1.5, 1.6)
    )
    data, _ = _synthetic_ogg(
        channels=channels,
        application=application,
        bitrate=bitrate,
        duration=duration,
    )
    source, staged, info = _write(tmp_path, data, (cut,))
    before, after = _packets(source.read_bytes()), _packets(staged.read_bytes())
    assert len(before) == len(after)
    assert before[:2] == after[:2]
    durations = [_samples_per_packet(packet) for packet in before[2:]]
    assert durations == [_samples_per_packet(packet) for packet in after[2:]]
    changed = [
        index for index, (a, b) in enumerate(zip(before, after, strict=True)) if a != b
    ]
    pre_skip = struct.unpack_from("<H", before[0], 10)[0]
    first_packet = next(
        i
        for i, (start, length) in enumerate(_positions(durations))
        if start + length > int(cut.start * 48000) + pre_skip - 480
    )
    last_packet = next(
        i
        for i, (start, _) in enumerate(_positions(durations))
        if start >= int(cut.end * 48000) + pre_skip + 2400
    )
    assert changed == list(range(first_packet + 2, last_packet + 2))
    assert info.frames == _info(staged.read_bytes()).frames
    assert _page_metadata(source.read_bytes()) == _page_metadata(staged.read_bytes())

    source_audio, staged_audio = (
        _decode(source.read_bytes()),
        _decode(staged.read_bytes()),
    )
    prefix_end = _positions(durations)[first_packet][0] - pre_skip
    assert np.array_equal(source_audio[:prefix_end], staged_audio[:prefix_end])
    quiet, peak, snr = _quality(source_audio, staged_audio, cut)
    assert quiet < (0.1 if no_margins else 0.03)
    assert peak < (0.35 if no_margins else 0.08)
    assert snr > (8 if application == "voip" else 15)


def _positions(durations: list[int]) -> list[tuple[int, int]]:
    position = 0
    result = []
    for duration in durations:
        result.append((position, duration))
        position += duration
    return result


@pytest.mark.parametrize(
    "cuts",
    [
        (CensorSpan(0.0, 0.0, 0.12, 0.2),),
        (CensorSpan(3.7, 3.8, 3.9, 4.0),),
        (
            CensorSpan(0.8, 0.9, 1.0, 1.1),
            CensorSpan(1.12, 1.2, 1.3, 1.4),
        ),
        (
            CensorSpan(0.8, 0.9, 1.0, 1.1),
            CensorSpan(2.2, 2.3, 2.4, 2.5),
        ),
    ],
)
def test_start_end_and_multiple_cut_windows(
    tmp_path: Path, cuts: tuple[CensorSpan, ...]
) -> None:
    data, _ = _synthetic_ogg()
    source, staged, _ = _write(tmp_path, data, cuts)
    before, after = _packets(source.read_bytes()), _packets(staged.read_bytes())
    changed = [
        index
        for index, pair in enumerate(zip(before, after, strict=True))
        if pair[0] != pair[1]
    ]
    assert changed
    assert _page_metadata(source.read_bytes()) == _page_metadata(staged.read_bytes())
    assert _decode(staged.read_bytes()).shape == _decode(source.read_bytes()).shape
    original_audio = _decode(source.read_bytes())
    staged_audio = _decode(staged.read_bytes())
    for cut in cuts:
        if cut.word_end > cut.word_start:
            assert _quality(original_audio, staged_audio, cut)[0] < 0.1
    runs: list[list[int]] = []
    for index in changed:
        if not runs or index != runs[-1][-1] + 1:
            runs.append([index])
        else:
            runs[-1].append(index)
    if len(cuts) == 2:
        assert len(runs) == (1 if cuts[1].start < cuts[0].end + 0.2 else 2)


def test_existing_stage_is_untouched_and_cancellation_cleans_new_stage(
    tmp_path: Path,
) -> None:
    data, _ = _synthetic_ogg()
    source, staged, info = _write_inputs(tmp_path, data)
    instruction = _instruction(info, (CensorSpan(1.0, 1.1, 1.3, 1.4),))
    staged.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        write_censored_opus(
            source,
            staged,
            instruction,
            fingerprint=fingerprint_file(source),
            pcm=info,
        )
    assert staged.read_bytes() == b"keep"
    staged.unlink()
    with pytest.raises(ReadCancelled):
        write_censored_opus(
            source,
            staged,
            instruction,
            fingerprint=fingerprint_file(source),
            pcm=info,
            cancelled=staged.exists,
        )
    assert not staged.exists()


@pytest.mark.parametrize("preceding_packet", [False, True])
def test_rewrites_packet_spanning_two_pages_and_still_decodes(
    tmp_path: Path, preceding_packet: bool
) -> None:
    data, _ = _synthetic_ogg(bitrate=256000, duration=60)
    packets = _packets(data)
    target = next(
        index
        for index, packet in enumerate(packets[2:])
        if 1.0
        <= sum(_samples_per_packet(item) for item in packets[2 : index + 2]) / 48000
        < 1.1
    )
    assert len(packets[target + 2]) > 255
    split = _split_packet_pages(data, target, preceding_packet=preceding_packet)
    assert _info(split).frames == 192000
    cut = CensorSpan(0.7, 0.8, 1.6, 1.7)
    source, staged, _ = _write(tmp_path, split, (cut,))
    assert _info(staged.read_bytes()).frames == 192000
    assert len(_decode(staged.read_bytes())) == 192000
    before, after = _packets(source.read_bytes()), _packets(staged.read_bytes())
    assert before[target + 2] != after[target + 2]
    assert len(after[target + 2]) < 255
    assert (
        _quality(_decode(source.read_bytes()), _decode(staged.read_bytes()), cut)[0]
        < 0.1
    )


def test_mixed_packet_durations_in_window_are_refused(tmp_path: Path) -> None:
    data = _mixed_duration_ogg()
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(data)
    info = _info(data)
    instruction = _instruction(info, (CensorSpan(1.15, 1.18, 1.28, 1.32),))
    with pytest.raises(UnsupportedFormat, match="mixed durations"):
        write_censored_opus(
            source,
            staged,
            instruction,
            fingerprint=fingerprint_file(source),
            pcm=info,
        )
    assert not staged.exists()


def test_nonzero_opus_head_gain_is_preserved_and_decodes(tmp_path: Path) -> None:
    data, _ = _synthetic_ogg()
    data = _set_output_gain(data, 384)
    cut = CensorSpan(1.2, 1.3, 1.5, 1.6)
    source, staged, _ = _write(tmp_path, data, (cut,))
    assert _packets(staged.read_bytes())[0] == _packets(source.read_bytes())[0]
    source_audio = _decode(source.read_bytes())
    staged_audio = _decode(staged.read_bytes())
    assert _quality(source_audio, staged_audio, cut)[0] < 0.03
    assert _quality(source_audio, staged_audio, cut)[2] > 15


@pytest.mark.parametrize("damage_start", (2.0, 1.7))
def test_rejects_outside_audio_damage_and_removes_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage_start: float
) -> None:
    data, _ = _synthetic_ogg()
    source, staged, info = _write_inputs(tmp_path, data)
    cut = CensorSpan(1.2, 1.3, 1.5, 1.6)
    encoder = av.CodecContext.create("libopus", "w")
    encoder.sample_rate = info.rate
    encoder.layout = "mono"
    encoder.format = "flt"
    encoder.bit_rate = 64000
    encoder.options = {"application": "audio", "frame_duration": "20", "dtx": "0"}
    encoder.open()
    silent_packets = []
    for index in range(5):
        frame = av.AudioFrame.from_ndarray(
            np.zeros((1, 960), dtype=np.float32), format="fltp", layout="mono"
        )
        frame.sample_rate = info.rate
        frame.pts = index * 960
        frame.time_base = Fraction(1, info.rate)
        silent_packets.extend(encoder.encode(frame))
    silent_packets.extend(encoder.encode(None))
    silent_packet = bytes(silent_packets[-1])
    real_rewrite = cast(Any, ogg_opus_writer)._rewrite

    def damage_packets(
        packets: list[bytes], pages: list[Any], changed: dict[int, bytes]
    ) -> bytes:
        durations = [_samples_per_packet(packet) for packet in packets[2:]]
        target = next(
            index
            for index, (position, _) in enumerate(_positions(durations))
            if position >= int(damage_start * info.rate)
        )
        for packet_index in range(target, target + 5):
            changed[packet_index + 2] = silent_packet
        return cast(bytes, real_rewrite(packets, pages, changed))

    monkeypatch.setattr(cast(Any, ogg_opus_writer), "_rewrite", damage_packets)
    with pytest.raises(MalformedFormat, match="outside the edit windows"):
        write_censored_opus(
            source,
            staged,
            _instruction(info, (cut,)),
            fingerprint=fingerprint_file(source),
            pcm=info,
        )
    assert not staged.exists()


def test_writer_rejects_vorbis_stale_source_and_non_silence_without_stage(
    tmp_path: Path,
) -> None:
    vorbis = encoded_ogg("vorbis")
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(vorbis)
    info = _info(vorbis)
    edit = _instruction(info, (CensorSpan(0.2, 0.3, 0.5, 0.6),))
    with pytest.raises(UnsupportedFormat):
        write_censored_opus(
            source, staged, edit, fingerprint=fingerprint_file(source), pcm=info
        )
    assert not staged.exists()

    opus = encoded_ogg("libopus")
    source.write_bytes(opus)
    info = _info(opus)
    edit = _instruction(info, (CensorSpan(0.2, 0.3, 0.5, 0.6),))
    with pytest.raises(StaleSourceEvidenceError):
        write_censored_opus(
            source,
            staged,
            edit,
            fingerprint=SourceFingerprint("blake3:wrong"),
            pcm=info,
        )
    with pytest.raises(UnsupportedFormat):
        write_censored_opus(
            source,
            staged,
            _instruction(info, edit.cuts, AudioStyle.BEEP),
            fingerprint=fingerprint_file(source),
            pcm=info,
        )
    assert not staged.exists()


def test_cancellation_removes_created_stage(tmp_path: Path) -> None:
    data = encoded_ogg("libopus")
    source, staged, info = _write_inputs(tmp_path, data)
    with pytest.raises(ReadCancelled):
        write_censored_opus(
            source,
            staged,
            _instruction(info, (CensorSpan(0.3, 0.4, 0.6, 0.7),)),
            fingerprint=fingerprint_file(source),
            pcm=info,
            cancelled=staged.exists,
        )
    assert not staged.exists()


def _write_inputs(tmp_path: Path, data: bytes) -> tuple[Path, Path, PCMFormat]:
    source, staged = tmp_path / "source.ogg", tmp_path / "staged.ogg"
    source.write_bytes(data)
    return source, staged, _info(data)
