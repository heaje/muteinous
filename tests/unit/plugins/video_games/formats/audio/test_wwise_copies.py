"""Portable synthetic tests for Wwise copy accounting."""

import io
import struct
from pathlib import Path

import pytest

import muteinous.plugins.video_games.formats.audio.wwise_copies as copies
from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio.containers import list_bank
from muteinous.plugins.video_games.formats.audio.wwise_copies import (
    CopyPlan,
    CopyProblem,
    CopyTarget,
    WwiseIndex,
    index_wwise,
    plan_copies,
)
from muteinous.plugins.video_games.formats.audio.wwise_writer import (
    parse_media,
    write_patched_file,
)
from tests.support.wwise import stand_in_provider
from tests.support.wwise_banks import build_bank
from tests.support.wwise_packages import build_package
from tests.support.wwise_vorbis import build_vorbis_wem

pytestmark = pytest.mark.portable


def _chunk(tag: bytes, data: bytes) -> bytes:
    return tag + struct.pack("<I", len(data)) + data


def _wem(tag: int = 0xFFFE, samples: tuple[int, ...] = tuple(range(1, 17))) -> bytes:
    fmt = struct.pack("<HHIIHH", tag, 1, 8000, 16000, 2, 16) + bytes(8)
    body = (
        b"WAVE"
        + _chunk(b"fmt ", fmt)
        + _chunk(b"data", struct.pack(f"<{len(samples)}h", *samples))
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _instruction(start: float = 0.00025) -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("content", "segment"),
        AudioStyle.SILENCE,
        0.0,
        "linear",
        (
            CensorSpan(
                start,
                max(start, 0.0005),
                max(start, 0.0005) + 0.0005,
                max(start, 0.0005) + 0.00075,
            ),
        ),
    )


def _setup(
    tmp_path: Path,
    files: dict[str, bytes],
    target_path: str,
    target_key: str | None = None,
) -> tuple[dict[str, Path], WwiseIndex, CopyPlan]:
    sources = {}
    for name, data in files.items():
        path = tmp_path / name
        path.write_bytes(data)
        sources[name] = path
    index = index_wwise((name, path) for name, path in sources.items())
    target = CopyTarget(
        target_path, target_key, PCMFormat(8000, 1, "s16", 16), _instruction()
    )
    return sources, index, plan_copies(index, {"target": target}, sources.__getitem__)


def test_loose_target_and_bank_prefetch_are_both_patched(tmp_path: Path) -> None:
    full = _wem()
    prefix = full[:-8]
    bank = build_bank([(7, prefix)])
    sources, _index, plan = _setup(
        tmp_path, {"target.wem": full, "copy.bnk": bank}, "target.wem"
    )
    assert plan.problems == {}
    assert {name for name in plan.patches} == {"target.wem", "copy.bnk"}
    for name, patches in plan.patches.items():
        original = sources[name]
        staged = tmp_path / f"staged-{name}"
        write_patched_file(
            original, staged, patches, sources.__getitem__, expected=None
        )
        patched = staged.read_bytes()
        patch = patches[0]
        with sources[patch.source].open("rb") as stream:
            media = parse_media(stream, patch.source_offset, patch.source_size)
        assert media is not None and media.data_offset is not None
        assert (
            patched[
                patch.offset + media.data_offset + 8 : patch.offset
                + media.data_offset
                + 10
            ]
            == b"\0\0"
        )


def test_full_copy_in_bank_is_other_copy_unless_it_is_a_target(tmp_path: Path) -> None:
    full = _wem()
    bank = build_bank([(7, full)])
    sources, _index, plan = _setup(
        tmp_path, {"target.wem": full, "copy.bnk": bank}, "target.wem"
    )
    assert plan.problems["target"] == CopyProblem.OTHER_COPY
    source = sources["copy.bnk"]
    with source.open("rb") as stream:
        listed = list_bank(stream, 0, len(bank))
    target = CopyTarget(
        "copy.bnk", listed.sounds[0].key, PCMFormat(8000, 1, "s16", 16), _instruction()
    )
    loose = CopyTarget(
        "target.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction()
    )
    revised = plan_copies(
        index_wwise((name, path) for name, path in sources.items()),
        {"bank": target, "loose": loose},
        sources.__getitem__,
    )
    assert revised.problems == {}
    assert len(revised.patches["copy.bnk"]) == 1


def test_unexplained_prefetch_is_other_copy(tmp_path: Path) -> None:
    source = _wem()
    unrelated = _wem(samples=tuple(range(20, 36)))
    sources, _index, plan = _setup(
        tmp_path,
        {"target.wem": source, "prefetch.bnk": build_bank([(4, unrelated[:-8])])},
        "target.wem",
    )
    assert plan.problems["target"] == CopyProblem.OTHER_COPY


def test_prefetch_prefix_ambiguous_when_cut_intersects_it(tmp_path: Path) -> None:
    first = _wem()
    other = _wem(samples=(1, 2, 3, 4, *range(10, 22)))
    parsed = parse_media(io.BytesIO(first), 0, len(first))
    assert parsed is not None and parsed.data_offset is not None
    prefix_size = parsed.data_offset + 8
    bank = build_bank([(3, first[:prefix_size])])
    sources = {}
    for name, data in {
        "target.wem": first,
        "other.wem": other,
        "copy.bnk": bank,
    }.items():
        sources[name] = tmp_path / name
        sources[name].write_bytes(data)
    index = index_wwise((name, path) for name, path in sources.items())
    target = CopyTarget(
        "target.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction()
    )
    assert plan_copies(index, {"target": target}, sources.__getitem__).problems == {
        "target": CopyProblem.OTHER_COPY
    }


def test_prefetch_prefix_before_cut_needs_no_prefetch_patch(tmp_path: Path) -> None:
    first = _wem()
    other = _wem(samples=(1, 2, 3, 4, *range(10, 22)))
    media = parse_media(io.BytesIO(first), 0, len(first))
    assert media is not None and media.data_offset is not None
    bank = build_bank([(3, first[: media.data_offset + 8])])
    sources = {}
    for name, data in {
        "target.wem": first,
        "other.wem": other,
        "copy.bnk": bank,
    }.items():
        sources[name] = tmp_path / name
        sources[name].write_bytes(data)
    index = index_wwise((name, path) for name, path in sources.items())
    target = CopyTarget(
        "target.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction(0.001)
    )
    plan = plan_copies(index, {"target": target}, sources.__getitem__)
    assert plan.problems == {}
    assert set(plan.patches) == {"target.wem"}


def test_prefetch_failure_propagates_to_identical_twin(tmp_path: Path) -> None:
    samples = tuple(range(1, 17))
    first = _wem(tag=1, samples=samples)
    twin = _wem(tag=0xFFFE, samples=samples)
    different = _wem(tag=1, samples=(1, 2, 3, 4, *range(20, 32)))
    parsed = parse_media(io.BytesIO(first), 0, len(first))
    assert parsed is not None and parsed.data_offset is not None
    prefetch = build_bank([(8, first[: parsed.data_offset + 8])])
    sources = {}
    for name, data in {
        "first.wem": first,
        "twin.wem": twin,
        "different.wem": different,
        "prefetch.bnk": prefetch,
    }.items():
        sources[name] = tmp_path / name
        sources[name].write_bytes(data)
    index = index_wwise((name, path) for name, path in sources.items())
    target_a = CopyTarget(
        "first.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction()
    )
    target_b = CopyTarget(
        "twin.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction()
    )
    plan = plan_copies(
        index, {"first": target_a, "twin": target_b}, sources.__getitem__
    )
    assert plan.problems == {
        "first": CopyProblem.OTHER_COPY,
        "twin": CopyProblem.OTHER_COPY,
    }
    assert plan.patches == {}


def test_package_stream_and_nested_bank_prefetch_are_patched(tmp_path: Path) -> None:
    full = _wem()
    parsed = parse_media(io.BytesIO(full), 0, len(full))
    assert parsed is not None and parsed.data_offset is not None
    bank = build_bank([(17, full[: parsed.data_offset + 8])])
    package = build_package(banks=[(21, 0, bank)], streams=[(22, 0, full)])
    sources = {}
    for name, data in {"target.wem": full, "copy.pck": package}.items():
        sources[name] = tmp_path / name
        sources[name].write_bytes(data)
    index = index_wwise((name, path) for name, path in sources.items())
    package_refs = [ref for ref in index.media if ref.path == "copy.pck"]
    stream_ref = next(
        ref
        for ref in package_refs
        if ref.key is not None and ref.key.startswith("stream:")
    )
    target_loose = CopyTarget(
        "target.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction()
    )
    target_stream = CopyTarget(
        stream_ref.path,
        stream_ref.key,
        PCMFormat(8000, 1, "s16", 16),
        _instruction(),
    )
    plan = plan_copies(
        index,
        {"loose": target_loose, "stream": target_stream},
        sources.__getitem__,
    )
    assert plan.problems == {}
    assert {patch.offset for patch in plan.patches["copy.pck"]} == {
        ref.offset for ref in package_refs
    }


def test_package_vorbis_stream_and_nested_prefetch_are_patched(
    tmp_path: Path,
) -> None:
    full = build_vorbis_wem()
    prefix = full[:-8]
    bank = build_bank([(17, prefix)])
    package_bytes = build_package(
        banks=[(21, 0, bank)],
        streams=[(22, 0, full)],
    )
    package = tmp_path / "copy.pck"
    package.write_bytes(package_bytes)
    index = index_wwise((("copy.pck", package),))
    refs = [ref for ref in index.media if ref.path == "copy.pck"]
    stream_ref = next(
        ref for ref in refs if ref.key is not None and ref.key.startswith("stream:")
    )
    prefetch_ref = next(ref for ref in refs if ref is not stream_ref)
    target = CopyTarget(
        stream_ref.path,
        stream_ref.key,
        PCMFormat(48000, 1, "s16", 4032),
        _instruction(),
        True,
    )
    plan = plan_copies(index, {"stream": target}, lambda _name: package)
    assert plan.problems == {}
    assert set(plan.patches) == {"copy.pck"}
    assert {patch.offset for patch in plan.patches["copy.pck"]} == {
        stream_ref.offset,
        prefetch_ref.offset,
    }

    staged = tmp_path / "copy-staged.pck"
    write_patched_file(
        package,
        staged,
        plan.patches["copy.pck"],
        lambda _name: package,
        expected=None,
        decoder=stand_in_provider(),
    )
    result = staged.read_bytes()
    assert len(result) == len(package_bytes)
    original_stream = package_bytes[
        stream_ref.offset : stream_ref.offset + stream_ref.size
    ]
    patched_stream = result[stream_ref.offset : stream_ref.offset + stream_ref.size]
    original_prefetch = package_bytes[
        prefetch_ref.offset : prefetch_ref.offset + prefetch_ref.size
    ]
    patched_prefetch = result[
        prefetch_ref.offset : prefetch_ref.offset + prefetch_ref.size
    ]
    assert stream_ref.offset > 0
    assert patched_stream != original_stream
    assert patched_prefetch == patched_stream[: len(original_prefetch)]
    assert patched_prefetch != original_prefetch

    unchanged_ranges = []
    cursor = 0
    for start, end in sorted(
        (
            (stream_ref.offset, stream_ref.offset + stream_ref.size),
            (prefetch_ref.offset, prefetch_ref.offset + prefetch_ref.size),
        )
    ):
        unchanged_ranges.append((cursor, start))
        cursor = end
    unchanged_ranges.append((cursor, len(package_bytes)))
    assert all(
        package_bytes[start:end] == result[start:end] for start, end in unchanged_ranges
    )


def test_many_distinct_sounds_bound_digest_and_render_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    count = 50
    sounds = {
        f"target-{number}.wem": _wem(
            samples=tuple(range(number * 16 + 1, number * 16 + 17))
        )
        for number in range(count)
    }
    for name, data in sounds.items():
        (tmp_path / name).write_bytes(data)
    bank = build_bank(
        [(number + 1, data[:-8]) for number, data in enumerate(sounds.values())]
    )
    (tmp_path / "prefetch.bnk").write_bytes(bank)
    paths = {name: tmp_path / name for name in (*sounds, "prefetch.bnk")}
    index = index_wwise((name, path) for name, path in paths.items())
    targets = {
        f"target-{number}": CopyTarget(
            f"target-{number}.wem",
            None,
            PCMFormat(8000, 1, "s16", 16),
            _instruction(),
        )
        for number in range(count)
    }
    calls = {"digest": 0, "render": 0}
    path_calls = 0
    original_digest = copies._digest
    original_render = copies._render_digest

    def resolve_path(path: str) -> Path:
        nonlocal path_calls
        path_calls += 1
        return paths[path]

    def counted_digest(*args: object, **kwargs: object) -> bytes:
        calls["digest"] += 1
        return original_digest(*args, **kwargs)  # type: ignore[arg-type]

    def counted_render(*args: object, **kwargs: object) -> bytes:
        calls["render"] += 1
        return original_render(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(copies, "_digest", counted_digest)
    monkeypatch.setattr(copies, "_render_digest", counted_render)
    plan = plan_copies(index, targets, resolve_path)
    assert plan.problems == {}
    assert len(plan.patches["prefetch.bnk"]) == count
    assert calls["digest"] <= 4 * count
    assert calls["render"] <= 2 * count
    assert path_calls <= 6 * count


def test_prefetches_with_distinct_sizes_share_prefix_bucket(tmp_path: Path) -> None:
    full = _wem()
    parsed = parse_media(io.BytesIO(full), 0, len(full))
    assert parsed is not None and parsed.data_offset is not None
    short_size = parsed.data_offset + 8
    long_size = parsed.data_offset + 16
    bank = build_bank(
        [
            (4, full[:short_size]),
            (5, full[:long_size]),
        ]
    )
    sources = {}
    for name, data in {"target.wem": full, "prefetch.bnk": bank}.items():
        sources[name] = tmp_path / name
        sources[name].write_bytes(data)
    index = index_wwise((name, path) for name, path in sources.items())
    target = CopyTarget(
        "target.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction()
    )

    plan = plan_copies(index, {"target": target}, sources.__getitem__)

    assert plan.problems == {}
    assert {patch.length for patch in plan.patches["prefetch.bnk"]} == {
        short_size,
        long_size,
    }


def test_unrenderable_prefetch_target_is_reported_as_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = _wem()
    parsed = parse_media(io.BytesIO(full), 0, len(full))
    assert parsed is not None and parsed.data_offset is not None
    bank = build_bank([(4, full[: parsed.data_offset + 8])])
    sources = {}
    for name, data in {"target.wem": full, "prefetch.bnk": bank}.items():
        sources[name] = tmp_path / name
        sources[name].write_bytes(data)
    index = index_wwise((name, path) for name, path in sources.items())
    target = CopyTarget(
        "target.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction()
    )

    def invalid_render(*_args: object, **_kwargs: object) -> bytes:
        raise ValueError("invalid censor span")

    monkeypatch.setattr(copies, "_render_digest", invalid_render)
    plan = plan_copies(index, {"target": target}, sources.__getitem__)
    assert plan.problems == {"target": CopyProblem.LAYOUT}


def test_unknown_candidates_and_unreadable_paths_are_unchecked(tmp_path: Path) -> None:
    full = _wem()
    zip_path = tmp_path / "archive.zip"
    zip_path.write_bytes(b"not really a zip")
    pck_path = tmp_path / "unknown.pck"
    pck_path.write_bytes(b"mystery")
    earc_path = tmp_path / "archive.earc"
    earc_path.write_bytes(b"mystery")
    pak_path = tmp_path / "archive.pak"
    pak_path.write_bytes(b"mystery")
    source = tmp_path / "target.wem"
    source.write_bytes(full)
    index = index_wwise(
        (
            ("target.wem", source),
            ("archive.zip", zip_path),
            ("unknown.pck", pck_path),
            ("archive.earc", earc_path),
            ("archive.pak", pak_path),
        ),
        unreadable=("missing.bnk",),
    )
    assert index.archives == ("archive.earc", "archive.pak", "archive.zip")
    assert "archive.earc" not in index.unchecked
    assert "archive.pak" not in index.unchecked
    targets = {
        "target": CopyTarget(
            "target.wem", None, PCMFormat(8000, 1, "s16", 16), _instruction()
        )
    }
    plan = plan_copies(index, targets, lambda name: tmp_path / name)
    assert plan.problems == {"target": CopyProblem.UNCHECKED}


def test_vorbis_bank_prefetch_and_complete_copy_are_patched_consistently(
    tmp_path: Path,
) -> None:
    full = build_vorbis_wem()
    prefix = full[:-8]
    bank = tmp_path / "prefetch.bnk"
    bank.write_bytes(build_bank([(7, prefix)]))
    loose = tmp_path / "7.wem"
    loose.write_bytes(full)
    complete_bank = tmp_path / "complete.bnk"
    complete_bank.write_bytes(build_bank([(7, full)]))
    with complete_bank.open("rb") as stream:
        entries = list_bank(stream, 0, complete_bank.stat().st_size).sounds
    complete = entries[0]
    target = CopyTarget(
        "complete.bnk",
        "7",
        PCMFormat(48000, 1, "s16", 4032),
        AudioInstruction(
            SegmentKey("content", "segment"),
            AudioStyle.SILENCE,
            0.0,
            "linear",
            (CensorSpan(0.012, 0.012, 0.024, 0.024),),
        ),
        True,
    )
    index = index_wwise(
        (("prefetch.bnk", bank), ("7.wem", loose), ("complete.bnk", complete_bank))
    )
    targets = {
        "target": target,
        "loose": CopyTarget("7.wem", None, target.pcm, target.instruction, True),
    }
    plan = plan_copies(
        index,
        targets,
        lambda name: {
            "prefetch.bnk": bank,
            "7.wem": loose,
            "complete.bnk": complete_bank,
        }[name],
    )
    assert plan.problems == {}
    assert set(plan.patches) == {"prefetch.bnk", "complete.bnk", "7.wem"}
    staged_files: dict[str, Path] = {}
    files = {"prefetch.bnk": bank, "7.wem": loose, "complete.bnk": complete_bank}
    for name, patches in plan.patches.items():
        staged = tmp_path / f"staged-{name}"
        write_patched_file(
            files[name],
            staged,
            patches,
            lambda source: files[source],
            expected=None,
            decoder=stand_in_provider(),
        )
        staged_files[name] = staged
    result = staged_files["complete.bnk"].read_bytes()
    prefetch_ref = next(ref for ref in index.media if ref.path == "prefetch.bnk")
    prefetch_written = staged_files["prefetch.bnk"].read_bytes()[
        prefetch_ref.offset : prefetch_ref.offset + prefetch_ref.size
    ]
    full_written = result[complete.offset : complete.offset + complete.size]
    assert prefetch_written == full_written[: len(prefix)]
    assert prefetch_written != prefix

    broken = tmp_path / "broken-prefetch.bnk"
    altered = bytearray(prefix)
    altered[-1] ^= 1
    broken.write_bytes(build_bank([(7, bytes(altered))]))
    broken_index = index_wwise(
        (("broken-prefetch.bnk", broken), ("complete.bnk", complete_bank))
    )
    broken_plan = plan_copies(
        broken_index,
        {"target": target},
        lambda name: broken if name == "broken-prefetch.bnk" else complete_bank,
    )
    assert broken_plan.problems == {"target": CopyProblem.OTHER_COPY}


def test_truncated_non_pcm_media_does_not_block_pcm_target(tmp_path: Path) -> None:
    pcm = _wem()
    vorbis = _wem(tag=0xFFFF)
    sources, _index, plan = _setup(
        tmp_path,
        {"target.wem": pcm, "prefetch.bnk": build_bank([(5, vorbis[:-8])])},
        "target.wem",
    )
    assert plan.problems == {}
    assert set(plan.patches) == {"target.wem"}


def test_wrong_frame_count_is_layout(tmp_path: Path) -> None:
    path = tmp_path / "target.wem"
    path.write_bytes(_wem())
    index = index_wwise((("target.wem", path),))
    target = CopyTarget(
        "target.wem", None, PCMFormat(8000, 1, "s16", 15), _instruction()
    )
    assert plan_copies(index, {"target": target}, lambda _name: path).problems == {
        "target": CopyProblem.LAYOUT
    }
