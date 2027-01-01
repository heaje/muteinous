from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.ogg_vorbis_writer import (
    write_censored_vorbis,
)
from muteinous.plugins.video_games.formats.audio.upk_copies import (
    UpkTarget,
    index_upk,
    plan_upk_copies,
)
from muteinous.plugins.video_games.formats.audio.upk_writer import (
    write_patched_package,
)
from muteinous.plugins.video_games.formats.containers.upk import read_package
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from tests.support.upk import build_upk, synthetic_ogg


def _setup(tmp_path: Path) -> tuple[bytes, PCMFormat, AudioInstruction]:
    ogg = synthetic_ogg(12000)
    reader = OGG_FORMAT.open(io.BytesIO(ogg), len(ogg))
    try:
        pcm = reader.info
    finally:
        reader.close()
    instruction = AudioInstruction(
        SegmentKey("content", "segment"),
        AudioStyle.SILENCE,
        0.0,
        "cosine",
        (CensorSpan(0.02, 0.04, 0.05, 0.07),),
    )
    return ogg, pcm, instruction


def test_identical_packages_share_edit_and_receive_patch(tmp_path: Path) -> None:
    ogg, pcm, instruction = _setup(tmp_path)
    data = build_upk(ogg)
    left, right = tmp_path / "a.pcc", tmp_path / "b.upk"
    left.write_bytes(data)
    right.write_bytes(data)
    index = index_upk((("a.pcc", left), ("b.upk", right)))
    targets = {
        "a": UpkTarget("a.pcc", "Wave", pcm, instruction),
        "b": UpkTarget("b.upk", "Wave", pcm, instruction),
    }
    plan = plan_upk_copies(index, targets, {"a.pcc": left, "b.upk": right}.__getitem__)
    assert not plan.problems
    assert len(plan.edits) == 1
    assert len(plan.patches["a.pcc"]) == len(plan.patches["b.upk"]) == 1


def test_uncompressed_digest_cache_is_reused_between_plans(tmp_path: Path) -> None:
    ogg, pcm, instruction = _setup(tmp_path)
    package = tmp_path / "source.pcc"
    package.write_bytes(build_upk(ogg))
    index = index_upk((("source.pcc", package),))
    targets = {"target": UpkTarget("source.pcc", "Wave", pcm, instruction)}
    digests: dict[tuple[str, int, int], bytes] = {}
    plan_upk_copies(index, targets, lambda _: package, digests=digests)
    assert len(digests) == 1
    plan = plan_upk_copies(
        index,
        targets,
        lambda _: pytest.fail("cached digest should not reopen the source"),
        digests=digests,
    )
    assert not plan.problems


def test_writer_preserves_package_and_lists_decodable_replacement(
    tmp_path: Path,
) -> None:
    ogg, pcm, instruction = _setup(tmp_path)
    source, staged, censored = (
        tmp_path / "source.pcc",
        tmp_path / "stage.pcc",
        tmp_path / "censored.ogg",
    )
    source.write_bytes(build_upk(ogg))
    indexed = index_upk((("source.pcc", source),)).sounds[0]
    original = tmp_path / "original.ogg"
    original.write_bytes(ogg)
    write_censored_vorbis(
        original, censored, instruction, fingerprint=fingerprint_file(original), pcm=pcm
    )
    package_bytes = source.read_bytes()
    replacement = censored.read_bytes()
    result = write_patched_package(
        source,
        staged,
        ((indexed.offset, censored),),
        fingerprint=fingerprint_file(source),
    )
    assert result == fingerprint_file(staged)
    changed = staged.read_bytes()
    assert changed[: indexed.offset] == package_bytes[: indexed.offset]
    assert changed[indexed.offset : indexed.offset + indexed.size] == replacement
    assert (
        changed[indexed.offset + indexed.size :]
        == package_bytes[indexed.offset + indexed.size :]
    )
    assert index_upk((("staged.pcc", staged),)).sounds[0].size == indexed.size
    decoded = OGG_FORMAT.open(io.BytesIO(replacement), len(replacement))
    try:
        assert tuple(decoded.blocks())
    finally:
        decoded.close()


def test_non_target_identical_copy_refuses_edit(tmp_path: Path) -> None:
    ogg, pcm, instruction = _setup(tmp_path)
    one, two = tmp_path / "one", tmp_path / "two"
    one.write_bytes(build_upk(ogg))
    two.write_bytes(build_upk(ogg))
    index = index_upk((("one", one), ("two", two)))
    plan = plan_upk_copies(
        index,
        {"target": UpkTarget("one", "Wave", pcm, instruction)},
        {"one": one, "two": two}.__getitem__,
    )
    assert not plan.patches
    assert plan.problems["target"].value == "other-copy"
    compressed = tmp_path / "compressed"
    compressed.write_bytes(build_upk(ogg, compression="zlib"))
    index = index_upk((("one", one), ("compressed", compressed)))
    plan = plan_upk_copies(
        index,
        {"target": UpkTarget("one", "Wave", pcm, instruction)},
        {"one": one, "compressed": compressed}.__getitem__,
    )
    assert not plan.patches
    assert plan.problems["target"].value == "compressed"


def test_index_marks_modified_packages_unchecked(tmp_path: Path) -> None:
    package = tmp_path / "modified.upk"
    package.write_bytes(build_upk(synthetic_ogg(12000), licensee=7, table_gap=True))
    index = index_upk((("modified.upk", package),))
    assert index.unchecked == ("modified.upk",)


def test_compressed_target_and_unreadable_package_refuse(tmp_path: Path) -> None:
    ogg, pcm, instruction = _setup(tmp_path)
    compressed, broken = tmp_path / "compressed", tmp_path / "broken"
    compressed.write_bytes(build_upk(ogg, compression="zlib"))
    index = index_upk((("compressed", compressed),))
    plan = plan_upk_copies(
        index,
        {"target": UpkTarget("compressed", "Wave", pcm, instruction)},
        lambda _: compressed,
    )
    assert not plan.patches
    assert plan.problems["target"].value == "compressed"
    broken.write_bytes(build_upk()[:20])
    plan = plan_upk_copies(
        index_upk((("broken", broken),)),
        {"target": UpkTarget("broken", "Wave", pcm, instruction)},
        lambda _: compressed,
    )
    assert plan.problems["target"].value == "unchecked"


def test_stale_fingerprint_and_staged_corruption_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, staged = tmp_path / "source", tmp_path / "staged"
    source.write_bytes(build_upk(b"OggS" + bytes(20)))
    indexed = index_upk((("source", source),)).sounds[0]
    with pytest.raises(StaleSourceEvidenceError):
        write_patched_package(
            source,
            staged,
            ((indexed.offset, _replacement(tmp_path)),),
            fingerprint=SourceFingerprint("blake3:stale"),
        )
    replacement = _replacement(tmp_path)
    from muteinous.plugins.video_games.formats.audio import upk_writer

    original_copy = upk_writer._copy
    original_splice = upk_writer._splice
    source_data = source.read_bytes()
    source_outside_byte = source_data[24]
    replacement_inside_byte = replacement.read_bytes()[10]
    outside_mutation = bytearray(source_data)
    outside_mutation[24] ^= 1
    read_package(io.BytesIO(outside_mutation), len(outside_mutation))
    inside_mutation = bytearray(source_data)
    inside_mutation[indexed.offset + 10] ^= 1
    read_package(io.BytesIO(inside_mutation), len(inside_mutation))
    for inside in (False, True):

        def copy_and_corrupt(
            source_stream: BinaryIO,
            output_stream: BinaryIO,
            start: int,
            end: int,
            cancelled: Callable[[], bool] | None,
        ) -> None:
            original_copy(source_stream, output_stream, start, end, cancelled)
            if not inside and start == 0 and end > 24:
                output_stream.seek(24)
                output_stream.write(bytes((source_outside_byte ^ 1,)))
                output_stream.seek(0, 2)

        def splice_and_corrupt(
            replacement_path: Path,
            output_stream: BinaryIO,
            size: int,
            cancelled: Callable[[], bool] | None,
        ) -> None:
            original_splice(replacement_path, output_stream, size, cancelled)
            if inside:
                output_stream.seek(indexed.offset + 10)
                output_stream.write(bytes((replacement_inside_byte ^ 1,)))
                output_stream.seek(0, 2)

        monkeypatch.setattr(upk_writer, "_copy", copy_and_corrupt)
        monkeypatch.setattr(upk_writer, "_splice", splice_and_corrupt)
        with pytest.raises(MalformedFormat):
            write_patched_package(
                source,
                staged,
                ((indexed.offset, replacement),),
                fingerprint=fingerprint_file(source),
            )
        assert not staged.exists()
    monkeypatch.setattr(upk_writer, "_copy", original_copy)
    monkeypatch.setattr(upk_writer, "_splice", original_splice)


def _replacement(tmp_path: Path) -> Path:
    path = tmp_path / "replacement.ogg"
    path.write_bytes(b"OggS" + bytes(20))
    return path
