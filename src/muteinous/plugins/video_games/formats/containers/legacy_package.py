"""Bounded parser for the supported legacy cooked Unreal package layout."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Callable, cast

from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
)

TAG = 0x9E2A83C1
MAX_PACKAGE_BYTES = 1024 * 1024
MAX_RECORDS = 65_536


@dataclass(frozen=True, slots=True)
class LegacyPackage:
    header_size: int
    names: tuple[str, ...]
    soundwave_exports: tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class AudioRecord:
    codec: str
    chunks: tuple[tuple[str, int, int], ...]


def validate_audio_records(
    body: bytes,
    names: tuple[str, ...],
    header_size: int,
    rel: int,
    uexp_length: int,
    ubulk_length: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> AudioRecord:
    """Find exactly one structurally valid cooked OGG or UE4 OPUS record."""
    candidates: list[AudioRecord] = []

    def i32(at: int) -> int:
        if at < 0 or at + 4 > len(body):
            raise MalformedFormat("truncated cooked audio record")
        return cast(int, struct.unpack_from("<i", body, at)[0])

    def u32(at: int) -> int:
        if at < 0 or at + 4 > len(body):
            raise MalformedFormat("truncated cooked audio record")
        return cast(int, struct.unpack_from("<I", body, at)[0])

    def i64(at: int) -> int:
        if at < 0 or at + 8 > len(body):
            raise MalformedFormat("truncated cooked audio record")
        return cast(int, struct.unpack_from("<q", body, at)[0])

    for codec in ("OGG", "OPUS"):
        indices = [index for index, value in enumerate(names) if value == codec]
        if len(indices) != 1:
            continue
        target = struct.pack("<ii", indices[0], 0)
        search = 0
        while (p := body.find(target, search)) >= 0:
            if cancelled is not None and cancelled():
                raise ReadCancelled("Cooked audio record validation cancelled")
            search = p + 1
            try:
                if codec == "OGG":
                    if (
                        p < 8
                        or i32(p - 8) != 1
                        or i32(p - 4) != 1
                        or p + 28 > len(body)
                    ):
                        continue
                    flags, count, disk, offset = (
                        u32(p + 8),
                        i32(p + 12),
                        i32(p + 16),
                        i64(p + 20),
                    )
                    end = p + 28 + disk
                    if (
                        flags & 0x40
                        and not flags & (0x1 | 0x2 | 0x200 | 0x100 | 0x2000)
                        and count == disk
                        and disk > 0
                        and offset == header_size + rel + p + 28
                        and end + 16 == len(body)
                        and rel + p + 28 + disk <= uexp_length
                    ):
                        candidates.append(
                            AudioRecord("OGG", (("uexp", rel + p + 28, disk),))
                        )
                else:
                    if p < 24 or i32(p - 24) != 1 or p + 8 > len(body):
                        continue
                    chunk_count = i32(p - 4)
                    if chunk_count <= 0 or chunk_count > 65_536:
                        continue
                    at = p + 8
                    chunks: list[tuple[str, int, int]] = []
                    expected_external = 0
                    for _ in range(chunk_count):
                        if cancelled is not None and cancelled():
                            raise ReadCancelled(
                                "Cooked audio record validation cancelled"
                            )
                        if at + 24 > len(body) or i32(at) != 1:
                            raise MalformedFormat("truncated UE4 Opus chunk")
                        flags, count, disk, offset = (
                            u32(at + 4),
                            i32(at + 8),
                            i32(at + 12),
                            i64(at + 16),
                        )
                        payload = at + 24
                        if count <= 0 or count != disk:
                            raise MalformedFormat("invalid UE4 Opus chunk size")
                        if flags & 0x1:
                            if not flags & 0x100 or flags & (
                                0x2 | 0x200 | 0x800 | 0x2000 | 0x10000
                            ):
                                raise MalformedFormat(
                                    "unsupported external UE4 Opus chunk flags"
                                )
                            position = offset + header_size + uexp_length - 4
                            if position != expected_external:
                                raise MalformedFormat(
                                    "noncontiguous UE4 Opus bulk chunks"
                                )
                            expected_external += disk
                            source = "ubulk"
                            at = payload
                        else:
                            if not flags & 0x40 or flags & (0x1 | 0x100):
                                raise MalformedFormat(
                                    "unsupported inline UE4 Opus chunk flags"
                                )
                            if offset != header_size + rel + payload:
                                raise MalformedFormat("invalid inline UE4 Opus offset")
                            if payload + disk > len(body):
                                raise MalformedFormat("truncated inline UE4 Opus chunk")
                            position, source = rel + payload, "uexp"
                            at = payload + disk
                        data_size, audio_size = i32(at), i32(at + 4)
                        if data_size != disk or not 0 < audio_size <= disk:
                            raise MalformedFormat("invalid UE4 Opus audio size")
                        chunks.append((source, position, audio_size))
                        at += 8
                    if at == len(body) and expected_external == ubulk_length:
                        candidates.append(AudioRecord("OPUS", tuple(chunks)))
            except MalformedFormat:
                continue
    if len(candidates) != 1:
        raise MalformedFormat("cooked SoundWave has no unique supported audio record")
    return candidates[0]


def parse_package(
    data: bytes, *, cancelled: Callable[[], bool] | None = None
) -> LegacyPackage | None:
    """Return None for packages outside this explicitly supported layout."""
    try:
        if len(data) < 80 or len(data) > MAX_PACKAGE_BYTES:
            return None
        if struct.unpack_from("<Ii", data, 0) != (TAG, -7):
            return None
        at = 8

        def i32() -> int:
            nonlocal at
            if at + 4 > len(data):
                raise MalformedFormat("truncated legacy package")
            value = cast(int, struct.unpack_from("<i", data, at)[0])
            at += 4
            return value

        def string() -> str:
            nonlocal at
            size = i32()
            if size == -(1 << 31) or abs(size) > 1024:
                raise MalformedFormat("invalid legacy package string length")
            if size == 0:
                return ""
            width = 2 if size < 0 else 1
            length = abs(size) * width
            if at + length > len(data):
                raise MalformedFormat("truncated legacy package string")
            raw = data[at : at + length]
            if not raw.endswith(b"\0" * width):
                raise MalformedFormat("invalid legacy package string terminator")
            try:
                result = raw[:-width].decode("utf-16-le" if width == 2 else "utf-8")
            except UnicodeError as error:
                raise MalformedFormat("invalid legacy package string") from error
            at += length
            return result

        legacy_ue3, ue4, licensee, custom = (i32(), i32(), i32(), i32())
        del legacy_ue3, ue4, licensee
        if custom < 0 or custom > MAX_RECORDS or at + custom * 20 > len(data):
            return None
        at += custom * 20
        header_size = i32()
        folder = string()
        del folder
        if at + 4 > len(data):
            return None
        flags = struct.unpack_from("<I", data, at)[0]
        at += 4
        name_count, name_offset = i32(), i32()
        gather_count, gather_offset = i32(), i32()
        export_count, export_offset = i32(), i32()
        import_count, import_offset = i32(), i32()
        depends_offset = i32()
        del gather_count, gather_offset
        if (
            header_size != len(data)
            or not flags & 0x80000000
            or min(name_count, export_count, import_count) < 0
            or max(name_count, export_count, import_count) > MAX_RECORDS
            or min(name_offset, export_offset, import_offset, depends_offset) < 0
            or export_offset + export_count * 104 != depends_offset
            or import_offset + import_count * 28 != export_offset
            or not (0 <= name_offset <= import_offset)
        ):
            return None
        names: list[str] = []
        pos = name_offset
        for _ in range(name_count):
            if cancelled and cancelled():
                raise ReadCancelled("Legacy package parsing cancelled")
            start = pos
            at = start
            length = i32()
            if length == -(1 << 31) or abs(length) > 1024:
                raise MalformedFormat("invalid legacy name length")
            width = 2 if length < 0 else 1
            raw_size = abs(length) * width
            if pos + 4 + raw_size + 4 > import_offset:
                raise MalformedFormat("legacy name map exceeds bounds")
            raw = data[pos + 4 : pos + 4 + raw_size]
            if raw_size and not raw.endswith(b"\0" * width):
                raise MalformedFormat("invalid legacy name terminator")
            try:
                name = (
                    raw[:-width].decode("utf-16-le" if width == 2 else "utf-8")
                    if raw_size
                    else ""
                )
            except UnicodeError as error:
                raise MalformedFormat("invalid legacy name") from error
            if len(name) > 1024:
                raise MalformedFormat("legacy name exceeds size limit")
            names.append(name)
            pos = start + 4 + raw_size + 4
        imports: list[tuple[str, str, str]] = []
        for index in range(import_count):
            base = import_offset + index * 28
            fields = struct.unpack_from("<7i", data, base)
            package_index, _, class_index, _, _outer, object_index, _number = fields
            if (
                min(package_index, class_index, object_index) < 0
                or max(package_index, class_index, object_index) >= name_count
            ):
                imports.append(("", "", ""))
            else:
                imports.append(
                    (names[package_index], names[class_index], names[object_index])
                )
        exports: list[tuple[int, int]] = []
        for index in range(export_count):
            if cancelled and cancelled():
                raise ReadCancelled("Legacy package parsing cancelled")
            base = export_offset + index * 104
            class_index = struct.unpack_from("<i", data, base)[0]
            serial_size, serial_offset = struct.unpack_from("<qq", data, base + 28)
            if serial_size < 0 or serial_offset < 0:
                raise MalformedFormat("negative legacy export range")
            if serial_size and serial_offset < header_size:
                raise MalformedFormat("legacy export starts inside package header")
            if class_index < 0:
                ref = -class_index - 1
                if ref < len(imports) and imports[ref] == (
                    "/Script/CoreUObject",
                    "Class",
                    "SoundWave",
                ):
                    exports.append((serial_offset, serial_size))
        return LegacyPackage(header_size, tuple(names), tuple(exports))
    except (struct.error, IndexError, UnicodeError) as error:
        raise MalformedFormat("invalid legacy package") from error
