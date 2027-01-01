"""Contract tests for in-place SEAD HCA writing."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio import hca
from muteinous.plugins.video_games.formats.audio.sead_writer import (
    SeadPatch,
    sead_materials,
    write_censored_sead,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.audio_banks import sead_hca_bank
from tests.support.hca import hca_stream

pytestmark = pytest.mark.portable


def _patch(
    index: int = 1,
    *,
    start: float = 0.02,
    end: float = 0.024,
    channels: int = 1,
    style: AudioStyle = AudioStyle.SILENCE,
) -> SeadPatch:
    info = PCMFormat(48000, channels, "f32", 8192)
    cut = CensorSpan(start, start, end, end)
    instruction = AudioInstruction(
        SegmentKey("synthetic", "sample"), style, 0, "cosine", (cut,)
    )
    return SeadPatch(index, info, instruction)


def _write(
    tmp_path: Path, data: bytes, patches: tuple[SeadPatch, ...]
) -> tuple[Path, Path, SourceFingerprint]:
    source, staged = tmp_path / "input.sab", tmp_path / "staged.sab"
    source.write_bytes(data)
    result = write_censored_sead(
        source, staged, patches, fingerprint=fingerprint_file(source)
    )
    return source, staged, result


def test_sead_materials_lists_unsupported_hca_without_parsing_it(
    tmp_path: Path,
) -> None:
    data = sead_hca_bank(versions=[0x0300, 0x0200])
    materials = sead_materials(io.BytesIO(data), len(data))
    assert [material.index for material in materials] == [1, 2]
    source, staged, _ = _write(tmp_path, data, (_patch(2),))
    assert staged.stat().st_size == source.stat().st_size


def test_sead_censors_material_with_encrypted_or_unsupported_neighbor(
    tmp_path: Path,
) -> None:
    data = sead_hca_bank(versions=[0x0300, 0x0200], flags=[0, 0])
    source, staged, _ = _write(tmp_path, data, (_patch(2),))
    assert staged.stat().st_size == source.stat().st_size


def test_encrypted_material_and_non_hca_refuse(tmp_path: Path) -> None:
    encrypted = sead_hca_bank(flags=[1])
    source = tmp_path / "encrypted.sab"
    source.write_bytes(encrypted)
    with pytest.raises(UnsupportedFormat):
        write_censored_sead(
            source,
            tmp_path / "encrypted-out.sab",
            (_patch(),),
            fingerprint=fingerprint_file(source),
        )
    non_hca = sead_hca_bank(codecs=[3])
    source.write_bytes(non_hca)
    with pytest.raises(UnsupportedFormat):
        write_censored_sead(
            source,
            tmp_path / "non-hca.sab",
            (_patch(),),
            fingerprint=fingerprint_file(source),
        )


def test_shared_extent_requires_all_copies_and_merges_when_patched(
    tmp_path: Path,
) -> None:
    bank = sead_hca_bank(versions=[0x0200, 0x0200], shared=True)
    source = tmp_path / "shared.sab"
    source.write_bytes(bank)
    with pytest.raises(UnsupportedFormat):
        write_censored_sead(
            source,
            tmp_path / "partial.sab",
            (_patch(1),),
            fingerprint=fingerprint_file(source),
        )
    output = tmp_path / "all.sab"
    result = write_censored_sead(
        source,
        output,
        (_patch(1), _patch(2, start=0.10, end=0.104)),
        fingerprint=fingerprint_file(source),
    )
    assert output.stat().st_size == source.stat().st_size
    assert result == fingerprint_file(output)


def test_stale_fingerprint_refuses(tmp_path: Path) -> None:
    source = tmp_path / "source.sab"
    source.write_bytes(sead_hca_bank())
    stale = fingerprint_file(source)
    source.write_bytes(sead_hca_bank(flags=[1]))
    with pytest.raises(StaleSourceEvidenceError):
        write_censored_sead(
            source, tmp_path / "staged.sab", (_patch(),), fingerprint=stale
        )


def test_defeated_silent_frame_fails_and_removes_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.sab"
    source.write_bytes(sead_hca_bank())
    original_frame = hca_stream()[1][:128]
    monkeypatch.setattr(hca, "_silent_frame", lambda size: original_frame[:size])
    staged = tmp_path / "staged.sab"
    with pytest.raises(MalformedFormat):
        write_censored_sead(
            source, staged, (_patch(),), fingerprint=fingerprint_file(source)
        )
    assert not staged.exists()
