"""In-place HCA edits for SEAD sound banks."""

from __future__ import annotations

import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.infrastructure.sources.fingerprints import (
    FingerprintCancelled,
    SourceHasher,
    fingerprint_file,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio import sead
from muteinous.plugins.video_games.formats.audio.hca import (
    parse_hca_header,
    silence_hca,
    verify_silenced_hca,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_BLOCK = 64 * 1024


@dataclass(frozen=True, slots=True)
class SeadMaterial:
    index: int
    codec: int
    channels: int
    rate: int
    encrypted: bool
    hca_header_extent: tuple[int, int] | None
    frame_data_extent: tuple[int, int] | None
    declared_frame_size: int | None = None


@dataclass(frozen=True, slots=True)
class SeadPatch:
    index: int
    pcm: PCMFormat
    instruction: AudioInstruction


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("SEAD writing cancelled")


def sead_materials(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> tuple[SeadMaterial, ...]:
    sead._check_header(stream, size, size)
    magic = sead._read(stream, 0, 4, size)
    section = sead._section_layout(stream, size, magic)
    offsets = sead._material_offsets(stream, size, section, cancelled)
    result = []
    for index, material in enumerate(offsets, 1):
        _check(cancelled)
        raw = sead._read(stream, material, sead.MATERIAL_HEADER_SIZE, size)
        channels, codec = raw[4], raw[5]
        rate, extra_size, stream_size = (
            struct.unpack_from("<I", raw, 8)[0],
            struct.unpack_from("<I", raw, 0x14)[0],
            struct.unpack_from("<I", raw, 0x18)[0],
        )
        header_extent = frame_extent = None
        declared_frame_size = None
        encrypted = False
        if codec == 7:
            extra = material + 0x20
            if extra_size < 0x10 or extra + extra_size > size:
                raise MalformedFormat("Invalid SEAD HCA extradata extent")
            wrapper = sead._read(stream, extra, 0x10, size)
            header_size = int.from_bytes(wrapper[2:4], "little")
            declared_frame_size = int.from_bytes(wrapper[4:6], "little")
            encrypted = bool(wrapper[0x0D])
            if header_size < 8 or extra_size != 0x10 + header_size:
                raise MalformedFormat("SEAD HCA header size is inconsistent")
            header_start = extra + 0x10
            frame_start = extra + extra_size
            if frame_start + stream_size > size:
                raise MalformedFormat("SEAD HCA frames exceed bank")
            header_extent = (header_start, header_size)
            frame_extent = (frame_start, stream_size)
        elif extra_size and material + 0x20 + extra_size > size:
            raise MalformedFormat("SEAD material extradata exceeds bank")
        result.append(
            SeadMaterial(
                index,
                codec,
                channels,
                rate,
                encrypted,
                header_extent,
                frame_extent,
                declared_frame_size,
            )
        )
    return tuple(result)


def censor_sead_material(
    header: bytes,
    frames: bytes,
    material: SeadMaterial,
    patch: SeadPatch,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    if (
        material.codec != 7
        or material.hca_header_extent is None
        or material.frame_data_extent is None
    ):
        raise UnsupportedFormat("Only HCA SEAD materials can be written")
    if material.encrypted:
        raise UnsupportedFormat("Encrypted SEAD HCA is unsupported")
    parsed = parse_hca_header(header)
    if (
        parsed.header_size != material.hca_header_extent[1]
        or parsed.frame_size != material.declared_frame_size
        or len(frames) != parsed.frame_count * parsed.frame_size
        or material.frame_data_extent is None
        or material.frame_data_extent[1] != len(frames)
    ):
        raise MalformedFormat("SEAD HCA metadata does not match header")
    if (material.channels, material.rate) != (parsed.channels, parsed.rate):
        raise MalformedFormat("SEAD material format does not match HCA header")
    return silence_hca(
        header, frames, patch.instruction, patch.pcm, cancelled=cancelled
    )


def _fingerprint(path: Path, cancelled: Callable[[], bool] | None) -> SourceFingerprint:
    try:
        return fingerprint_file(path, cancelled=cancelled)
    except FingerprintCancelled as error:
        raise ReadCancelled("SEAD writing cancelled") from error


def write_censored_sead(
    original: Path,
    staged: Path,
    patches: Sequence[SeadPatch],
    *,
    fingerprint: SourceFingerprint,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    created = False
    try:
        with open_stable_source(original) as (source, size):
            hasher = SourceHasher()
            source.seek(0)
            while True:
                _check(cancelled)
                block = source.read(_BLOCK)
                if not block:
                    break
                hasher.update(block)
            if hasher.bytes_read != size or hasher.fingerprint() != fingerprint:
                raise StaleSourceEvidenceError("SEAD source fingerprint changed")
            materials = sead_materials(source, size, cancelled=cancelled)
            requested: dict[int, SeadPatch] = {}
            for patch in patches:
                if patch.index in requested or not 1 <= patch.index <= len(materials):
                    raise UnsupportedFormat("Invalid or duplicate SEAD patch index")
                requested[patch.index] = patch
            grouped: dict[tuple[int, int], list[tuple[SeadMaterial, SeadPatch]]] = {}
            for index, patch in requested.items():
                material = materials[index - 1]
                if material.frame_data_extent is None:
                    raise UnsupportedFormat("SEAD material is not HCA")
                grouped.setdefault(material.frame_data_extent, []).append(
                    (material, patch)
                )
            edits = []
            for extent, entries in grouped.items():
                pcm = entries[0][1].pcm
                if any(item.pcm != pcm for _, item in entries):
                    raise UnsupportedFormat(
                        "Shared HCA data has conflicting PCM formats"
                    )
                cuts = tuple(
                    cut for _, item in entries for cut in item.instruction.cuts
                )
                instruction = replace(entries[0][1].instruction, cuts=cuts)
                edit = SeadPatch(entries[0][1].index, pcm, instruction)
                for material in materials:
                    other = material.frame_data_extent
                    if other is None:
                        continue
                    a, n = extent
                    b, m = other
                    overlaps = a < b + m and b < a + n
                    if overlaps and material.index not in {
                        entry.index for entry, _ in entries
                    }:
                        raise UnsupportedFormat(
                            "Patched HCA extent is shared or overlaps an unpatched material"
                        )
                edits.append((extent, entries[0][0], edit))
            edits.sort(key=lambda entry: entry[0][0])
            for previous, current in zip(edits, edits[1:]):
                if current[0][0] < previous[0][0] + previous[0][1]:
                    raise UnsupportedFormat("Overlapping SEAD HCA data extents")
            with staged.open("xb") as output:
                created = True
                position = 0
                for (offset, length), material, patch in edits:
                    _check(cancelled)
                    source.seek(offset)
                    frames = source.read(length)
                    assert material.hca_header_extent is not None
                    h_offset, h_size = material.hca_header_extent
                    source.seek(h_offset)
                    header = source.read(h_size)
                    replacement = censor_sead_material(
                        header, frames, material, patch, cancelled=cancelled
                    )
                    source.seek(position)
                    while position < offset:
                        block = source.read(min(_BLOCK, offset - position))
                        if not block:
                            raise MalformedFormat("SEAD source ended during copy")
                        output.write(block)
                        position += len(block)
                    output.write(replacement)
                    position = offset + length
                source.seek(position)
                while True:
                    _check(cancelled)
                    block = source.read(_BLOCK)
                    if not block:
                        break
                    output.write(block)
            with (
                open_stable_source(original) as (before, before_size),
                staged.open("rb") as after,
            ):
                if before_size != size or staged.stat().st_size != size:
                    raise MalformedFormat("Staged SEAD size changed")
                cursor = 0
                for (offset, length), material, patch in edits:
                    assert material.frame_data_extent == (offset, length)
                    while cursor < offset:
                        _check(cancelled)
                        amount = min(_BLOCK, offset - cursor)
                        before.seek(cursor)
                        after.seek(cursor)
                        if before.read(amount) != after.read(amount):
                            raise MalformedFormat(
                                "Staged SEAD changed outside HCA frames"
                            )
                        cursor += amount
                    before.seek(offset)
                    original_frames = before.read(length)
                    after.seek(offset)
                    actual = after.read(length)
                    assert material.hca_header_extent is not None
                    h_offset, h_size = material.hca_header_extent
                    before.seek(h_offset)
                    header = before.read(h_size)
                    verify_silenced_hca(
                        header,
                        original_frames,
                        actual,
                        patch.instruction,
                        patch.pcm,
                        cancelled=cancelled,
                    )
                    cursor = offset + length
                while cursor < size:
                    _check(cancelled)
                    amount = min(_BLOCK, size - cursor)
                    before.seek(cursor)
                    after.seek(cursor)
                    if before.read(amount) != after.read(amount):
                        raise MalformedFormat("Staged SEAD changed outside HCA frames")
                    cursor += amount
                if sead_materials(before, size, cancelled=cancelled) != sead_materials(
                    after, size, cancelled=cancelled
                ):
                    raise MalformedFormat("Staged SEAD material table changed")
            return _fingerprint(staged, cancelled)
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(f"Could not remove staged SEAD file: {cleanup_error}")
        raise
