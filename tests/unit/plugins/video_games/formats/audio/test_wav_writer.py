"""Contract tests for staged PCM WAV censorship."""

import struct
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Callable

import pytest

from muteinous.core.audio.pcm import (
    BLOCK_FRAMES,
    CensorSpan,
    PCMFormat,
    span_frames,
)
from muteinous.core.filtering.audio_edits import (
    AudioInstruction,
    render_audio_instruction,
)
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    fingerprint_file,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.audio.wav_writer import (
    write_censored_wav,
)
from muteinous.plugins.video_games.formats.errors import (
    ReadCancelled,
    UnsupportedFormat,
)
from tests.unit.plugins.video_games.formats.audio.test_wav_compressed import _encoded

pytestmark = pytest.mark.portable
GUID = struct.pack("<I", 1) + b"\0\0\x10\0\x80\0\0\xaa\0\x38\x9b\x71"


def chunk(name: bytes, body: bytes, pad: bool = True) -> bytes:
    return (
        name
        + struct.pack("<I", len(body))
        + body
        + (b"\x91" if pad and len(body) & 1 else b"")
    )


def make_wav(
    data: bytes,
    *,
    bits: int = 16,
    channels: int = 1,
    tag: int = 1,
    extensible: bool = False,
    mask: int = 0,
    align: int | None = None,
    after: bytes = b"",
    padded: bool = True,
) -> bytes:
    width = bits // 8
    block_align = channels * width if align is None else align
    fmt = struct.pack(
        "<HHIIHH",
        0xFFFE if extensible else tag,
        channels,
        8000,
        8000 * block_align,
        block_align,
        bits,
    )
    if extensible:
        fmt += struct.pack("<HHI", 22, bits, mask) + GUID
    body = (
        b"WAVE"
        + chunk(b"fmt ", fmt)
        + chunk(b"JUNK", b"x")
        + chunk(b"data", data, padded)
        + after
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def instruction(
    info: PCMFormat, style: AudioStyle = AudioStyle.SILENCE
) -> AudioInstruction:
    duration = info.frames / info.rate
    start, word_start = duration * 0.1, duration * 0.3
    word_end, end = duration * 0.7, duration * 0.9
    return AudioInstruction(
        SegmentKey("content", "segment"),
        style,
        duration * 0.1,
        "cosine",
        (CensorSpan(start, word_start, word_end, end),),
    )


def apply(
    tmp_path: Path,
    raw: bytes,
    *,
    style: AudioStyle = AudioStyle.SILENCE,
    pcm: PCMFormat | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[Path, Path, SourceFingerprint, PCMFormat]:
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    source.write_bytes(raw)
    info = read_info(source, len(raw))
    expected_pcm = info if pcm is None else pcm
    result = write_censored_wav(
        source,
        staged,
        instruction(info, style),
        fingerprint=fingerprint_file(source),
        pcm=expected_pcm,
        cancelled=cancelled,
    )
    return source, staged, result, info


def read_info(path: Path, size: int) -> PCMFormat:
    with path.open("rb") as stream:
        reader = WAV_FORMAT.open(stream, size)
        try:
            return reader.info
        finally:
            reader.close()


@pytest.mark.parametrize(
    ("bits", "tag", "channels", "extensible", "mask", "sample"),
    [
        (8, 1, 1, False, 0, b"\x00"),
        (16, 1, 1, False, 0, struct.pack("<h", 1000)),
        (24, 1, 1, False, 0, (1000).to_bytes(3, "little", signed=True)),
        (32, 1, 1, False, 0, struct.pack("<i", 1000)),
        (32, 3, 1, False, 0, struct.pack("<f", 0.75)),
        (64, 3, 1, False, 0, struct.pack("<d", 0.75)),
        (16, 1, 2, False, 0, struct.pack("<hh", 1000, -1000)),
        (16, 1, 2, True, 3, struct.pack("<hh", 1000, -1000)),
        (
            16,
            1,
            6,
            True,
            0x3F,
            struct.pack("<hhhhhh", 1000, -1000, 500, -500, 200, -200),
        ),
    ],
)
def test_layouts_preserve_everything_outside_edited_frames(
    tmp_path: Path,
    bits: int,
    tag: int,
    channels: int,
    extensible: bool,
    mask: int,
    sample: bytes,
) -> None:
    data = sample * 10
    after = chunk(b"TAIL", b"odd") + chunk(b"LIST", b"later")
    raw = make_wav(
        data,
        bits=bits,
        tag=tag,
        channels=channels,
        extensible=extensible,
        mask=mask,
        after=after,
    )
    source, staged, _, info = apply(tmp_path, raw)
    assert source.read_bytes() == raw
    result = staged.read_bytes()
    data_header = raw.index(b"data")
    data_start = data_header + 8
    edit = instruction(info)
    ((first, last),) = span_frames(info, edit.cuts)
    assert len(result) == len(raw)
    assert result[:data_start] == raw[:data_start]
    assert (
        result[data_start : data_start + first * info.frame_bytes]
        == raw[data_start : data_start + first * info.frame_bytes]
    )
    assert (
        result[data_start + last * info.frame_bytes :]
        == raw[data_start + last * info.frame_bytes :]
    )
    with staged.open("rb") as stream:
        reader = WAV_FORMAT.open(stream, len(result))
        try:
            assert b"".join(reader.blocks()) == b"".join(
                render_audio_instruction(
                    info,
                    [data],
                    edit,
                    read_frames=lambda start, count: data[
                        start * info.frame_bytes : (start + count) * info.frame_bytes
                    ],
                )
            )
        finally:
            reader.close()
    silence = (b"\x80" if info.representation == "u8" else bytes(info.width)) * channels
    word_start = round(info.frames * 0.3)
    word_end = round(info.frames * 0.7)
    assert result[
        data_start + word_start * info.frame_bytes : data_start
        + word_end * info.frame_bytes
    ] == silence * (word_end - word_start)


@pytest.mark.parametrize("style", [AudioStyle.BEEP, AudioStyle.REVERSED])
def test_other_styles_use_shared_renderer(tmp_path: Path, style: AudioStyle) -> None:
    data = struct.pack("<" + "h" * 10, *range(100, 110))
    source, staged, _, info = apply(tmp_path, make_wav(data), style=style)
    raw, result = source.read_bytes(), staged.read_bytes()
    data_start = raw.index(b"data") + 8
    edit = instruction(info, style)
    expected = b"".join(
        render_audio_instruction(
            info,
            [
                data[
                    first * info.frame_bytes : min(first + BLOCK_FRAMES, info.frames)
                    * info.frame_bytes
                ]
                for first in range(0, info.frames, BLOCK_FRAMES)
            ],
            edit,
            read_frames=lambda start, count: data[
                start * info.frame_bytes : (start + count) * info.frame_bytes
            ],
        )
    )
    assert result[data_start : data_start + len(data)] == expected


def test_reversed_multiblock_cut_matches_renderer_and_preserves_outside(
    tmp_path: Path,
) -> None:
    info = PCMFormat(8000, 2, "s16", 3 * BLOCK_FRAMES + 5)
    samples = [((index * 31) % 30000) - 15000 for index in range(info.frames * 2)]
    data = struct.pack("<" + "h" * len(samples), *samples)
    raw = make_wav(data, channels=2)
    start, word_start = (BLOCK_FRAMES - 4) / info.rate, (BLOCK_FRAMES - 2) / info.rate
    word_end, end = (BLOCK_FRAMES + 3) / info.rate, (BLOCK_FRAMES + 5) / info.rate
    edit = AudioInstruction(
        SegmentKey("content", "segment"),
        AudioStyle.REVERSED,
        0.00025,
        "cosine",
        (CensorSpan(start, word_start, word_end, end),),
    )
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    source.write_bytes(raw)
    write_censored_wav(
        source,
        staged,
        edit,
        fingerprint=fingerprint_file(source),
        pcm=info,
    )
    result = staged.read_bytes()
    data_start = raw.index(b"data") + 8
    expected = b"".join(
        render_audio_instruction(
            info,
            [
                data[
                    first * info.frame_bytes : min(first + BLOCK_FRAMES, info.frames)
                    * info.frame_bytes
                ]
                for first in range(0, info.frames, BLOCK_FRAMES)
            ],
            edit,
            read_frames=lambda first, count: data[
                first * info.frame_bytes : (first + count) * info.frame_bytes
            ],
        )
    )
    assert result[data_start : data_start + len(data)] == expected
    start_frame, end_frame = span_frames(info, edit.cuts)[0]
    assert (
        result[data_start : data_start + start_frame * info.frame_bytes]
        == data[: start_frame * info.frame_bytes]
    )
    assert (
        result[data_start + end_frame * info.frame_bytes :]
        == raw[data_start + end_frame * info.frame_bytes :]
    )


def test_refuses_raw_bytes_that_differ_from_decoded_pcm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.audio.wav_writer as writer

    data = struct.pack("<" + "h" * 10, *range(100, 110))
    raw = make_wav(data, after=chunk(b"TAIL", b"padding"))
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    source.write_bytes(raw)
    info = read_info(source, len(raw))
    data_start = raw.index(b"data") + 8
    shifted_start = data_start + info.frame_bytes
    assert shifted_start + len(data) <= len(raw)
    assert raw[shifted_start : shifted_start + len(data)] != data
    monkeypatch.setattr(
        writer,
        "_data_layout",
        lambda stream, size: (shifted_start, len(data), info.frame_bytes),
    )
    with pytest.raises(UnsupportedFormat, match="decoded samples"):
        write_censored_wav(
            source,
            staged,
            instruction(info),
            fingerprint=fingerprint_file(source),
            pcm=info,
        )
    assert not staged.exists()


def assert_outside_preserved(
    raw: bytes, result: bytes, info: PCMFormat, edit: AudioInstruction
) -> None:
    data_start = raw.index(b"data") + 8
    ((first, last),) = span_frames(info, edit.cuts)
    assert len(result) == len(raw)
    assert (
        result[: data_start + first * info.frame_bytes]
        == raw[: data_start + first * info.frame_bytes]
    )
    assert (
        result[data_start + last * info.frame_bytes :]
        == raw[data_start + last * info.frame_bytes :]
    )


@pytest.mark.parametrize("quirk", ["unpadded-odd", "cut-short-partial", "small-align"])
def test_reader_accepted_quirks_preserve_all_unedited_bytes(
    tmp_path: Path, quirk: str
) -> None:
    if quirk == "unpadded-odd":
        raw = make_wav(bytes(range(9)), bits=8, padded=False)
    elif quirk == "cut-short-partial":
        raw = make_wav(struct.pack("<hhh", 1, 2, 3) + b"\x7f", padded=False)
        data_header = raw.index(b"data")
        raw = raw[: data_header + 4] + struct.pack("<I", 8) + raw[data_header + 8 :]
        assert (
            struct.unpack_from("<I", raw, data_header + 4)[0]
            > len(raw) - data_header - 8
        )
        assert raw[data_header + 8 + 6 :] == b"\x7f"
    else:
        raw = make_wav(struct.pack("<" + "h" * 10, *range(10)), align=1)
    source, staged, _, info = apply(tmp_path, raw)
    assert source.read_bytes() == raw
    assert_outside_preserved(raw, staged.read_bytes(), info, instruction(info))


@pytest.mark.parametrize(
    "kind", ["compressed", "large-align", "two-data", "fingerprint", "pcm"]
)
def test_refusals_leave_no_staged_file(tmp_path: Path, kind: str) -> None:
    payload = struct.pack("<" + "h" * 10, *range(10))
    raw = (
        _encoded("adpcm_ima_wav", 1)
        if kind == "compressed"
        else make_wav(payload, align=4 if kind == "large-align" else None)
    )
    if kind == "two-data":
        raw = raw.replace(
            chunk(b"data", payload), chunk(b"data", payload) + chunk(b"data", payload)
        )
    source, staged = tmp_path / "source.wav", tmp_path / "out.wav"
    source.write_bytes(raw)
    pcm = PCMFormat(8000, 1, "s16", 10)
    if kind != "compressed":
        pcm = read_info(source, len(raw))
    fp = fingerprint_file(source)
    if kind == "fingerprint":
        fp = SourceFingerprint("blake3:wrong")
    if kind == "pcm":
        pcm = PCMFormat(8000, 1, "s16", 9)
    expected_error, reason = {
        "compressed": (UnsupportedFormat, "uncompressed"),
        "large-align": (UnsupportedFormat, "padding"),
        "two-data": (UnsupportedFormat, "exactly one data"),
        "fingerprint": (StaleSourceEvidenceError, "fingerprint"),
        "pcm": (StaleSourceEvidenceError, "PCM"),
    }[kind]
    with pytest.raises(expected_error, match=reason):
        write_censored_wav(source, staged, instruction(pcm), fingerprint=fp, pcm=pcm)
    assert not staged.exists()


def test_existing_staged_and_source_destinations_are_untouched(tmp_path: Path) -> None:
    raw = make_wav(struct.pack("<" + "h" * 10, *range(10)))
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    source.write_bytes(raw)
    staged.write_bytes(b"kept")
    with pytest.raises(FileExistsError):
        apply_existing(source, staged, raw)
    assert staged.read_bytes() == b"kept"
    pcm = read_info(source, len(raw))
    with pytest.raises(FileExistsError):
        write_censored_wav(
            source,
            source,
            instruction(pcm),
            fingerprint=fingerprint_file(source),
            pcm=pcm,
        )
    assert source.read_bytes() == raw


def apply_existing(source: Path, staged: Path, raw: bytes) -> SourceFingerprint:
    pcm = read_info(source, len(raw))
    return write_censored_wav(
        source, staged, instruction(pcm), fingerprint=fingerprint_file(source), pcm=pcm
    )


def test_cancellation_removes_created_stage(tmp_path: Path) -> None:
    raw = make_wav(struct.pack("<" + "h" * 100, *range(100)))
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    source.write_bytes(raw)
    pcm = read_info(source, len(raw))

    def cancel() -> bool:
        return staged.exists()

    with pytest.raises(ReadCancelled):
        write_censored_wav(
            source,
            staged,
            instruction(pcm),
            fingerprint=fingerprint_file(source),
            pcm=pcm,
            cancelled=cancel,
        )
    assert not staged.exists()


def test_cancellation_during_verification_removes_stage(tmp_path: Path) -> None:
    raw = make_wav(struct.pack("<" + "h" * 100, *range(100)))
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    source.write_bytes(raw)
    pcm = read_info(source, len(raw))

    def cancel() -> bool:
        return staged.exists() and staged.stat().st_size == len(raw)

    with pytest.raises(ReadCancelled):
        write_censored_wav(
            source,
            staged,
            instruction(pcm),
            fingerprint=fingerprint_file(source),
            pcm=pcm,
            cancelled=cancel,
        )
    assert not staged.exists()


def test_source_change_during_write_removes_stage(tmp_path: Path) -> None:
    raw = make_wav(struct.pack("<" + "h" * 100, *range(100)))
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    source.write_bytes(raw)
    pcm = read_info(source, len(raw))
    changed = False

    def modify() -> bool:
        nonlocal changed
        if staged.exists() and not changed:
            changed = True
            with source.open("r+b") as stream:
                stream.seek(0)
                stream.write(b"R")
        return False

    with pytest.raises(UnstableSourceError, match="changed"):
        write_censored_wav(
            source,
            staged,
            instruction(pcm),
            fingerprint=fingerprint_file(source),
            pcm=pcm,
            cancelled=modify,
        )
    assert changed and not staged.exists()


def test_renderer_outside_change_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.audio.wav_writer as writer

    raw = make_wav(struct.pack("<" + "h" * 10, *range(10)))
    source, staged = tmp_path / "source.wav", tmp_path / "staged.wav"
    source.write_bytes(raw)
    pcm = read_info(source, len(raw))
    original = getattr(writer, "render_audio_instruction")

    def corrupt(
        info: PCMFormat,
        blocks: Iterable[bytes],
        edit: AudioInstruction,
        *,
        read_frames: Callable[[int, int], bytes],
    ) -> Iterator[bytes]:
        rendered = iter(original(info, blocks, edit, read_frames=read_frames))
        first = bytearray(next(rendered))
        first[0] ^= 0x01
        yield bytes(first)
        yield from rendered

    monkeypatch.setattr(writer, "render_audio_instruction", corrupt)
    with pytest.raises(ValueError, match="Staged"):
        write_censored_wav(
            source,
            staged,
            instruction(pcm),
            fingerprint=fingerprint_file(source),
            pcm=pcm,
        )
    assert not staged.exists()
