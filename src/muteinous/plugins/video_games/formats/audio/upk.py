"""Generic UE3 SoundNodeWave PC Ogg discovery and staged reading."""

from __future__ import annotations

import struct
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from typing import BinaryIO, cast

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    SoundProblem,
    SoundReference,
)
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.containers.upk import (
    Export,
    Package,
    classify_failure,
    package_reading,
    read_package,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

TAG = b"\xc1\x83\x2a\x9e"
_BULK_FLAGS = 0xBF
MAX_IDENTITY_CHARS = 1024
MAX_SOUND_EXPORTS = 65_536


@dataclass(frozen=True, slots=True)
class UPKSound(Sound):
    package: Package = field(kw_only=True)
    data_offset: int = field(kw_only=True)
    data_size: int = field(kw_only=True)


def matches_upk_head(head: bytes) -> bool:
    return (
        len(head) >= 8 and head[:4] == TAG and struct.unpack_from("<i", head, 4)[0] > 0
    )


def _fname(package: Package, cursor: "_Reader") -> tuple[str, int]:
    index, number = cursor.i32(), cursor.i32()
    if not 0 <= index < len(package.names):
        raise MalformedFormat("Unreal FName index is out of range")
    name = package.names[index]
    return (f"{name}_{number - 1}" if number else name), number


class _Reader:
    def __init__(self, package: Package, stream: BinaryIO, offset: int, end: int):
        self.package, self.stream, self.pos, self.end = package, stream, offset, end

    def take(self, count: int) -> bytes:
        if count < 0 or count > self.end - self.pos:
            raise MalformedFormat("Unreal export property exceeds bounds")
        result = self.package.read(self.stream, self.pos, count)
        self.pos += count
        return result

    def skip(self, count: int) -> None:
        if count < 0 or count > self.end - self.pos:
            raise MalformedFormat("Unreal export property exceeds bounds")
        self.pos += count

    def i32(self) -> int:
        return cast(int, struct.unpack("<i", self.take(4))[0])

    def u32(self) -> int:
        return cast(int, struct.unpack("<I", self.take(4))[0])

    def u64(self) -> int:
        return cast(int, struct.unpack("<Q", self.take(8))[0])


def _properties(
    package: Package, stream: BinaryIO, export: Export, byte_enum: bool
) -> tuple[tuple[int, int, int, int], ...]:
    serial_offset = export.serial_offset
    end = serial_offset + export.serial_size
    reader = _Reader(package, stream, serial_offset, end)
    reader.i32()  # net index
    for _ in range(1000):
        name, _number = _fname(package, reader)
        if name == "None":
            break
        kind, _ = _fname(package, reader)
        size, _array = reader.i32(), reader.i32()
        if size < 0:
            raise MalformedFormat("Negative Unreal property size")
        if kind == "StructProperty":
            _fname(package, reader)
        elif kind == "BoolProperty":
            reader.skip(1 if package.version >= 673 else 4)
        elif kind == "ByteProperty":
            if byte_enum:
                _fname(package, reader)
        reader.skip(size)
    else:
        raise MalformedFormat("Unreal property count exceeds supported limit")
    blocks = []
    for _ in range(2):
        flags = reader.u32()
        count, size, offset = reader.i32(), reader.i32(), reader.i32()
        if flags & ~_BULK_FLAGS or count < 0:
            raise MalformedFormat("Invalid Unreal audio bulk flags")
        data_at = reader.pos
        if not flags & (0x01 | 0x20):
            if size < 0 or size > end - data_at:
                raise MalformedFormat("Unreal inline bulk data exceeds export")
            if size and offset != data_at:
                raise MalformedFormat("Unreal inline bulk offset is inconsistent")
            if not flags & (0x02 | 0x10 | 0x80) and count != size:
                raise MalformedFormat("Unreal uncompressed bulk sizes differ")
            blocks.append((flags, count, size, data_at))
            reader.skip(size)
        else:
            blocks.append((flags, count, size, offset))
    return tuple(blocks)


def export_audio_layout(
    package: Package, stream: BinaryIO, export: Export
) -> tuple[int, int, int]:
    layouts = (package.version >= 633, package.version < 633)
    error: Exception | None = None
    for byte_enum in layouts:
        try:
            blocks = _properties(package, stream, export, byte_enum)
            pc = blocks[1]
            return pc[0], pc[2], pc[3]
        except (MalformedFormat, UnsupportedFormat) as problem:
            error = problem
    assert error is not None
    raise error


def _object_name(package: Package, index: int, number: int) -> str:
    if not 0 <= index < len(package.names):
        raise MalformedFormat("Unreal object name index is out of range")
    name = package.names[index]
    return f"{name}_{number - 1}" if number else name


def export_reference_name(package: Package, ref: int) -> str:
    if ref > 0:
        if ref > len(package.exports):
            raise MalformedFormat("Unreal export reference is out of range")
        item = package.exports[ref - 1]
        return _object_name(package, item.name, item.number)
    if ref < 0:
        if -ref > len(package.imports):
            raise MalformedFormat("Unreal import reference is out of range")
        imported = package.imports[-ref - 1]
        return _object_name(package, imported.name, imported.number)
    return "Class"


def export_key(package: Package, index: int) -> str:
    names: list[str] = []
    seen: set[int] = set()
    identity_chars = 0
    current = index + 1
    while current:
        if current in seen or len(seen) > 1024:
            raise MalformedFormat("Unreal export outer chain is cyclic")
        seen.add(current)
        item = package.exports[current - 1]
        name = _object_name(package, item.name, item.number)
        identity_chars += len(name) + bool(names)
        if identity_chars > MAX_IDENTITY_CHARS:
            raise UnsupportedFormat("Unreal sound path exceeds supported limit")
        names.append(name)
        current = item.outer
        if current < 0:
            name = export_reference_name(package, current)
            identity_chars += len(name) + bool(names)
            if identity_chars > MAX_IDENTITY_CHARS:
                raise UnsupportedFormat("Unreal sound path exceeds supported limit")
            names.append(name)
            break
        if current > len(package.exports):
            raise MalformedFormat("Unreal outer reference is out of range")
    return ".".join(reversed(names))


def upk_format(limits: AudioLimits = DEFAULT_LIMITS) -> AudioFormat:
    def listing(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> SoundListing:
        package = read_package(stream, size, cancelled=cancelled)
        if "SoundNodeWave" not in package.names:
            return SoundListing(())
        sounds: list[UPKSound] = []
        problems: list[SoundProblem] = []
        references: list[SoundReference] = []
        total = 0
        sound_export_count = 0
        valid: list[tuple[str, int, int, int]] = []
        for index, export in enumerate(package.exports):
            if cancelled is not None and cancelled():
                raise ReadCancelled("Unreal package read cancelled")
            fallback_key = f"export_{index}"
            try:
                class_name = export_reference_name(package, export.class_index)
            except (MalformedFormat, UnsupportedFormat) as error:
                sound_export_count += 1
                if sound_export_count > MAX_SOUND_EXPORTS:
                    raise UnsupportedFormat(
                        "Unreal package has more sounds than the supported limit"
                    )
                problems.append(SoundProblem(fallback_key, error))
                continue
            if class_name != "SoundNodeWave":
                continue
            sound_export_count += 1
            if sound_export_count > MAX_SOUND_EXPORTS:
                raise UnsupportedFormat(
                    "Unreal package has more sounds than the supported limit"
                )
            try:
                key = export_key(package, index)
            except MalformedFormat as error:
                problems.append(SoundProblem(fallback_key, error))
                continue
            try:
                if key.rsplit(".", 1)[-1].startswith("Default__"):
                    continue
                flags, data_size, data_offset = export_audio_layout(
                    package, stream, export
                )
                if flags & 0x01:
                    owner, separator, path = key.partition(".")
                    references.append(
                        SoundReference(
                            owner if separator else "",
                            path if separator else key,
                            data_size,
                            data_offset,
                        )
                    )
                    continue
                if flags & (0x02 | 0x10 | 0x80) or flags & 0x20 or data_size <= 0:
                    raise UnsupportedFormat("SoundNodeWave has no supported PC audio")
                if data_size > limits.max_sound_bytes:
                    raise UnsupportedFormat(
                        f"Unreal sound exceeds the {describe_limit(limits.max_sound_bytes)} limit"
                    )
                if package.read(stream, data_offset, min(4, data_size)) != b"OggS":
                    raise UnsupportedFormat("SoundNodeWave PC audio is not Ogg Vorbis")
                valid.append((key, index, data_offset, data_size))
            except ReadCancelled:
                raise
            except (MalformedFormat, UnsupportedFormat) as error:
                problems.append(SoundProblem(key, error))
        counts = Counter(item[0] for item in valid)
        for key, index, data_offset, data_size in valid:
            if counts[key] > 1:
                continue
            if total + data_size > limits.max_archive_audio_bytes:
                problems.append(
                    SoundProblem(
                        key,
                        UnsupportedFormat(
                            f"Unreal package audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                        ),
                    )
                )
                continue
            total += data_size
            sounds.append(
                UPKSound(
                    key,
                    0,
                    size,
                    package=package,
                    data_offset=data_offset,
                    data_size=data_size,
                    data_location=(data_size, data_offset),
                )
            )
        for key, count in counts.items():
            if count > 1:
                problems.append(
                    SoundProblem(key, MalformedFormat("Duplicate Unreal sound path"))
                )
        return SoundListing(
            tuple(sounds),
            tuple(
                SoundProblem(
                    problem.key, classify_failure(problem.error, package.licensee)
                )
                for problem in problems
            ),
            references=tuple(references),
        )

    @contextmanager
    def open_sound(
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Iterator[AudioReader]:
        if not isinstance(sound, UPKSound):
            raise MalformedFormat("Unreal sound has no package")
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as staged:
            if sound.data_size > 8 * 1024 * 1024:
                require_temporary_space(sound.data_size)
            with temporary_writes():
                offset = sound.data_offset
                remaining = sound.data_size
                with package_reading(sound.package.licensee):
                    while remaining:
                        if cancelled is not None and cancelled():
                            raise ReadCancelled("Unreal sound read cancelled")
                        part = sound.package.read(
                            source, offset, min(1024 * 1024, remaining)
                        )
                        staged.write(part)
                        offset += len(part)
                        remaining -= len(part)
            staged.seek(0)
            if staged.read(4) != b"OggS":
                raise MalformedFormat("Unreal sound no longer starts with OggS")
            staged.seek(0)
            try:
                reader = OGG_FORMAT.open(
                    cast(BinaryIO, staged), sound.data_size, cancelled=cancelled
                )
            except DecoderUnavailable as error:
                raise UnsupportedFormat(str(error)) from error
            with closing(reader):
                yield reader

    def unsupported(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("Unreal packages must be opened sound by sound")

    return AudioFormat(
        "upk",
        frozenset({".upk", ".pcc"}),
        8,
        matches_upk_head,
        unsupported,
        sounds=listing,
        open_sound=open_sound,
        cross_references=True,
    )
