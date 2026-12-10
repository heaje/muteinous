"""Review and censor a locally analyzed audiobook using the AAC fallback.

Widening the before/after margins is an explicit experiment parameter; defaults
are not changed. Extra transcripts can union additional target ranges.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import uuid
from collections import Counter
from importlib import import_module
from pathlib import Path
from typing import Any, Iterable, cast

from experiments.audiobook_filter.wordmatch import (
    Match,
    Wordlist,
    explain_unmatched_ass_like,
    find_matches,
    load_wordlist,
    strict_only_counts,
)
from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, censor_blocks
from muteinous.plugins.audiobooks.container import MOOV_LIMIT

# Muxer-generated file descriptors only; user metadata remains preservation-required.
CONTAINER_TECHNICAL_FORMAT_TAGS = frozenset(
    {"major_brand", "minor_version", "compatible_brands", "encoder"}
)


def compare_format_tags(
    expected_tags: dict[str, Any],
    actual_tags: dict[str, Any],
    *,
    maskable_names: frozenset[str] = frozenset(),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compare user metadata, excluding only muxer-owned container descriptors."""

    def indexed(tags: dict[str, Any]) -> dict[str, tuple[str, Any]]:
        return {name.casefold(): (name, value) for name, value in tags.items()}

    expected, actual = indexed(expected_tags), indexed(actual_tags)
    mismatches: list[dict[str, Any]] = []
    infos: list[dict[str, Any]] = []
    for normalized_name in sorted(expected.keys() | actual.keys()):
        expected_item, actual_item = (
            expected.get(normalized_name),
            actual.get(normalized_name),
        )
        expected_name, expected_value = expected_item or (None, None)
        actual_name, actual_value = actual_item or (None, None)
        display_name = expected_name or actual_name or normalized_name
        if normalized_name in CONTAINER_TECHNICAL_FORMAT_TAGS:
            if expected_item != actual_item:
                infos.append(
                    {
                        "name": display_name,
                        "kind": "container_technical_tag_exempt",
                        "status": "INFO",
                        "expected": expected_value,
                        "actual": actual_value,
                    }
                )
            continue
        if normalized_name == "creation_time" and expected_item != actual_item:
            infos.append(
                {
                    "name": display_name,
                    "kind": "creation_time_differs",
                    "status": "INFO",
                    "expected": expected_value,
                    "actual": actual_value,
                }
            )
            continue
        if expected_item is None or actual_item is None:
            mismatches.append(
                {
                    "name": display_name,
                    "expected": expected_value,
                    "actual": actual_value,
                }
            )
            continue
        if expected_name != actual_name:
            infos.append(
                {
                    "name": expected_name,
                    "actual_name": actual_name,
                    "kind": "tag_name_case_changed",
                    "status": "INFO",
                }
            )
        if expected_value == actual_value:
            continue
        if (
            normalized_name in maskable_names
            and isinstance(expected_value, str)
            and isinstance(actual_value, str)
        ):
            if len(expected_value) == len(actual_value) and all(
                left == right or right == "*"
                for left, right in zip(expected_value, actual_value)
            ):
                continue
        mismatches.append(
            {
                "name": display_name,
                "expected": expected_value,
                "actual": actual_value,
            }
        )
    return mismatches, infos


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _absolute(path: Path, label: str) -> Path:
    if not path.is_absolute():
        raise ValueError(f"{label} must be an absolute path")
    return path.resolve()


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def validate_paths(
    book: Path, out_dir: Path, output_dir: Path, repo_root: Path
) -> tuple[Path, Path, Path]:
    book = _absolute(book, "--book")
    out_dir = _absolute(out_dir, "--out-dir")
    output_dir = _absolute(output_dir, "--output-dir")
    repo_root = repo_root.resolve()
    if _inside(out_dir, repo_root):
        raise ValueError("--out-dir must be outside the repository")
    if _inside(output_dir, book.parent):
        raise ValueError("--output-dir must be outside the book directory")
    if not book.is_file():
        raise ValueError("--book must name an existing file")
    out_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    return book, out_dir, output_dir


def build_ranges(
    matches: list[Match],
    words: list[dict[str, Any]],
    duration: float,
    rate: int,
    channels: int,
    before: float,
    after: float,
) -> list[tuple[float, float]]:
    """Clamp word ranges, then merge when their padded regions overlap."""
    duration_frames = round(duration * rate)
    intervals: list[tuple[float, float]] = []
    for match in matches:
        first, last = match.token_range
        starts = [words[i].get("start_s") for i in range(first, last + 1)]
        ends = [words[i].get("end_s") for i in range(first, last + 1)]
        if any(not isinstance(value, (int, float)) for value in starts + ends):
            continue
        numeric_starts = [
            float(value) for value in starts if isinstance(value, (int, float))
        ]
        numeric_ends = [
            float(value) for value in ends if isinstance(value, (int, float))
        ]
        start = max(0.0, min(numeric_starts))
        end = min(duration, max(numeric_ends))
        if not (math.isfinite(start) and math.isfinite(end) and start < end):
            raise ValueError("matched word has invalid timing")
        intervals.append((start, end))
    intervals.sort()
    merged: list[tuple[float, float]] = []
    for start, end in intervals:
        if merged:
            old_start, old_end = merged[-1]
            old_padded_end = min(duration, old_end + after)
            padded_start = max(0.0, start - before)
            if math.floor(padded_start * rate) <= math.ceil(old_padded_end * rate):
                merged[-1] = (old_start, max(old_end, end))
                continue
        merged.append((start, end))
    # Trigger shared frame representability validation before decoding.
    PCMFormat(rate, channels, "f32", duration_frames)
    return merged


def _timed_match_range(
    match: Match, words: list[dict[str, Any]], duration: float
) -> tuple[float, float] | None:
    first, last = match.token_range
    starts = [words[index].get("start_s") for index in range(first, last + 1)]
    ends = [words[index].get("end_s") for index in range(first, last + 1)]
    if any(not isinstance(value, (int, float)) for value in starts + ends):
        return None
    numeric_starts = [
        float(value) for value in starts if isinstance(value, (int, float))
    ]
    numeric_ends = [float(value) for value in ends if isinstance(value, (int, float))]
    start = max(0.0, min(numeric_starts))
    end = min(duration, max(numeric_ends))
    if not (math.isfinite(start) and math.isfinite(end) and start < end):
        raise ValueError("matched word has invalid timing")
    return start, end


def _merge_origin_ranges(
    entries: list[tuple[float, float, str]],
    duration: float,
    rate: int,
    before: float,
    after: float,
) -> list[dict[str, Any]]:
    entries.sort(key=lambda entry: (entry[0], entry[1]))
    merged: list[dict[str, Any]] = []
    for start, end, origin in entries:
        if merged and math.floor(max(0.0, start - before) * rate) <= math.ceil(
            min(duration, float(merged[-1]["end_s"]) + after) * rate
        ):
            merged[-1]["start_s"] = min(float(merged[-1]["start_s"]), start)
            merged[-1]["end_s"] = max(float(merged[-1]["end_s"]), end)
            if origin not in merged[-1]["origins"]:
                merged[-1]["origins"].append(origin)
        else:
            merged.append({"start_s": start, "end_s": end, "origins": [origin]})
    return merged


def _chapter_title(chapters: list[dict[str, Any]], at: float) -> str | None:
    for chapter in chapters:
        if (
            float(chapter.get("start_time", 0))
            <= at
            < float(chapter.get("end_time", 0))
        ):
            return cast(str | None, chapter.get("tags", {}).get("title"))
    return None


def _context(words: list[dict[str, Any]], first: int, last: int | None = None) -> str:
    last = first if last is None else last
    return " ".join(
        str(word.get("text", ""))
        for word in words[max(0, first - 3) : min(len(words), last + 4)]
    )


def _tag_mask(value: str, wordlist: Wordlist) -> str:
    spans = list(re.finditer(r"\S+", value))
    tokens = [span.group() for span in spans]
    indices = {
        index for match in find_matches(tokens, wordlist) for index in match.target
    }
    result = list(value)
    for index in indices:
        span = spans[index]
        result[span.start() : span.end()] = ["*"] * (span.end() - span.start())
    return "".join(result)


_TAG_FIELDS = {
    "title",
    "comment",
    "description",
    "synopsis",
    "lyrics",
    "grouping",
    "album",
    "subtitle",
}


def filter_tags(
    tags: dict[str, Any], wordlist: Wordlist
) -> tuple[dict[str, str], dict[str, int]]:
    overrides: dict[str, str] = {}
    changed: Counter[str] = Counter()
    for key, value in tags.items():
        if key.casefold() not in _TAG_FIELDS or not isinstance(value, str):
            continue
        masked = _tag_mask(value, wordlist)
        if masked != value:
            overrides[key] = masked
            changed[key] += 1
    return overrides, dict(changed)


def _probe(ffmpeg: Path, source: Path) -> dict[str, Any]:
    ffprobe = ffmpeg.with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
    command = [
        str(ffprobe),
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-show_chapters",
        "-of",
        "json",
        str(source),
    ]
    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
    )
    return cast(dict[str, Any], json.loads(result.stdout))


def _decode_command(ffmpeg: Path, source: Path, rate: int, channels: int) -> list[str]:
    return [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ar",
        str(rate),
        "-ac",
        str(channels),
        "pipe:1",
    ]


def _decoded_blocks(
    ffmpeg: Path, source: Path, rate: int, channels: int
) -> Iterable[bytes]:
    command = _decode_command(ffmpeg, source, rate, channels)
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdout is not None
    try:
        while block := proc.stdout.read(BLOCK_FRAMES * channels * 4):
            if len(block) % (channels * 4):
                raise RuntimeError("decoder returned a partial PCM frame")
            yield block
        if proc.wait() != 0:
            raise RuntimeError("FFmpeg decode failed")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def _censor_checked(
    info: PCMFormat,
    blocks: Iterable[bytes],
    ranges: list[tuple[float, float]],
    before: float,
    after: float,
    fade: float,
) -> Iterable[tuple[bytes, int]]:
    originals: list[bytes] = []

    def recording() -> Iterable[bytes]:
        for block in blocks:
            originals.append(block)
            yield block

    padded = [
        (
            math.floor(max(0.0, start - before) * info.rate),
            math.ceil(min(info.frames / info.rate, end + after) * info.rate),
        )
        for start, end in ranges
    ]
    frame = 0
    region_index = 0
    for edited in censor_blocks(
        info,
        recording(),
        ranges,
        before=before,
        after=after,
        fade=fade,
        curve="cosine",
    ):
        original = originals.pop(0)
        changed = 0
        block_frames = len(original) // info.frame_bytes
        for local in range(block_frames):
            absolute = frame + local
            while region_index < len(padded) and padded[region_index][1] <= absolute:
                region_index += 1
            first = local * info.frame_bytes
            last = first + info.frame_bytes
            differs = original[first:last] != edited[first:last]
            if differs:
                changed += 1
                in_padded = (
                    region_index < len(padded)
                    and padded[region_index][0] <= absolute < padded[region_index][1]
                )
                if not in_padded:
                    raise RuntimeError("PCM changed outside a padded edit region")
        frame += block_frames
        yield edited, changed


def _count_frames(ffmpeg: Path, source: Path, rate: int, channels: int) -> int:
    return sum(
        len(block) for block in _decoded_blocks(ffmpeg, source, rate, channels)
    ) // (channels * 4)


def _encode(
    ffmpeg: Path,
    source: Path,
    staging: Path,
    info: PCMFormat,
    ranges: list[tuple[float, float]],
    before: float,
    after: float,
    fade: float,
) -> tuple[int, int, list[str]]:
    command = [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-n",
        "-f",
        "f32le",
        "-ar",
        str(info.rate),
        "-ac",
        str(info.channels),
        "-i",
        "-",
        "-map",
        "0:a:0",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-f",
        "ipod",
        str(staging),
    ]
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None
    frames = 0
    changed_frames = 0
    try:
        for block, changed in _censor_checked(
            info,
            _decoded_blocks(ffmpeg, source, info.rate, info.channels),
            ranges,
            before,
            after,
            fade,
        ):
            proc.stdin.write(block)
            frames += len(block) // info.frame_bytes
            changed_frames += changed
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("FFmpeg AAC encoding failed")
        if (
            frames != info.frames
            or not staging.is_file()
            or staging.stat().st_size == 0
        ):
            raise RuntimeError("encoded audio is incomplete")
        return frames, changed_frames, command
    except BaseException:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        staging.unlink(missing_ok=True)
        raise


def _publish_no_replace(staging: Path, destination: Path) -> None:
    os.link(staging, destination)
    staging.unlink()


def _run_child(command: list[str]) -> None:
    proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        _stdout, stderr = proc.communicate()
        if proc.returncode or stderr:
            detail = (stderr or b"")[:200].decode("utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg mux failed: {detail or 'nonzero exit status'}")
    except BaseException:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        raise


def _extract_cover(
    ffmpeg: Path, source: Path, stream_index: int, destination: Path
) -> None:
    command = [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-n",
        "-i",
        str(source),
        "-map",
        f"0:{stream_index}",
        "-frames:v",
        "1",
        "-c",
        "copy",
        str(destination),
    ]
    result = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    if result.returncode:
        detail = (result.stderr or b"")[:200].decode("utf-8", errors="replace")
        raise RuntimeError(f"FFmpeg cover extraction failed: {detail}")
    if not destination.is_file() or destination.stat().st_size == 0:
        raise RuntimeError("FFmpeg cover extraction produced no image")


def _box(data: bytes, offset: int, limit: int) -> tuple[int, int, bytes]:
    if offset + 8 > limit:
        raise RuntimeError("invalid MP4 box header")
    size = int.from_bytes(data[offset : offset + 4], "big")
    kind = data[offset + 4 : offset + 8]
    header = 8
    if size == 1:
        if offset + 16 > limit:
            raise RuntimeError("invalid extended MP4 box header")
        size = int.from_bytes(data[offset + 8 : offset + 16], "big")
        header = 16
    elif size == 0:
        size = limit - offset
    if size < header or offset + size > limit:
        raise RuntimeError("invalid MP4 box size")
    return size, header, kind


def _native_boxes(data: bytes, *, context: str) -> list[tuple[bytes, bytes]]:
    """Split a bounded sequence of ordinary 32-bit MP4 boxes."""
    boxes: list[tuple[bytes, bytes]] = []
    offset = 0
    while offset < len(data):
        if offset + 8 > len(data):
            raise RuntimeError(f"{context}: truncated MP4 box header")
        size = int.from_bytes(data[offset : offset + 4], "big")
        kind = data[offset + 4 : offset + 8]
        if size == 1:
            raise RuntimeError(f"{context}: extended 64-bit MP4 boxes are unsupported")
        if size < 8 or offset + size > len(data):
            raise RuntimeError(f"{context}: invalid or truncated MP4 box")
        boxes.append((kind, data[offset : offset + size]))
        offset += size
    if offset != len(data):
        raise RuntimeError(f"{context}: MP4 children do not fill their parent")
    return boxes


def _native_atom(kind: bytes, payload: bytes, *, context: str) -> bytes:
    size = len(payload) + 8
    if size > 0xFFFFFFFF:
        raise RuntimeError(f"{context}: MP4 box exceeds the 32-bit size limit")
    return size.to_bytes(4, "big") + kind + payload


def _native_validate_tree(
    atom: bytes, *, context: str, parent_kind: bytes | None = None
) -> None:
    """Validate relevant MP4 containers recursively without interpreting leaf data."""
    boxes = _native_boxes(atom, context=context)
    if len(boxes) != 1:
        raise RuntimeError(f"{context}: expected exactly one MP4 box")
    kind, raw = boxes[0]
    payload = raw[8:]
    containers = {
        b"moov",
        b"trak",
        b"mdia",
        b"minf",
        b"stbl",
        b"edts",
        b"dinf",
        b"udta",
        b"ilst",
        b"----",
        b"mvex",
        b"moof",
        b"traf",
        b"mfra",
        b"tref",
    }
    if kind == b"meta":
        if len(payload) < 4:
            raise RuntimeError(f"{context}: short meta full-box header")
        children_data = payload[4:]
    elif kind in containers or parent_kind == b"ilst":
        children_data = payload
    else:
        return
    for _child_kind, child in _native_boxes(children_data, context=context):
        _native_validate_tree(child, context=context, parent_kind=kind)


def _native_top_level(path: Path) -> list[tuple[bytes, int, int]]:
    length = path.stat().st_size
    boxes: list[tuple[bytes, int, int]] = []
    offset = 0
    with path.open("rb") as stream:
        while offset < length:
            if offset + 8 > length:
                raise RuntimeError("MP4 top-level layout has a truncated box header")
            stream.seek(offset)
            header = stream.read(8)
            if len(header) != 8:
                raise RuntimeError("MP4 top-level layout has a truncated box header")
            size = int.from_bytes(header[:4], "big")
            kind = header[4:]
            if size == 1:
                raise RuntimeError(
                    "MP4 top-level layout contains an extended 64-bit box"
                )
            if size < 8 or offset + size > length:
                raise RuntimeError("MP4 top-level layout has an invalid box size")
            boxes.append((kind, offset, size))
            offset += size
    if offset != length:
        raise RuntimeError("MP4 top-level box sizes do not equal file length")
    return boxes


def _native_read_moov(path: Path, *, output: bool) -> tuple[int, bytes]:
    boxes = _native_top_level(path)
    moovs = [box for box in boxes if box[0] == b"moov"]
    if len(moovs) != 1:
        raise RuntimeError("MP4 native metadata requires exactly one top-level moov")
    _kind, offset, size = moovs[0]
    if size > MOOV_LIMIT:
        raise RuntimeError(
            f"MP4 moov exceeds the {MOOV_LIMIT // (1024 * 1024)} MiB read limit"
        )
    if output:
        mdat_positions = [
            box_offset for box_kind, box_offset, _ in boxes if box_kind == b"mdat"
        ]
        if (
            not boxes
            or boxes[-1][0] != b"moov"
            or not mdat_positions
            or max(mdat_positions) >= offset
        ):
            raise RuntimeError(
                "muxed MP4 must have mdat before a final moov; refusing offset rewrite"
            )
    with path.open("rb") as stream:
        stream.seek(offset)
        moov = stream.read(size)
    if len(moov) != size:
        raise RuntimeError("could not read bounded MP4 moov")
    _native_validate_tree(moov, context="MP4 moov")
    return offset, moov


def _native_find_ilst(moov: bytes, *, required: bool) -> list[tuple[bytes, bytes]]:
    moov_children = _native_boxes(moov[8:], context="MP4 moov children")
    udta_matches = [box for box in moov_children if box[0] == b"udta"]
    if len(udta_matches) > 1 or (required and not udta_matches):
        raise RuntimeError("MP4 moov must contain exactly one udta")
    if not udta_matches:
        return []
    udta_children = _native_boxes(udta_matches[0][1][8:], context="MP4 udta children")
    meta_matches = [box for box in udta_children if box[0] == b"meta"]
    if len(meta_matches) > 1 or (required and not meta_matches):
        raise RuntimeError("MP4 udta must contain exactly one meta")
    if not meta_matches:
        return []
    meta_payload = meta_matches[0][1][8:]
    if len(meta_payload) < 4:
        raise RuntimeError("MP4 meta has a short full-box header")
    meta_children = _native_boxes(meta_payload[4:], context="MP4 meta children")
    ilst_matches = [box for box in meta_children if box[0] == b"ilst"]
    if len(ilst_matches) > 1 or (required and not ilst_matches):
        raise RuntimeError("MP4 meta must contain exactly one ilst")
    if not ilst_matches:
        return []
    ilst_items = _native_boxes(ilst_matches[0][1][8:], context="MP4 ilst children")
    return ilst_items


def _freeform_name(atom: bytes) -> str:
    children = _native_boxes(atom[8:], context="MP4 free-form atom")
    means = [child for kind, child in children if kind == b"mean"]
    names = [child for kind, child in children if kind == b"name"]
    data_atoms = [child for kind, child in children if kind == b"data"]
    if (
        len(means) != 1
        or len(means[0]) < 12
        or len(names) != 1
        or len(names[0]) < 12
        or not data_atoms
        or any(len(child) < 16 for child in data_atoms)
    ):
        raise RuntimeError("MP4 free-form atom must contain mean, name and data boxes")
    try:
        return names[0][12:].decode("utf-8")
    except UnicodeDecodeError as error:
        raise RuntimeError("MP4 free-form name is not valid UTF-8") from error


def _freeform_with_override(atom: bytes, value: str) -> bytes:
    children = _native_boxes(atom[8:], context="MP4 free-form atom")
    data_positions = [
        index for index, (kind, _raw) in enumerate(children) if kind == b"data"
    ]
    if len(data_positions) != 1:
        raise RuntimeError("overridden MP4 free-form atom must contain one data box")
    data_atom = _native_atom(
        b"data",
        b"\x00\x00\x00\x01\x00\x00\x00\x00" + value.encode("utf-8"),
        context="MP4 free-form data",
    )
    children[data_positions[0]] = (b"data", data_atom)
    return _native_atom(
        b"----",
        b"".join(raw for _kind, raw in children),
        context="MP4 free-form atom",
    )


def _restore_native_freeform_tags(
    source: Path, output: Path, overrides: dict[str, Any]
) -> list[tuple[str, bytes]]:
    """Append missing source free-form atoms without moving mdat or changing offsets."""
    _source_offset, source_moov = _native_read_moov(source, output=False)
    output_offset, output_moov = _native_read_moov(output, output=True)
    source_items = _native_find_ilst(source_moov, required=False)
    output_items = _native_find_ilst(output_moov, required=True)
    source_freeforms: list[tuple[str, bytes]] = []
    for kind, atom in source_items:
        if kind == b"----":
            name = _freeform_name(atom)
            value = next(
                (
                    override
                    for override_name, override in overrides.items()
                    if override_name.casefold() == name.casefold()
                ),
                None,
            )
            if value is not None:
                if not isinstance(value, str):
                    raise RuntimeError("free-form text override must be a string")
                atom = _freeform_with_override(atom, value)
            source_freeforms.append((name, atom))
    existing_names = {
        _freeform_name(atom).casefold()
        for kind, atom in output_items
        if kind == b"----"
    }
    additions = [
        (name, atom)
        for name, atom in source_freeforms
        if name.casefold() not in existing_names
    ]
    if additions:
        moov_children = _native_boxes(output_moov[8:], context="MP4 moov children")
        udta_index = next(
            index for index, (kind, _raw) in enumerate(moov_children) if kind == b"udta"
        )
        udta_children = _native_boxes(
            moov_children[udta_index][1][8:], context="MP4 udta children"
        )
        meta_index = next(
            index for index, (kind, _raw) in enumerate(udta_children) if kind == b"meta"
        )
        meta_atom = udta_children[meta_index][1]
        meta_payload = meta_atom[8:]
        meta_children = _native_boxes(meta_payload[4:], context="MP4 meta children")
        ilst_index = next(
            index for index, (kind, _raw) in enumerate(meta_children) if kind == b"ilst"
        )
        ilst_items = _native_boxes(
            meta_children[ilst_index][1][8:], context="MP4 ilst children"
        )
        ilst_items.extend((b"----", atom) for _name, atom in additions)
        ilst_atom = _native_atom(
            b"ilst",
            b"".join(raw for _kind, raw in ilst_items),
            context="MP4 ilst",
        )
        meta_children[ilst_index] = (b"ilst", ilst_atom)
        meta_atom = _native_atom(
            b"meta",
            meta_payload[:4] + b"".join(raw for _kind, raw in meta_children),
            context="MP4 meta",
        )
        udta_children[meta_index] = (b"meta", meta_atom)
        udta_atom = _native_atom(
            b"udta",
            b"".join(raw for _kind, raw in udta_children),
            context="MP4 udta",
        )
        moov_children[udta_index] = (b"udta", udta_atom)
        new_moov = _native_atom(
            b"moov",
            b"".join(raw for _kind, raw in moov_children),
            context="MP4 moov",
        )
        with output.open("r+b") as stream:
            stream.seek(output_offset)
            stream.write(new_moov)
            stream.truncate(output_offset + len(new_moov))
    # Re-walk after the native append; all chunk offsets remain valid because mdat
    # precedes moov and only the final moov grows.
    _native_read_moov(output, output=True)
    final_boxes = _native_top_level(output)
    if sum(size for _kind, _offset, size in final_boxes) != output.stat().st_size:
        raise RuntimeError("MP4 top-level box sizes do not equal file length")
    return additions


def _append_nero_chapters(path: Path, chapters: list[dict[str, Any]]) -> None:
    if len(chapters) > 255:
        raise RuntimeError("Nero chapter atom supports at most 255 chapters")
    file_size = path.stat().st_size
    top: list[tuple[int, int, bytes]] = []
    offset = 0
    with path.open("rb") as source:
        while offset < file_size:
            source.seek(offset)
            raw = source.read(16)
            if len(raw) < 8:
                raise RuntimeError("invalid MP4 box header")
            size, kind, header = int.from_bytes(raw[:4], "big"), raw[4:8], 8
            if size == 1:
                if len(raw) < 16:
                    raise RuntimeError("invalid extended MP4 box header")
                size, header = int.from_bytes(raw[8:16], "big"), 16
            elif size == 0:
                size = file_size - offset
            if size < header or offset + size > file_size:
                raise RuntimeError("invalid MP4 box size")
            top.append((offset, size, kind))
            offset += size
    kinds = [kind for _, _, kind in top]
    if (
        offset != file_size
        or not kinds
        or kinds[0] != b"ftyp"
        or kinds[-2:] != [b"mdat", b"moov"]
        or any(kind != b"free" for kind in kinds[1:-2])
    ):
        raise RuntimeError("MP4 mux layout is not ftyp, optional free, mdat, moov")
    moov_offset, moov_size, _ = top[-1]
    with path.open("rb") as source:
        source.seek(moov_offset)
        data = source.read(moov_size)
    moov_size, moov_header, _ = _box(data, 0, len(data))
    if moov_offset + moov_size != file_size or moov_header != 8:
        raise RuntimeError("MP4 moov must be a final 32-bit box")
    children: list[tuple[int, int, bytes]] = []
    offset = moov_header
    moov_end = moov_size
    while offset < moov_end:
        size, _header, kind = _box(data, offset, moov_end)
        children.append((offset, size, kind))
        offset += size
    if offset != moov_end:
        raise RuntimeError("invalid moov children")
    udta = next((item for item in children if item[2] == b"udta"), None)
    entries = bytearray(b"\x01\x00\x00\x00\x00\x00\x00\x00" + bytes([len(chapters)]))
    for chapter in chapters:
        title = chapter.get("tags", {}).get("title", "")
        if not isinstance(title, str):
            title = str(title)
        encoded = title.encode("utf-8")
        if len(encoded) > 255:
            raise RuntimeError("chapter title exceeds 255 UTF-8 bytes")
        timestamp = round(float(chapter["start_time"]) * 10_000_000)
        entries.extend(timestamp.to_bytes(8, "big"))
        entries.append(len(encoded))
        entries.extend(encoded)
    chpl = (len(entries) + 8).to_bytes(4, "big") + b"chpl" + entries
    if udta:
        position, size, _ = udta
        box_size, header, _ = _box(data, position, position + size)
        if header != 8:
            raise RuntimeError("extended-size udta boxes are not supported")
        new_udta = (
            (box_size + len(chpl)).to_bytes(4, "big")
            + b"udta"
            + data[position + header : position + size]
            + chpl
        )
        data = data[:position] + new_udta + data[position + size :]
    else:
        new_udta = (len(chpl) + 8).to_bytes(4, "big") + b"udta" + chpl
        data = data[:moov_end] + new_udta + data[moov_end:]
    delta = len(chpl) if udta else len(new_udta)
    new_moov_size = moov_size + delta
    if new_moov_size > 0xFFFFFFFF:
        raise RuntimeError("MP4 moov exceeds 32-bit size limit")
    patched_moov = new_moov_size.to_bytes(4, "big") + data[4:]
    staged = path.with_name(path.name + ".chpl-stage")
    created = False
    try:
        with path.open("rb") as source:
            try:
                destination = staged.open("xb")
            except FileExistsError as exc:
                raise FileExistsError(
                    f"chapter staging file already exists: {staged}"
                ) from exc
            created = True
            with destination:
                remaining = moov_offset
                while remaining:
                    block = source.read(min(1024 * 1024, remaining))
                    if not block:
                        raise RuntimeError("MP4 changed while appending chapters")
                    destination.write(block)
                    remaining -= len(block)
                destination.write(patched_moov)
                destination.flush()
        staged.replace(path)
    finally:
        if created:
            staged.unlink(missing_ok=True)


def _json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=True, indent=2), encoding="utf-8")


def _ffmetadata_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("=", "\\=")
        .replace(";", "\\;")
        .replace("#", "\\#")
        .replace("\n", "\\\n")
    )


def _run(args: argparse.Namespace) -> int:
    repo_root = Path(__file__).resolve().parents[2]
    book, out_dir, output_dir = validate_paths(
        args.book, args.out_dir, args.output_dir, repo_root
    )
    ffmpeg = _absolute(args.ffmpeg, "--ffmpeg")
    words_path = _absolute(args.words_json, "--words-json")
    wordlist_path = _absolute(args.wordlist, "--wordlist")
    extra_paths = [
        _absolute(path, "--extra-words-json")
        for path in getattr(args, "extra_words_json", [])
    ]
    if not ffmpeg.is_file():
        raise ValueError("--ffmpeg must name an existing executable")
    if any(
        not math.isfinite(value) or value < 0
        for value in (
            args.before_ms,
            args.after_ms,
            args.fade_ms,
        )
    ):
        raise ValueError("margins and fade must be finite and nonnegative")
    started, cpu_started = time.perf_counter(), time.process_time()
    source_hash = _hash_file(book)
    analysis = json.loads(words_path.read_text(encoding="utf-8"))
    metrics_path = words_path.with_name("metrics.json")
    analysis_metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    if not analysis.get("source_sha256"):
        raise ValueError(
            "words.json has no source_sha256; bind it with bind_legacy_words_json.py"
        )
    if analysis["source_sha256"] != source_hash:
        raise ValueError("words.json source sha256 does not match the book")
    unresolved = analysis_metrics.get("windows_unresolved", [])
    if not isinstance(unresolved, list) or unresolved:
        raise ValueError("unresolved required analysis")
    words = analysis.get("words")
    if not isinstance(words, list) or any(not isinstance(word, dict) for word in words):
        raise ValueError("words.json has no valid words list")
    wordlist = load_wordlist(wordlist_path, args.preset)
    tokens = [str(word.get("text", "")) for word in words]
    matches = find_matches(tokens, wordlist)
    unaligned = [
        index
        for match in matches
        for index in match.target
        if words[index].get("start_s") is None or words[index].get("end_s") is None
    ]
    info_json = _probe(ffmpeg, book)
    audio = [s for s in info_json.get("streams", []) if s.get("codec_type") == "audio"]
    if len(audio) != 1 or audio[0].get("codec_name") != "aac":
        raise ValueError("only a single AAC audio stream is supported")
    rate, channels = int(audio[0]["sample_rate"]), int(audio[0]["channels"])
    if channels not in (1, 2):
        raise ValueError("only mono or stereo audio is supported")
    frames = _count_frames(ffmpeg, book, rate, channels)
    info = PCMFormat(rate, channels, "f32", frames)
    duration = frames / rate
    if extra_paths:
        try:
            primary_duration = float(analysis["duration_seconds"])
            primary_rate = int(analysis["sample_rate"])
            primary_channels = int(analysis["channels"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(
                "primary words.json has invalid timeline metadata required for extras"
            ) from error
        if (
            not math.isfinite(primary_duration)
            or primary_rate != rate
            or primary_channels != channels
            or abs(primary_duration - duration) > 0.05
        ):
            raise ValueError("primary words.json timeline does not match the source")
    else:
        primary_duration, primary_rate, primary_channels = duration, rate, channels
    extra_transcripts: list[tuple[list[dict[str, Any]], list[Match]]] = []
    for extra_path in extra_paths:
        extra = json.loads(extra_path.read_text(encoding="utf-8"))
        if (
            extra.get("source_sha256") != source_hash
            and extra.get("derived_from_source_sha256") != source_hash
        ):
            if not extra.get("source_sha256"):
                raise ValueError(
                    f"{extra_path} has no source_sha256; bind it with "
                    "bind_legacy_words_json.py"
                )
            raise ValueError(f"{extra_path} source sha256 does not match the book")
        extra_words = extra.get("words")
        if not isinstance(extra_words, list) or any(
            not isinstance(word, dict) for word in extra_words
        ):
            raise ValueError(f"{extra_path} has no valid words list")
        try:
            extra_duration = float(extra["duration_seconds"])
            extra_rate = int(extra["sample_rate"])
            extra_channels = int(extra["channels"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{extra_path} has invalid timeline metadata") from error
        if (
            not math.isfinite(extra_duration)
            or abs(extra_duration - primary_duration) > 0.05
            or extra_rate != primary_rate
            or extra_channels != primary_channels
        ):
            raise ValueError(
                f"{extra_path} timeline must match duration within 50 ms, "
                f"sample_rate {primary_rate}, and channels {primary_channels}"
            )
        extra_tokens = [str(word.get("text", "")) for word in extra_words]
        extra_matches = find_matches(extra_tokens, wordlist)
        extra_unaligned = [
            index
            for match in extra_matches
            for index in match.target
            if extra_words[index].get("start_s") is None
            or extra_words[index].get("end_s") is None
        ]
        if not extra_unaligned and any(
            _timed_match_range(match, extra_words, duration) is None
            for match in extra_matches
        ):
            extra_unaligned = [
                index for match in extra_matches for index in match.target
            ]
        if extra_unaligned:
            raise ValueError(
                f"{extra_path} has unaligned required targets: "
                + ", ".join(str(index) for index in sorted(set(extra_unaligned)))
            )
        extra_transcripts.append((extra_words, extra_matches))
    before, after, fade = (
        args.before_ms / 1000,
        args.after_ms / 1000,
        args.fade_ms / 1000,
    )
    params: dict[str, object] = {
        "before_ms": args.before_ms,
        "after_ms": args.after_ms,
        "fade_ms": args.fade_ms,
        "curve": "cosine",
        "preset": args.preset,
        "wordlist_sha256": _hash_file(wordlist_path),
        "source_sha256": source_hash,
        "duration_seconds": duration,
        "sample_rate": rate,
        "channels": channels,
        "extra_words_json_sha256": [_hash_file(path) for path in extra_paths],
    }
    if unaligned:
        ass_indices = explain_unmatched_ass_like(tokens)
        ass_review = [
            {
                "index": index,
                "text": tokens[index],
                "start_s": words[index].get("start_s"),
                "end_s": words[index].get("end_s"),
            }
            for index in ass_indices
        ]
        _json(
            out_dir / "edits.json",
            {
                "edits": [],
                "params": params,
                "regions": [],
                "unaligned_target_indices": sorted(set(unaligned)),
                "unmatched_ass_like": ass_review,
            },
        )
        unaligned_summary = {
            "params": params,
            "total_edits": len(matches),
            "unaligned_target_count": len(set(unaligned)),
        }
        _json(out_dir / "summary.json", unaligned_summary)
        (out_dir / "report.txt").write_text(
            "Unaligned required targets (word indices): "
            + ", ".join(str(index) for index in sorted(set(unaligned)))
            + "\n",
            encoding="utf-8",
        )
        print(json.dumps(unaligned_summary, ensure_ascii=True, sort_keys=True))
        return 3
    range_entries: list[tuple[float, float, str]] = []
    match_sources: list[tuple[Match, list[dict[str, Any]], str]] = []
    for match in matches:
        timed = _timed_match_range(match, words, duration)
        if timed is not None:
            range_entries.append((*timed, "source"))
        match_sources.append((match, words, "source"))
    primary_ranges = _merge_origin_ranges(
        list(range_entries), duration, rate, before, after
    )
    extra_added = 0
    extra_extended = 0
    for extra_index, (extra_words, extra_matches) in enumerate(
        extra_transcripts, start=1
    ):
        for match in extra_matches:
            timed = _timed_match_range(match, extra_words, duration)
            if timed is None:
                continue
            start, end = timed
            overlaps = [
                region
                for region in primary_ranges
                if math.floor(max(0.0, start - before) * rate)
                <= math.ceil(min(duration, float(region["end_s"]) + after) * rate)
                and math.floor(max(0.0, float(region["start_s"]) - before) * rate)
                <= math.ceil(min(duration, end + after) * rate)
            ]
            if overlaps:
                extra_extended += 1
            else:
                extra_added += 1
            range_entries.append((start, end, f"extra:{extra_index}"))
            primary_ranges = _merge_origin_ranges(
                list(range_entries), duration, rate, before, after
            )
            match_sources.append((match, extra_words, f"extra:{extra_index}"))
    range_records = _merge_origin_ranges(
        list(range_entries), duration, rate, before, after
    )
    ranges = [(float(item["start_s"]), float(item["end_s"])) for item in range_records]
    PCMFormat(rate, channels, "f32", round(duration * rate))
    params["extra_ranges_added"] = extra_added
    params["extra_ranges_extended"] = extra_extended
    chapters = info_json.get("chapters", [])
    tag_overrides, changed_tags = filter_tags(
        info_json.get("format", {}).get("tags", {}), wordlist
    )
    chapter_overrides: dict[int, str] = {}
    for chapter_index, chapter in enumerate(chapters):
        title = chapter.get("tags", {}).get("title")
        if isinstance(title, str):
            masked = _tag_mask(title, wordlist)
            if masked != title:
                chapter_overrides[chapter_index] = masked
                changed_tags[f"chapter:{chapter_index}"] = 1
    edits: list[dict[str, Any]] = []
    category_counts: Counter[str] = Counter()
    level_counts: Counter[str] = Counter()
    entry_counts: Counter[str] = Counter()
    chapter_counts: Counter[str] = Counter()
    total_edited = 0.0
    for match, match_words, origin in match_sources:
        i, j = match.token_range
        timed = _timed_match_range(match, match_words, duration)
        if timed is None:
            continue
        start, end = timed
        chapter = _chapter_title(chapters, start)
        edits.append(
            {
                "index": i,
                "start_s": start,
                "end_s": end,
                "matched_entry": match.entry_text,
                "category": match.category,
                "level": match.level,
                "ambiguous": match.ambiguous,
                "surface": match.surface,
                "chapter_title": chapter,
                "context": _context(match_words, i, j),
                "origins": [origin],
                "region_index": next(
                    (
                        region_index
                        for region_index, (region_start, region_end) in enumerate(
                            ranges
                        )
                        if region_start <= start and end <= region_end
                    ),
                    None,
                ),
            }
        )
        category_counts[match.category] += 1
        level_counts[match.level] += 1
        entry_counts[match.entry_text] += 1
        chapter_counts[chapter or ""] += 1
    regions = []
    for region_index, (start, end) in enumerate(ranges):
        range_origins = range_records[region_index]["origins"]
        total_edited += min(duration, end + after) - max(0.0, start - before)
        padded_start = max(0.0, start - before)
        padded_end = min(duration, end + after)
        core_start = start + fade
        core_end = end - fade
        if core_start > core_end:
            core_start = core_end = (start + end) / 2
        regions.append(
            {
                "start_s": start,
                "end_s": end,
                "padded_start_s": padded_start,
                "padded_end_s": padded_end,
                "core_start_s": core_start,
                "core_end_s": core_end,
                "member_edit_indices": [
                    edit_index
                    for edit_index, edit in enumerate(edits)
                    if start <= float(edit["start_s"]) and float(edit["end_s"]) <= end
                ],
                "origins": range_origins,
            }
        )
    ass_indices = explain_unmatched_ass_like(tokens)
    ass_review = [
        {
            "index": i,
            "text": tokens[i],
            "start_s": words[i].get("start_s"),
            "end_s": words[i].get("end_s"),
        }
        for i in ass_indices
    ]
    edits_report = {
        "edits": edits,
        "params": params,
        "regions": regions,
        "unaligned_target_indices": [],
        "unmatched_ass_like": ass_review,
    }
    summary: dict[str, object] = {
        "params": {
            key: value
            for key, value in params.items()
            if key != "extra_words_json_sha256"
        },
        "total_edits": len(edits),
        "counts_by_category": dict(category_counts),
        "counts_by_level": dict(level_counts),
        "counts_by_entry": dict(entry_counts),
        "total_edited_seconds": total_edited,
        "per_chapter_counts": dict(chapter_counts),
        "unaligned_target_count": 0,
        "strict_only_extras": strict_only_counts(tokens, wordlist),
        "unmatched_ass_like_count": len(ass_review),
        "changed_tag_names_counts": changed_tags,
        "extra_ranges_added": extra_added,
        "extra_ranges_extended": extra_extended,
    }
    _json(out_dir / "edits.json", edits_report)
    (out_dir / "report.txt").write_text(
        f"Edits: {len(edits)}\nEdited seconds: {total_edited:.3f}\n"
        f"Unaligned targets: 0\n",
        encoding="utf-8",
    )
    _json(out_dir / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=True, sort_keys=True))
    if not edits and not tag_overrides and not chapter_overrides:
        raise ValueError("no changes means no duplicate")
    if args.dry_run:
        return 0
    destination = output_dir / f"{book.stem} (Censored).m4b"
    if destination.exists():
        raise FileExistsError(f"destination already exists: {destination}")
    staging = output_dir / f".exoplanet-staging-{uuid.uuid4().hex}.part"
    cover_streams = [
        stream
        for stream in info_json.get("streams", [])
        if stream.get("disposition", {}).get("attached_pic")
    ]
    cover_paths = [
        staging.with_name(f"{staging.name}.cover-{index}.jpg")
        for index in range(len(cover_streams))
    ]
    metadata_path = staging.with_name(f"{staging.name}.metadata.ffmeta")
    command_lines: list[list[str]] = []
    stage_times: dict[str, float] = {}
    try:
        stage_start = time.perf_counter()
        _frames, changed_frames, encode_command = _encode(
            ffmpeg, book, staging, info, ranges, before, after, fade
        )
        command_lines.append(encode_command)
        stage_times["decode_edit_encode_wall_seconds"] = (
            time.perf_counter() - stage_start
        )
        for stream, cover_path in zip(cover_streams, cover_paths):
            _extract_cover(ffmpeg, book, int(stream["index"]), cover_path)
        mux_command = [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "warning",
            "-xerror",
            "-n",
            "-i",
            str(staging),
        ]
        mux_command.extend(
            item for cover_path in cover_paths for item in ("-i", str(cover_path))
        )
        final_source_tags = {
            **info_json.get("format", {}).get("tags", {}),
            **tag_overrides,
        }
        metadata_text = ";FFMETADATA1\n" + "".join(
            f"{_ffmetadata_escape(str(key))}={_ffmetadata_escape(str(value))}\n"
            for key, value in final_source_tags.items()
        )
        metadata_path.write_text(metadata_text, encoding="utf-8", newline="\n")
        metadata_input = len(cover_paths) + 1
        mux_command += ["-f", "ffmetadata", "-i", str(metadata_path)]
        mux_command += ["-map", "0:a:0"]
        for index in range(len(cover_paths)):
            mux_command += [
                "-map",
                f"{index + 1}:v:0",
                f"-disposition:v:{index}",
                "attached_pic",
            ]
        mux_command += [
            "-map_chapters",
            "-1",
            "-map_metadata",
            str(metadata_input),
            "-c",
            "copy",
        ]
        mux_command += ["-f", "ipod", str(staging.with_suffix(".mux.m4b"))]
        muxed = staging.with_suffix(".mux.m4b")
        stage_start = time.perf_counter()
        _run_child(mux_command)
        _append_nero_chapters(
            staging.with_suffix(".mux.m4b"),
            [
                {
                    **chapter,
                    "tags": {
                        **chapter.get("tags", {}),
                        **(
                            {"title": chapter_overrides[index]}
                            if index in chapter_overrides
                            else {}
                        ),
                    },
                }
                for index, chapter in enumerate(chapters)
            ],
        )
        restored_freeform_tags = _restore_native_freeform_tags(
            book, staging.with_suffix(".mux.m4b"), tag_overrides
        )
        command_lines.append(mux_command)
        stage_times["mux_wall_seconds"] = time.perf_counter() - stage_start
        scratch_bytes = staging.stat().st_size + muxed.stat().st_size
        expected_chapters = len(chapters)
        staged_info = _probe(ffmpeg, staging)
        staged_audio = [
            stream
            for stream in staged_info.get("streams", [])
            if stream.get("codec_type") == "audio"
        ]
        if len(staged_audio) != 1:
            raise RuntimeError("staged file does not contain exactly one audio stream")
        validated = _probe(ffmpeg, muxed)
        final_audio = [
            stream
            for stream in validated.get("streams", [])
            if stream.get("codec_type") == "audio"
        ]
        if (
            len(final_audio) != 1
            or abs(
                float(staged_audio[0]["duration"]) - float(final_audio[0]["duration"])
            )
            > 0.025
        ):
            raise RuntimeError("final file audio duration differs from staged audio")
        actual_chapters = validated.get("chapters", [])
        if len(actual_chapters) != expected_chapters:
            raise RuntimeError("final file chapter count differs from source")
        for index, (old, new) in enumerate(zip(chapters, actual_chapters)):
            if abs(float(old["start_time"]) - float(new["start_time"])) > 0.001:
                raise RuntimeError("final file chapter timing differs from source")
            expected_title = chapter_overrides.get(
                index, old.get("tags", {}).get("title")
            )
            if expected_title != new.get("tags", {}).get("title"):
                raise RuntimeError("final file chapter title differs from source")
        source_tags = info_json.get("format", {}).get("tags", {})
        final_tags = validated.get("format", {}).get("tags", {})
        expected_tags = {
            **source_tags,
            **tag_overrides,
        }
        metadata_mismatches, metadata_infos = compare_format_tags(
            expected_tags, final_tags
        )
        metadata_report = {
            "mismatches": metadata_mismatches,
            "info": metadata_infos,
        }
        _json(out_dir / "metadata_validation.json", metadata_report)
        metadata_summary = {
            section: [
                {
                    key: item.get(key)
                    for key in ("name", "actual_name")
                    if item.get(key) is not None
                }
                | {
                    "expected_length": (
                        len(item["expected"])
                        if isinstance(item.get("expected"), str)
                        else None
                    ),
                    "actual_length": (
                        len(item["actual"])
                        if isinstance(item.get("actual"), str)
                        else None
                    ),
                    **({"kind": item["kind"]} if item.get("kind") is not None else {}),
                    **(
                        {"status": item["status"]}
                        if item.get("status") is not None
                        else {}
                    ),
                }
                for item in metadata_report[section]
            ]
            for section in ("mismatches", "info")
        }
        if metadata_mismatches:
            print(
                json.dumps(
                    {"metadata_validation": metadata_summary},
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
            names = ", ".join(
                f"{item['name']} (expected length "
                f"{len(item['expected']) if isinstance(item['expected'], str) else 'n/a'}, "
                f"actual length "
                f"{len(item['actual']) if isinstance(item['actual'], str) else 'n/a'})"
                for item in metadata_mismatches
            )
            raise RuntimeError(f"final file metadata was not preserved: {names}")
        source_attached = [
            stream
            for stream in info_json.get("streams", [])
            if stream.get("disposition", {}).get("attached_pic")
        ]
        final_attached = [
            stream
            for stream in validated.get("streams", [])
            if stream.get("disposition", {}).get("attached_pic")
        ]
        if len(source_attached) != len(final_attached) or any(
            original.get("codec_name") != copied.get("codec_name")
            for original, copied in zip(source_attached, final_attached)
        ):
            raise RuntimeError("final file attached cover differs from source")
        if source_hash != _hash_file(book):
            raise RuntimeError("source changed during censorship")
        _publish_no_replace(muxed, destination)
        staging.unlink(missing_ok=True)
        output_hash = _hash_file(destination)
        _json(
            out_dir / "metrics_censor.json",
            {
                **stage_times,
                "wall_seconds": time.perf_counter() - started,
                "process_cpu_seconds": time.process_time() - cpu_started,
                "peak_working_set_bytes": _peak_working_set(),
                "decoded_frames": frames,
                "frames_edited": changed_frames,
                "scratch_bytes": scratch_bytes,
                "output_size": destination.stat().st_size,
                "ffmpeg": str(ffmpeg),
                "ffmpeg_sha256": _hash_file(ffmpeg),
                "commands": command_lines,
                "source_sha256_before": source_hash,
                "source_sha256_after": _hash_file(book),
                "output_sha256": output_hash,
                "metadata_validation": metadata_report,
                "restored_freeform_tag_names": [
                    name for name, _atom in restored_freeform_tags
                ],
            },
        )
        return 0
    finally:
        staging.unlink(missing_ok=True)
        staging.with_suffix(".mux.m4b").unlink(missing_ok=True)
        for cover_path in cover_paths:
            cover_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)


def _peak_working_set() -> int | None:
    try:
        psutil = import_module("psutil")
        return int(psutil.Process().memory_info().peak_wset)
    except ImportError, AttributeError, OSError:
        return None


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--book", required=True, type=Path)
    parser.add_argument("--words-json", required=True, type=Path)
    parser.add_argument("--extra-words-json", action="append", type=Path, default=[])
    parser.add_argument("--wordlist", required=True, type=Path)
    parser.add_argument("--preset", default="moderate")
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--before-ms", type=float, default=80)
    parser.add_argument("--after-ms", type=float, default=80)
    parser.add_argument("--fade-ms", type=float, default=8)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> int:
    try:
        return _run(_arguments())
    except KeyboardInterrupt:
        return 130
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
