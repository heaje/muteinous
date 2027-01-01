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
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedSound,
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
_MIN_SOUND_BANK = 1024
_PROBE_BYTES = 80
_PROBE_WINDOW = 64


@dataclass(frozen=True, slots=True)
class UPKSound(Sound):
    package: Package = field(kw_only=True)
    data_offset: int = field(kw_only=True)
    data_size: int = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class UPKEntry(Sound):
    package: Package = field(kw_only=True)
    data_offset: int = field(kw_only=True)
    data_size: int = field(kw_only=True)


class _PackageView:
    def __init__(self, package: Package, source: BinaryIO, offset: int, size: int):
        self.package, self.source = package, source
        self.offset, self.size, self.position = offset, size, 0

    def seek(self, offset: int, whence: int = 0) -> int:
        target = (
            offset
            if whence == 0
            else self.position + offset
            if whence == 1
            else self.size + offset
        )
        if whence not in (0, 1, 2) or target < 0:
            raise ValueError("invalid seek")
        self.position = target
        return target

    def tell(self) -> int:
        return self.position

    def read(self, count: int = -1) -> bytes:
        amount = (
            self.size - self.position
            if count < 0
            else min(count, self.size - self.position)
        )
        if amount <= 0:
            return b""
        data = self.package.read(self.source, self.offset + self.position, amount)
        self.position += len(data)
        return data


@dataclass(frozen=True, slots=True)
class _Bank:
    offset: int
    size: int
    kind: str
    index_only: bool = False


def _after_properties(
    package: Package, stream: BinaryIO, export: Export
) -> tuple[int, tuple[int, ...]]:
    """Return where an export's property tags end, and its object properties."""
    error: Exception | None = None
    for byte_enum in (package.version >= 633, package.version < 633):
        reader = _Reader(
            package,
            stream,
            export.serial_offset,
            export.serial_offset + export.serial_size,
        )
        try:
            objects = _property_tags(reader, package, byte_enum)
        except (MalformedFormat, UnsupportedFormat) as problem:
            error = problem
            continue
        return reader.pos, objects
    assert error is not None
    raise error


def _find_banks(
    package: Package,
    stream: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> list[_Bank]:
    """Recognise sound banks that begin shortly after an export's properties."""
    head = package.read(stream, start, min(_PROBE_BYTES, end - start))
    for relative in range(min(_PROBE_WINDOW, len(head))):
        magic = head[relative : relative + 4]
        if magic == b"RIFF" and head[relative + 8 : relative + 12] in (
            b"icbf",
            b"isbf",
        ):
            return _riff_banks(package, stream, start + relative, end, cancelled)
        if magic == b"BKHD" and relative >= 16:
            flags, count, size, offset = struct.unpack_from(
                "<IIII", head, relative - 16
            )
            if flags == 0 and count == size and offset == start + relative:
                if size > end - offset:
                    raise MalformedFormat("Wwise bank exceeds its export")
                return [_Bank(offset, size, "bnk")]
    return []


def _visible_bank_signature(package: Package, stream: BinaryIO, export: Export) -> bool:
    head = package.read(stream, export.serial_offset, min(4096, export.serial_size))
    if b"BKHD" in head:
        return True
    position = 0
    while True:
        position = head.find(b"RIFF", position)
        if position < 0:
            return False
        if head[position + 12 - 4 : position + 12] in (b"icbf", b"isbf"):
            return True
        position += 4


def _riff_banks(
    package: Package,
    stream: BinaryIO,
    position: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> list[_Bank]:
    banks: list[_Bank] = []
    while end - position >= 12:
        if cancelled is not None and cancelled():
            raise ReadCancelled("Unreal package read cancelled")
        header = package.read(stream, position, 12)
        if header[:4] != b"RIFF":
            break
        size = struct.unpack_from("<I", header, 4)[0] + 8
        if size > end - position:
            raise MalformedFormat("ISACT RIFF chunk exceeds its export")
        if header[8:] == b"isbf":
            banks.append(
                _Bank(
                    position,
                    size,
                    "isb",
                    _index_only(package, stream, position, position + size, cancelled),
                )
            )
        position += size + (size & 1)
    return banks


def _index_only(
    package: Package,
    stream: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> bool:
    """Whether an ISACT bank only points at sample data kept elsewhere."""
    spans = [(start + 12, end)]
    points_elsewhere = False
    while spans:
        position, limit = spans.pop()
        while limit - position >= 8:
            if cancelled is not None and cancelled():
                raise ReadCancelled("Unreal package read cancelled")
            header = package.read(stream, position, 8)
            size = struct.unpack_from("<I", header, 4)[0]
            if size > limit - position - 8:
                raise MalformedFormat("ISACT chunk exceeds its bank")
            if header[:4] == b"data":
                return False
            if header[:4] == b"soff":
                points_elsewhere = True
            elif header[:4] == b"LIST" and size >= 4:
                spans.append((position + 12, position + 8 + size))
            position += 8 + size + (size & 1)
    return points_elsewhere


def _empty_bulk_entries(
    package: Package, stream: BinaryIO, start: int, end: int
) -> bool:
    size = end - start
    if size > 512 or size < 4 or size % 4:
        return False
    data = package.read(stream, start, size)
    words = struct.unpack(f"<{size // 4}I", data)
    return any(words) and all(
        value == 0 or value == start + index * 4 + 4
        for index, value in enumerate(words)
    )


def _full_object_path(package: Package, reference: int) -> str:
    names: list[str] = []
    seen: set[int] = set()
    current = reference
    while current:
        if current in seen or len(seen) >= 1024:
            raise MalformedFormat("Unreal object outer chain is cyclic")
        seen.add(current)
        if current > 0:
            if current > len(package.exports):
                raise MalformedFormat("Unreal export reference is out of range")
            export = package.exports[current - 1]
            names.append(_object_name(package, export.name, export.number))
            current = export.outer
        else:
            if -current > len(package.imports):
                raise MalformedFormat("Unreal import reference is out of range")
            imported = package.imports[-current - 1]
            names.append(_object_name(package, imported.name, imported.number))
            current = imported.outer
        if sum(map(len, names)) > MAX_IDENTITY_CHARS:
            raise UnsupportedFormat("Unreal sound path exceeds supported limit")
    return ".".join(reversed(names))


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
) -> tuple[tuple[tuple[int, int, int, int], ...], tuple[int, ...]]:
    serial_offset = export.serial_offset
    end = serial_offset + export.serial_size
    reader = _Reader(package, stream, serial_offset, end)
    objects = _property_tags(reader, package, byte_enum)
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
    return tuple(blocks), objects


def _property_tags(
    reader: _Reader, package: Package, byte_enum: bool
) -> tuple[int, ...]:
    reader.i32()  # net index
    objects: list[int] = []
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
        elif kind == "ObjectProperty":
            if size != 4:
                raise MalformedFormat("Invalid Unreal object property size")
            objects.append(reader.i32())
            continue
        reader.skip(size)
    else:
        raise MalformedFormat("Unreal property count exceeds supported limit")
    return tuple(objects)


def export_audio_layout(
    package: Package, stream: BinaryIO, export: Export
) -> tuple[int, int, int]:
    layouts = (package.version >= 633, package.version < 633)
    error: Exception | None = None
    for byte_enum in layouts:
        try:
            blocks, _objects = _properties(package, stream, export, byte_enum)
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


def upk_format(
    bnk_format: AudioFormat,
    isb_format: AudioFormat,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    def listing(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> SoundListing:
        package = read_package(stream, size, cancelled=cancelled)
        candidates: list[tuple[int, Export, str, str, bool]] = []
        problems: list[SoundProblem] = []
        candidate_count = 0
        for index, export in enumerate(package.exports):
            if cancelled is not None and cancelled():
                raise ReadCancelled("Unreal package read cancelled")
            try:
                cls = export_reference_name(package, export.class_index)
            except (MalformedFormat, UnsupportedFormat) as error:
                candidate_count += 1
                if candidate_count > MAX_SOUND_EXPORTS:
                    raise UnsupportedFormat(
                        "Unreal package has more sounds than the supported limit"
                    )
                problems.append(SoundProblem(f"export_{index}", error))
                continue
            wave = cls == "SoundNodeWave"
            bank_candidate = not wave and (
                cls.endswith("Bank")
                or ("Sound" in cls and export.serial_size >= _MIN_SOUND_BANK)
            )
            if not (wave or bank_candidate):
                continue
            candidate_count += 1
            if candidate_count > MAX_SOUND_EXPORTS:
                raise UnsupportedFormat(
                    "Unreal package has more sounds than the supported limit"
                )
            try:
                key = export_key(package, index)
            except MalformedFormat as error:
                if wave or cls == "WwiseBank":
                    problems.append(SoundProblem(f"export_{index}", error))
                continue
            except UnsupportedFormat as error:
                if wave:
                    raise
                if cls == "WwiseBank":
                    problems.append(SoundProblem(f"export_{index}", error))
                continue
            if key.rsplit(".", 1)[-1].startswith("Default__"):
                continue
            candidates.append((index, export, cls, key, wave))
        sounds: list[Sound] = []
        references: list[SoundReference] = []
        valid: list[tuple[str, int, int, int]] = []
        holders: list[tuple[str, list[_Bank]]] = []
        held: set[int] = set()
        bank_keys: list[str] = []
        pending: list[tuple[str, tuple[int, ...], Exception]] = []
        for index, export, class_name, key, wave in sorted(
            candidates, key=lambda row: row[1].serial_offset
        ):
            if cancelled is not None and cancelled():
                raise ReadCancelled("Unreal package read cancelled")
            end = export.serial_offset + export.serial_size
            if not wave:
                try:
                    package.read(
                        stream, export.serial_offset, min(4096, export.serial_size)
                    )
                except (MalformedFormat, UnsupportedFormat) as error:
                    problems.append(SoundProblem(key, error))
                    continue
                try:
                    position, _objects = _after_properties(package, stream, export)
                except (MalformedFormat, UnsupportedFormat) as error:
                    if class_name == "WwiseBank" or _visible_bank_signature(
                        package, stream, export
                    ):
                        problems.append(SoundProblem(key, error))
                    continue
                try:
                    banks = _find_banks(package, stream, position, end, cancelled)
                except (MalformedFormat, UnsupportedFormat) as error:
                    problems.append(SoundProblem(key, error))
                    held.add(index + 1)
                    bank_keys.append(key)
                    continue
                if banks:
                    held.add(index + 1)
                    holders.append((key, banks))
                    bank_keys.append(key)
                elif class_name == "WwiseBank":
                    try:
                        if not _empty_bulk_entries(package, stream, position, end):
                            problems.append(
                                SoundProblem(
                                    key,
                                    UnsupportedFormat(
                                        "Wwise bank data has an unrecognised layout"
                                    ),
                                )
                            )
                    except (MalformedFormat, UnsupportedFormat) as error:
                        problems.append(SoundProblem(key, error))
                continue
            parse_failed = False
            original_error: Exception | None = None
            try:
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
                continue
            except ReadCancelled:
                raise
            except (MalformedFormat, UnsupportedFormat) as error:
                original_error = error
                parse_failed = True
            assert original_error is not None
            try:
                position, objects = _after_properties(package, stream, export)
            except MalformedFormat, UnsupportedFormat:
                problems.append(SoundProblem(key, original_error))
                continue
            try:
                banks = _find_banks(package, stream, position, end, cancelled)
            except (MalformedFormat, UnsupportedFormat) as error:
                problems.append(SoundProblem(key, error))
                held.add(index + 1)
                bank_keys.append(key)
                continue
            if banks:
                held.add(index + 1)
                holders.append((key, banks))
                bank_keys.append(key)
                continue
            try:
                empty = parse_failed and _empty_bulk_entries(
                    package, stream, position, end
                )
            except MalformedFormat, UnsupportedFormat:
                empty = False
            if empty:
                pending.append((key, objects, original_error))
            else:
                problems.append(SoundProblem(key, original_error))

        for key, objects, pending_error in pending:
            if any(value > 0 and value in held for value in objects):
                continue
            try:
                imports = tuple(
                    _full_object_path(package, value) for value in objects if value < 0
                )
            except (MalformedFormat, UnsupportedFormat) as problem:
                problems.append(SoundProblem(key, problem))
                continue
            if imports:
                references.append(SoundReference("", key, 0, 0, imports))
            else:
                problems.append(
                    SoundProblem(
                        key,
                        UnsupportedFormat("SoundNodeWave has no supported PC audio"),
                    )
                )

        counts = Counter([item[0] for item in valid] + [key for key, _ in holders])
        total = 0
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
        for key, banks in holders:
            if counts[key] > 1:
                continue
            if len(banks) > 1:
                problems.append(
                    SoundProblem(
                        key,
                        UnsupportedFormat(
                            "Unreal export holds more than one sound bank"
                        ),
                    )
                )
                continue
            bank = banks[0]
            if bank.index_only:
                continue
            if bank.size > limits.max_bank_bytes:
                problems.append(
                    SoundProblem(
                        key,
                        UnsupportedFormat(
                            f"Unreal sound bank exceeds the {describe_limit(limits.max_bank_bytes)} limit"
                        ),
                    )
                )
                continue
            if total + bank.size > limits.max_archive_audio_bytes:
                problems.append(
                    SoundProblem(
                        key,
                        UnsupportedFormat(
                            f"Unreal package audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                        ),
                    )
                )
                continue
            total += bank.size
            fmt = bnk_format if bank.kind == "bnk" else isb_format
            assert fmt.sounds is not None
            view = cast(
                BinaryIO,
                _PackageView(package, stream, bank.offset, bank.size),
            )
            try:
                inner = fmt.sounds(view, bank.size, cancelled=cancelled)
            except (MalformedFormat, UnsupportedFormat) as error:
                problems.append(SoundProblem(key, error))
                continue
            problems.extend(
                SoundProblem(f"{key}::{problem.key}", problem.error)
                for problem in inner.problems
            )
            entry = UPKEntry(
                key,
                0,
                size,
                package=package,
                data_offset=bank.offset,
                data_size=bank.size,
            )
            sounds.extend(
                EmbeddedSound(
                    f"{key}::{item.key}",
                    0,
                    size,
                    item.prefetch,
                    format=fmt,
                    inner=item,
                    entry=entry,
                )
                for item in inner.sounds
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
            banks=tuple(bank_keys),
        )

    @contextmanager
    def open_sound(
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Iterator[AudioReader]:
        if isinstance(sound, EmbeddedSound):
            raise UnsupportedFormat(
                "Embedded Unreal bank sounds must be opened from their bank"
            )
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

    def copy_entry(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        if not isinstance(entry_sound, UPKEntry):
            raise MalformedFormat("Unreal bank entry has no package range")
        require_temporary_space(entry_sound.data_size)
        with temporary_writes(), package_reading(entry_sound.package.licensee):
            offset, remaining = entry_sound.data_offset, entry_sound.data_size
            while remaining:
                if cancelled is not None and cancelled():
                    raise ReadCancelled("Unreal bank copy cancelled")
                block = entry_sound.package.read(
                    source, offset, min(1024 * 1024, remaining)
                )
                if not block:
                    raise MalformedFormat("Unreal bank copy is truncated")
                write(block)
                offset += len(block)
                remaining -= len(block)

    return AudioFormat(
        "upk",
        frozenset({".upk", ".pcc"}),
        8,
        matches_upk_head,
        unsupported,
        sounds=listing,
        open_sound=open_sound,
        copy_entry=copy_entry,
        cross_references=True,
    )
