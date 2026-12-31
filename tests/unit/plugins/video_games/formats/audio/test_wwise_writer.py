"""Contract tests for in-place Wwise PCM media censorship."""

import struct
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import (
    AudioInstruction,
    render_audio_instruction,
)
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.bnk import read_bank
from muteinous.plugins.video_games.formats.audio.wwise_vorbis import (
    censored_vorbis_blocks,
)
from muteinous.plugins.video_games.formats.audio.wwise_writer import (
    MediaPatch,
    parse_media,
    write_patched_file,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.wwise import stand_in_provider
from tests.support.wwise_banks import build_bank
from tests.support.wwise_vorbis import build_vorbis_wem

pytestmark = pytest.mark.portable


def _chunk(name: bytes, payload: bytes) -> bytes:
    return name + struct.pack("<I", len(payload)) + payload


def _media(*, tag: int = 0xFFFE, marker: bytes = b"JUNK") -> bytes:
    channels, rate = 1, 8000
    fmt = struct.pack("<HHIIHH", tag, channels, rate, rate * 2, 2, 16)
    if tag == 0xFFFE:
        fmt += bytes(8)
    samples = struct.pack("<16h", *range(1, 17))
    body = (
        b"WAVE"
        + _chunk(b"fmt ", fmt)
        + _chunk(marker, b"kept")
        + _chunk(b"smpl", b"loop")
    )
    body += _chunk(b"data", samples)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _instruction() -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("content", "segment"),
        AudioStyle.SILENCE,
        0.0,
        "linear",
        (CensorSpan(0.00025, 0.0005, 0.001, 0.00125),),
    )


def _write(
    original: Path,
    staged: Path,
    patch: MediaPatch,
    source_path: Path | None = None,
) -> tuple[SourceFingerprint, SourceFingerprint]:
    source_path = source_path or original
    return write_patched_file(
        original,
        staged,
        [patch],
        lambda _name: source_path,
        expected=fingerprint_file(original),
    )


def test_loose_media_changes_only_censored_samples_and_preserves_size(
    tmp_path: Path,
) -> None:
    original = tmp_path / "loose.wem"
    staged = tmp_path / "loose-staged.wem"
    raw = _media()
    original.write_bytes(raw)
    patch = MediaPatch(0, len(raw), "media", 0, len(raw), _instruction())
    _write(original, staged, patch)
    result = staged.read_bytes()
    assert len(result) == len(raw)
    with original.open("rb") as stream:
        media = parse_media(stream, 0, len(raw))
    assert media is not None and media.pcm16 and media.complete
    assert result[: media.data_offset] == raw[: media.data_offset]
    assert media.data_offset is not None and media.data_size is not None
    assert (
        result[media.data_offset + media.data_size :]
        == raw[media.data_offset + media.data_size :]
    )
    assert result != raw
    assert b"smpl" in result


def test_bank_changes_only_selected_media_and_keeps_index(tmp_path: Path) -> None:
    first, second = _media(), _media()
    raw = build_bank([(11, first), (22, second)])
    original, staged = tmp_path / "bank.bnk", tmp_path / "bank-staged.bnk"
    original.write_bytes(raw)
    with original.open("rb") as stream:
        entries = read_bank(stream, 0, len(raw))
    target = entries[0]
    _write(
        original,
        staged,
        MediaPatch(
            target.offset,
            target.size,
            "first",
            target.offset,
            target.size,
            _instruction(),
        ),
    )
    with staged.open("rb") as stream:
        assert read_bank(stream, 0, len(raw)) == entries
    result = staged.read_bytes()
    assert (
        result[target.offset : target.offset + target.size]
        != raw[target.offset : target.offset + target.size]
    )
    other = entries[1]
    assert (
        result[other.offset : other.offset + other.size]
        == raw[other.offset : other.offset + other.size]
    )


def test_truncated_prefetch_copy_uses_complete_source_media(tmp_path: Path) -> None:
    full = _media()
    source = tmp_path / "source.wem"
    original, staged = tmp_path / "container.bin", tmp_path / "container-staged.bin"
    source.write_bytes(full)
    prefix = full[: len(full) - 5]
    original.write_bytes(b"head" + prefix + b"tail")
    patch = MediaPatch(4, len(prefix), "full", 0, len(full), _instruction())
    _write(original, staged, patch, source)
    output = staged.read_bytes()
    assert output[:4] == b"head" and output[-4:] == b"tail"
    assert len(output) == len(original.read_bytes())
    assert output[4:] != original.read_bytes()[4:]


def test_premise_mismatch_refuses_staging(tmp_path: Path) -> None:
    original, media_file, staged = (
        tmp_path / "original",
        tmp_path / "media",
        tmp_path / "staged",
    )
    original.write_bytes(b"x" + _media())
    mismatched = bytearray(_media())
    mismatched[-1] ^= 1
    media_file.write_bytes(mismatched)
    patch = MediaPatch(1, len(_media()), "media", 0, len(_media()), _instruction())
    with pytest.raises(StaleSourceEvidenceError):
        write_patched_file(
            original, staged, [patch], lambda _name: media_file, expected=None
        )
    assert not staged.exists()


def test_non_pcm_media_is_refused(tmp_path: Path) -> None:
    raw = _media(tag=2)
    original, staged = tmp_path / "compressed", tmp_path / "staged"
    original.write_bytes(raw)
    patch = MediaPatch(0, len(raw), "media", 0, len(raw), _instruction())
    with pytest.raises(UnsupportedFormat):
        _write(original, staged, patch)
    assert not staged.exists()


def test_staged_damage_outside_cut_is_detected_and_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.audio.wwise_writer as writer

    raw = _media() + b"tail"
    original, staged = tmp_path / "original", tmp_path / "staged"
    original.write_bytes(raw)
    patch = MediaPatch(0, len(raw) - 4, "media", 0, len(raw) - 4, _instruction())
    copy_step = writer._copy_step

    def damaged(
        source: BinaryIO,
        output: BinaryIO,
        start: int,
        end: int,
        cancelled: object,
    ) -> None:
        copy_step(source, output, start, end, cancelled)  # type: ignore[arg-type]
        if end > start:
            output.seek(start)
            output.write(b"!")
            output.seek(0, 2)

    monkeypatch.setattr(writer, "_copy_step", damaged)
    with pytest.raises(MalformedFormat):
        _write(original, staged, patch)
    assert not staged.exists()


def test_damaged_render_outside_cut_is_refused_and_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.audio.wwise_writer as writer

    raw = _media()
    original, staged = tmp_path / "original", tmp_path / "staged"
    original.write_bytes(raw)
    patch = MediaPatch(0, len(raw), "media", 0, len(raw), _instruction())

    def damaged(
        info: PCMFormat,
        blocks: Iterable[bytes],
        instruction: AudioInstruction,
        *,
        read_frames: Callable[[int, int], bytes],
    ) -> Iterator[bytes]:
        for block in render_audio_instruction(
            info, blocks, instruction, read_frames=read_frames
        ):
            output = bytearray(block)
            output[0] ^= 1
            yield bytes(output)

    monkeypatch.setattr(writer, "render_audio_instruction", damaged, raising=False)
    with pytest.raises(MalformedFormat):
        _write(original, staged, patch)
    assert not staged.exists()


def test_duplicate_patches_are_accepted_and_partial_overlap_is_refused(
    tmp_path: Path,
) -> None:
    raw = _media()
    original, staged = tmp_path / "original", tmp_path / "staged"
    original.write_bytes(raw)
    patch = MediaPatch(0, len(raw), "media", 0, len(raw), _instruction())
    _write(original, staged, patch)
    duplicate_staged = tmp_path / "duplicate-staged"
    write_patched_file(
        original,
        duplicate_staged,
        [patch, patch],
        lambda _name: original,
        expected=fingerprint_file(original),
    )
    assert duplicate_staged.read_bytes() == staged.read_bytes()

    overlap = MediaPatch(1, len(raw) - 1, "media", 0, len(raw) - 1, _instruction())
    overlap_staged = tmp_path / "overlap-staged"
    with pytest.raises(UnsupportedFormat):
        write_patched_file(
            original,
            overlap_staged,
            [patch, overlap],
            lambda _name: original,
            expected=fingerprint_file(original),
        )
    assert not overlap_staged.exists()


def test_vorbis_writer_checks_bytes_and_decoded_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.audio.wwise_vorbis as vorbis
    import muteinous.plugins.video_games.formats.audio.wwise_writer as writer

    raw = build_vorbis_wem()
    original, staged = tmp_path / "original.wem", tmp_path / "staged.wem"
    original.write_bytes(raw)
    patch = MediaPatch(0, len(raw), "media", 0, len(raw), _instruction())
    decoder = stand_in_provider()
    write_patched_file(
        original,
        staged,
        [patch],
        lambda _name: original,
        expected=None,
        decoder=decoder,
    )
    assert staged.read_bytes() != raw

    missing = tmp_path / "missing.wem"
    with pytest.raises(UnsupportedFormat, match="vgmstream"):
        write_patched_file(
            original, missing, [patch], lambda _name: original, expected=None
        )
    assert not missing.exists()

    defeated = tmp_path / "defeated.wem"
    monkeypatch.setattr(vorbis, "_selection", lambda *_args: set())
    with pytest.raises(MalformedFormat):
        write_patched_file(
            original,
            defeated,
            [patch],
            lambda _name: original,
            expected=None,
            decoder=decoder,
        )
    assert not defeated.exists()

    monkeypatch.undo()
    corrupted = tmp_path / "corrupted.wem"
    render = censored_vorbis_blocks

    def damaged(*args: object, **kwargs: object) -> Iterator[bytes]:
        blocks = iter(render(*args, **kwargs))  # type: ignore[arg-type]
        first = bytearray(next(blocks))
        first[0] ^= 1
        yield bytes(first)
        yield from blocks

    monkeypatch.setattr(writer, "censored_vorbis_blocks", damaged)
    with pytest.raises(MalformedFormat):
        write_patched_file(
            original,
            corrupted,
            [patch],
            lambda _name: original,
            expected=None,
            decoder=decoder,
        )
    assert not corrupted.exists()


def test_vorbis_writer_cancels_while_rendered_blocks_are_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import muteinous.plugins.video_games.formats.audio.wwise_writer as writer

    raw = build_vorbis_wem()
    original, staged = tmp_path / "original.wem", tmp_path / "cancelled.wem"
    original.write_bytes(raw)
    patch = MediaPatch(0, len(raw), "media", 0, len(raw), _instruction())
    rendering = False

    def cancelled() -> bool:
        return rendering

    render = writer.censored_blocks

    def cancel_after_render(*args: object, **kwargs: object) -> Iterator[bytes]:
        nonlocal rendering
        assert kwargs["cancelled"] is cancelled
        for block in render(*args, **kwargs):  # type: ignore[arg-type]
            rendering = True
            yield block

    monkeypatch.setattr(writer, "censored_blocks", cancel_after_render)
    with pytest.raises(ReadCancelled):
        write_patched_file(
            original,
            staged,
            [patch],
            lambda _name: original,
            expected=None,
            cancelled=cancelled,
        )
    assert not staged.exists()
