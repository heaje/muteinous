"""Contracts for XACT wave-bank duplicate censorship planning."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.audio.xwb_copies import (
    XwbPlan,
    XwbTarget,
    index_xwb,
    plan_xwb_copies,
)
from tests.support.xwb import make_xwb

pytestmark = pytest.mark.portable


def _instruction(start: float) -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("synthetic", "xwb:voice"),
        AudioStyle.SILENCE,
        0,
        "linear",
        (CensorSpan(start, start + 0.01, start + 0.02, start + 0.03),),
    )


def _target(path: str, key: str = "0", start: float = 0.0) -> XwbTarget:
    return XwbTarget(path, key, PCMFormat(8000, 1, "s16", 4), _instruction(start))


def _plan(
    tmp_path: Path, files: dict[str, bytes], targets: dict[str, XwbTarget]
) -> XwbPlan:
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
    index = index_xwb((name, tmp_path / name) for name in files)
    return plan_xwb_copies(index, targets, lambda name: tmp_path / name)


def test_duplicate_bank_entry_requires_every_copy_targeted(tmp_path: Path) -> None:
    bank = make_xwb(bytes(8))
    (tmp_path / "a.xwb").write_bytes(bank)
    indexed = index_xwb((("a.xwb", tmp_path / "a.xwb"),))
    assert indexed.entries[0].sound is not None
    assert (
        indexed.entries[0].sound.codec,
        indexed.entries[0].sound.channels,
        indexed.entries[0].sound.rate,
        indexed.entries[0].sound.block_align,
        indexed.entries[0].length,
    ) == ("pcm-s16le", 1, 8000, 2, 8)
    plan = _plan(tmp_path, {"a.xwb": bank, "b.xwb": bank}, {"line": _target("a.xwb")})
    assert plan.problems == {"line": CopyProblem.OTHER_COPY}
    assert not plan.patches


def test_targeted_duplicate_entries_merge_instructions(tmp_path: Path) -> None:
    bank = make_xwb(bytes(8))
    plan = _plan(
        tmp_path,
        {"a.xwb": bank, "b.xwb": bank},
        {"first": _target("a.xwb", start=0), "second": _target("b.xwb", start=0.1)},
    )
    assert not plan.problems
    assert len(plan.patches["a.xwb"]) == len(plan.patches["b.xwb"]) == 1
    assert len(plan.instructions["first"].cuts) == 2
    assert plan.instructions["first"] == plan.instructions["second"]


def test_identical_extent_is_one_patch_but_all_entries_are_required(
    tmp_path: Path,
) -> None:
    raw = bytearray(make_xwb((bytes(8), bytes(8))))
    meta_offset = struct.unpack_from("<I", raw, 20)[0]
    struct.pack_into("<I", raw, meta_offset + 24 + 8, 0)
    bank = bytes(raw)
    plan = _plan(
        tmp_path,
        {"same.xwb": bank},
        {"one": _target("same.xwb"), "two": _target("same.xwb", "1", 0.1)},
    )
    assert not plan.problems
    assert len(plan.patches["same.xwb"]) == 1

    missing = _plan(tmp_path, {"same.xwb": bank}, {"one": _target("same.xwb")})
    assert missing.problems == {"one": CopyProblem.OTHER_COPY}


def test_partial_overlap_is_layout(tmp_path: Path) -> None:
    raw = bytearray(make_xwb((bytes(8), bytes(8))))
    meta_offset = struct.unpack_from("<I", raw, 20)[0]
    struct.pack_into("<I", raw, meta_offset + 24 + 8, 4)
    plan = _plan(
        tmp_path, {"overlap.xwb": bytes(raw)}, {"line": _target("overlap.xwb")}
    )
    assert plan.problems == {"line": CopyProblem.LAYOUT}


def test_same_bytes_different_rate_are_not_copies(tmp_path: Path) -> None:
    plan = _plan(
        tmp_path,
        {"a.xwb": make_xwb(bytes(8)), "b.xwb": make_xwb(bytes(8), rate=16000)},
        {"line": _target("a.xwb")},
    )
    assert not plan.problems
    assert set(plan.patches) == {"a.xwb"}


@pytest.mark.parametrize(
    "files",
    [
        {"unknown.zip": b"synthetic archive"},
        {"damaged.xwb": b"WBND"},
    ],
)
def test_uninspectable_archive_or_bank_refuses(
    tmp_path: Path, files: dict[str, bytes]
) -> None:
    files["voice.xwb"] = make_xwb(bytes(8))
    plan = _plan(tmp_path, files, {"line": _target("voice.xwb")})
    assert plan.problems == {"line": CopyProblem.UNCHECKED}


def test_xwma_target_is_layout(tmp_path: Path) -> None:
    plan = _plan(
        tmp_path,
        {"voice.xwb": make_xwb(bytes(8), codec_tag=3)},
        {"line": _target("voice.xwb")},
    )
    assert plan.problems == {"line": CopyProblem.LAYOUT}
