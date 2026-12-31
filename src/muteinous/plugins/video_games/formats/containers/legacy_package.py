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
MAX_PACKAGE_BYTES = 16 * 1024 * 1024
MAX_RECORDS = 262_144


@dataclass(frozen=True, slots=True)
class LegacyPackage:
    header_size: int
    names: tuple[str, ...]
    soundwave_exports: tuple[tuple[int, int], ...]
    class_exports: tuple[tuple[str, int, int], ...] = ()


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
    codec_indices: tuple[tuple[str, tuple[int, ...]], ...] | None = None,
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

    indices_by_codec = (
        dict(codec_indices)
        if codec_indices is not None
        else {
            codec: tuple(index for index, value in enumerate(names) if value == codec)
            for codec in ("OGG", "OPUS")
        }
    )
    for codec in ("OGG", "OPUS"):
        indices = indices_by_codec.get(codec, ())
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


def _name_map(
    data: bytes,
    name_offset: int,
    name_count: int,
    table_end: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[str, ...]:
    names: list[str] = []
    pos = name_offset
    try:
        for _ in range(name_count):
            if cancelled is not None and cancelled():
                raise ReadCancelled("Legacy package parsing cancelled")
            if pos + 4 > table_end:
                raise MalformedFormat("legacy name map exceeds bounds")
            length = struct.unpack_from("<i", data, pos)[0]
            if length == -(1 << 31) or abs(length) > 1024:
                raise MalformedFormat("invalid legacy name length")
            width = 2 if length < 0 else 1
            size = abs(length) * width
            if pos + 4 + size + 4 > table_end:
                raise MalformedFormat("legacy name map exceeds bounds")
            raw = data[pos + 4 : pos + 4 + size]
            if size and not raw.endswith(b"\0" * width):
                raise MalformedFormat("invalid legacy name terminator")
            try:
                value = (
                    raw[:-width].decode("utf-16-le" if width == 2 else "utf-8")
                    if size
                    else ""
                )
            except UnicodeError:
                raise MalformedFormat("invalid legacy name")
            if len(value) > 1024:
                raise MalformedFormat("legacy name exceeds size limit")
            names.append(value)
            pos += 8 + size
    except struct.error:
        raise MalformedFormat("invalid legacy name map")
    return tuple(names)


def soundwave_export_classes(
    data: bytes, *, cancelled: Callable[[], bool] | None = None
) -> tuple[str, ...]:
    """Return imported SoundWave-like class names used by exports."""
    try:
        if len(data) < 16 or struct.unpack_from("<I", data)[0] != TAG:
            return ()
        legacy = struct.unpack_from("<i", data, 4)[0]
        if legacy not in (-6, -7, -8, -9):
            return ()
        at = 8

        def take() -> int:
            nonlocal at
            value = cast(int, struct.unpack_from("<i", data, at)[0])
            at += 4
            return value

        take()  # LegacyUE3Version
        take()  # FileVersionUE4
        ue5_version = 0
        if legacy <= -8:
            ue5_version = take()
        take()  # FileVersionLicensee
        # Unversioned cooked packages store UE5 version 0 and still save the hash.
        has_saved_hash = legacy <= -9 and (ue5_version == 0 or ue5_version >= 1016)
        if has_saved_hash:
            at += 20
            take()  # TotalHeaderSize
        custom = take()
        if custom < 0 or custom > MAX_RECORDS:
            return ()
        at += custom * 20
        if not has_saved_hash:
            take()  # TotalHeaderSize
        folder_length = take()
        if folder_length == -(1 << 31) or abs(folder_length) > 1024:
            return ()
        at += abs(folder_length) * (2 if folder_length < 0 else 1)
        flags = struct.unpack_from("<I", data, at)[0]
        at += 4
        if not flags & 0x80000000:
            return ()
        name_count, name_offset = take(), take()
        if name_count < 0 or name_count > MAX_RECORDS:
            return ()

        def candidate() -> tuple[int, int, int, int, int, int] | None:
            for soft_fields in (0, 2):
                base = at + soft_fields * 4
                for tail_fields in (0, 1, 4, 5):
                    try:
                        fields = struct.unpack_from("<6i", data, base)
                        (
                            _,
                            _,
                            export_count,
                            export_offset,
                            import_count,
                            import_offset,
                        ) = fields
                        depends = struct.unpack_from(
                            "<i", data, base + 24 + tail_fields * 4
                        )[0]
                    except struct.error:
                        continue
                    if (
                        import_count <= 0
                        or export_count <= 0
                        or max(import_count, export_count) > MAX_RECORDS
                    ):
                        continue
                    if not (
                        0
                        <= name_offset
                        <= import_offset
                        <= export_offset
                        <= depends
                        <= len(data)
                    ):
                        continue
                    import_size = export_offset - import_offset
                    export_size = depends - export_offset
                    if import_size % import_count or export_size % export_count:
                        continue
                    import_stride = import_size // import_count
                    export_stride = export_size // export_count
                    if (
                        import_stride not in (28, 32, 36, 40)
                        or not 64 <= export_stride <= 160
                        or export_stride % 4
                    ):
                        continue
                    return (
                        import_count,
                        import_offset,
                        import_stride,
                        export_count,
                        export_offset,
                        export_stride,
                    )
            return None

        layout = candidate()
        if layout is None:
            return ()
        (
            import_count,
            import_offset,
            import_stride,
            export_count,
            export_offset,
            export_stride,
        ) = layout
        try:
            names = _name_map(
                data, name_offset, name_count, import_offset, cancelled=cancelled
            )
        except MalformedFormat:
            return ()
        imports = []
        for index in range(import_count):
            if cancelled is not None and cancelled():
                raise ReadCancelled("Legacy package parsing cancelled")
            base_import = import_offset + index * import_stride
            package_index, _, class_index, _, _, object_index, _ = struct.unpack_from(
                "<7i", data, base_import
            )
            imports.append(
                (
                    names[package_index],
                    names[class_index],
                    names[object_index],
                )
                if min(package_index, class_index, object_index) >= 0
                and max(package_index, class_index, object_index) < len(names)
                else ("", "", "")
            )
        found: list[str] = []
        for index in range(export_count):
            if cancelled is not None and cancelled():
                raise ReadCancelled("Legacy package parsing cancelled")
            class_index = struct.unpack_from(
                "<i", data, export_offset + index * export_stride
            )[0]
            if (
                class_index < 0
                and -class_index - 1 < len(imports)
                and imports[-class_index - 1][:2] == ("/Script/CoreUObject", "Class")
            ):
                class_name = imports[-class_index - 1][2]
                if class_name == "SoundWave" or class_name.endswith("SoundWave"):
                    found.append(class_name)
        return tuple(found)
    except MalformedFormat, struct.error, IndexError:
        return ()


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
        names = _name_map(
            data, name_offset, name_count, import_offset, cancelled=cancelled
        )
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
        class_exports: list[tuple[str, int, int]] = []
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
                if ref < len(imports) and imports[ref][:2] == (
                    "/Script/CoreUObject",
                    "Class",
                ):
                    class_name = imports[ref][2]
                    class_exports.append((class_name, serial_offset, serial_size))
                    if class_name == "SoundWave":
                        exports.append((serial_offset, serial_size))
        return LegacyPackage(
            header_size, tuple(names), tuple(exports), tuple(class_exports)
        )
    except (struct.error, IndexError, UnicodeError) as error:
        raise MalformedFormat("invalid legacy package") from error
