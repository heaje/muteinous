"""Synthetic XACT wave-bank writer contracts."""

from __future__ import annotations

import io
import struct
from pathlib import Path

import numpy as np
import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio import xwb_writer
from muteinous.plugins.video_games.formats.audio.xwb import (
    XWB_FORMAT,
    EntryPatch,
)
from muteinous.plugins.video_games.formats.audio.xwb_writer import write_patched_bank
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from tests.support.xwb import make_xwb

pytestmark = pytest.mark.portable


def _patches(raw: bytes, pcm: PCMFormat, key: str = "0") -> EntryPatch:
    listing = XWB_FORMAT.sounds
    assert listing is not None
    sound = next(
        item for item in listing(io.BytesIO(raw), len(raw)).sounds if item.key == key
    )
    return EntryPatch(
        sound.offset,
        sound.size,
        sound,  # type: ignore[arg-type]
        pcm,
        AudioInstruction(
            SegmentKey("synthetic", "synthetic-entry"),
            AudioStyle.SILENCE,
            0,
            "linear",
            (CensorSpan(0.02, 0.02, 0.04, 0.04),),
        ),
    )


def _run(raw: bytes, patch: EntryPatch, tmp_path: Path) -> bytes:
    original = tmp_path / "original.xwb"
    staged = tmp_path / "staged.xwb"
    work = tmp_path / "work"
    original.write_bytes(raw)
    work.mkdir()
    write_patched_bank(
        original,
        staged,
        [patch],
        work=work,
        fingerprint=fingerprint_file(original),
    )
    assert list(work.iterdir()) == []
    return staged.read_bytes()


def _decode(raw: bytes, patch: EntryPatch) -> bytes:
    with XWB_FORMAT.read_sound(
        io.BytesIO(raw[patch.offset : patch.offset + patch.size]), patch.sound
    ) as reader:
        return b"".join(reader.blocks())


def test_pcm_s16_changes_only_target_samples_in_multi_entry_bank(
    tmp_path: Path,
) -> None:
    first = np.full(800, 1200, dtype="<i2").tobytes()
    second = np.full(800, -900, dtype="<i2").tobytes()
    raw = make_xwb([first, second])
    patch = _patches(raw, PCMFormat(8000, 1, "s16", 800), "1")
    staged = _run(raw, patch, tmp_path)
    with XWB_FORMAT.read_sound(
        io.BytesIO(staged[patch.offset : patch.offset + patch.size]), patch.sound
    ) as reader:
        assert reader.info == PCMFormat(8000, 1, "s16", 800)
        result = np.frombuffer(b"".join(reader.blocks()), dtype="<i2")
    expected = np.frombuffer(second, dtype="<i2").copy()
    expected[160:320] = 0
    assert np.array_equal(result, expected)
    assert len(staged) == len(raw)
    assert staged[: patch.offset] == raw[: patch.offset]
    assert staged[patch.offset + patch.size :] == raw[patch.offset + patch.size :]
    assert staged[: patch.offset] == raw[: patch.offset]
    listing = XWB_FORMAT.sounds
    assert listing is not None
    before = listing(io.BytesIO(raw), len(raw))
    after = listing(io.BytesIO(staged), len(staged))
    assert after == before


def test_pcm_u8_uses_unsigned_silence(tmp_path: Path) -> None:
    raw = make_xwb(bytes([220]) * 800, bits=8)
    patch = _patches(raw, PCMFormat(8000, 1, "u8", 800))
    staged = _run(raw, patch, tmp_path)
    decoded = _decode(staged, patch)
    assert decoded[160:320] == bytes([128]) * 160
    assert decoded[:160] == bytes([220]) * 160
    assert decoded[320:] == bytes([220]) * 480


def test_ms_adpcm_mono_cuts_decoded_frames_and_preserves_other_blocks(
    tmp_path: Path,
) -> None:
    block = b"\x00" + struct.pack("<Hhh", 16, 1500, 0) + bytes(63)
    raw = make_xwb(
        block * 3, codec_tag=2, bits=0, align_field=48, duration=384, rate=8000
    )
    patch = _patches(raw, PCMFormat(8000, 1, "s16", 384))
    patch = EntryPatch(
        patch.offset,
        patch.size,
        patch.sound,
        patch.pcm,
        AudioInstruction(
            patch.instruction.segment_key,
            AudioStyle.SILENCE,
            0,
            "linear",
            (CensorSpan(0.016, 0.016, 0.032, 0.032),),
        ),
    )
    assert patch.sound.block_align == 70
    staged = _run(raw, patch, tmp_path)
    decoded = np.frombuffer(_decode(staged, patch), dtype="<i2")
    assert len(decoded) == 384
    assert np.max(np.abs(decoded[130:256])) <= 64
    assert (
        staged[patch.offset : patch.offset + 70]
        == raw[patch.offset : patch.offset + 70]
    )
    assert (
        staged[patch.offset + 140 : patch.offset + 210]
        == raw[patch.offset + 140 : patch.offset + 210]
    )


def test_ms_adpcm_nonzero_duration_below_decodable_frames_writes(
    tmp_path: Path,
) -> None:
    rng = np.random.default_rng(417)
    blocks = []
    for _ in range(3):
        header = b"\x00" + struct.pack("<Hhh", 16, 1000, -500)
        nibbles = rng.integers(0, 256, size=63, dtype=np.uint8).tobytes()
        blocks.append(header + nibbles)
    raw = make_xwb(
        b"".join(blocks),
        codec_tag=2,
        bits=0,
        align_field=48,
        duration=380,
        rate=8000,
    )
    patch = _patches(raw, PCMFormat(8000, 1, "s16", 380))

    staged = _run(raw, patch, tmp_path)

    decoded = _decode(staged, patch)
    assert len(decoded) == 380 * 2


def test_compact_bank_patch_preserves_other_entry(tmp_path: Path) -> None:
    raw = make_xwb(
        [
            np.full(800, 1000, dtype="<i2").tobytes(),
            np.full(800, 2000, dtype="<i2").tobytes(),
        ],
        compact=True,
        alignment=16,
    )
    patch = _patches(raw, PCMFormat(8000, 1, "s16", 800), "0")
    staged = _run(raw, patch, tmp_path)
    assert staged[patch.offset + patch.size :] == raw[patch.offset + patch.size :]


def test_stale_fingerprint_is_refused(tmp_path: Path) -> None:
    raw = make_xwb(np.full(800, 1000, dtype="<i2").tobytes())
    patch = _patches(raw, PCMFormat(8000, 1, "s16", 800))
    original, staged, work = (
        tmp_path / "original.xwb",
        tmp_path / "staged.xwb",
        tmp_path / "work",
    )
    original.write_bytes(raw)
    work.mkdir()
    fingerprint = fingerprint_file(original)
    original.write_bytes(raw + b"changed")
    with pytest.raises(StaleSourceEvidenceError):
        write_patched_bank(
            original,
            staged,
            [patch],
            work=work,
            fingerprint=fingerprint,
        )


@pytest.mark.parametrize("damage", ["skip", "outside"])
def test_splice_damage_is_detected_and_cleaned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    raw = make_xwb(np.full(800, 1000, dtype="<i2").tobytes())
    patch = _patches(raw, PCMFormat(8000, 1, "s16", 800))
    original, staged, work = (
        tmp_path / "original.xwb",
        tmp_path / "staged.xwb",
        tmp_path / "work",
    )
    original.write_bytes(raw)
    work.mkdir()

    def sabotaged(
        wave: Path,
        output: object,
        header_size: int,
        size: int,
        cancelled: object,
    ) -> None:
        if damage == "skip":
            output.write(raw[patch.offset : patch.offset + patch.size])  # type: ignore[attr-defined]
            return
        stream = output
        stream.seek(0)  # type: ignore[attr-defined]
        stream.write(b"!")  # type: ignore[attr-defined]
        stream.seek(patch.offset + patch.size)  # type: ignore[attr-defined]

    monkeypatch.setattr(xwb_writer, "_splice", sabotaged)
    with pytest.raises(MalformedFormat):
        write_patched_bank(
            original,
            staged,
            [patch],
            work=work,
            fingerprint=fingerprint_file(original),
        )
    assert not staged.exists()
    assert list(work.iterdir()) == []
