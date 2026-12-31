"""Write stored-only version 1200 PH3ARCV (P3A) archives."""

from __future__ import annotations

import struct
from collections.abc import Callable, Sequence
from pathlib import Path

from muteinous.plugins.video_games.formats.containers.zip_archive import unsafe_name
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_P1 = 11400714785074694791
_P2 = 14029467366897019727
_P3 = 1609587929392839161
_P4 = 9650029242287828579
_P5 = 2870177450012600261
_MASK = (1 << 64) - 1
_CHUNK = 64 * 1024


def xxh64(data: bytes) -> int:
    """Return the seed-zero XXH64 digest of data."""

    def rotate(value: int, count: int) -> int:
        return ((value << count) | (value >> (64 - count))) & _MASK

    def round_(accumulator: int, value: int) -> int:
        return rotate((accumulator + value * _P2) & _MASK, 31) * _P1 & _MASK

    view = memoryview(data)
    position = 0
    if len(view) >= 32:
        v1, v2, v3, v4 = (_P1 + _P2) & _MASK, _P2, 0, (-_P1) & _MASK
        stripe_end = len(view) - len(view) % 32
        stripes = view[:stripe_end]
        for v_a, v_b, v_c, v_d in struct.iter_unpack("<QQQQ", stripes):
            v1 = round_(v1, v_a)
            v2 = round_(v2, v_b)
            v3 = round_(v3, v_c)
            v4 = round_(v4, v_d)
        position = stripe_end
        result = (
            rotate(v1, 1) + rotate(v2, 7) + rotate(v3, 12) + rotate(v4, 18)
        ) & _MASK
        for value in (v1, v2, v3, v4):
            result = ((result ^ round_(0, value)) * _P1 + _P4) & _MASK
    else:
        result = _P5
    result = (result + len(view)) & _MASK
    while position <= len(view) - 8:
        value = struct.unpack_from("<Q", view, position)[0]
        result = (rotate(result ^ round_(0, value), 27) * _P1 + _P4) & _MASK
        position += 8
    if position <= len(view) - 4:
        value = struct.unpack_from("<I", view, position)[0]
        result = (rotate(result ^ (value * _P1 & _MASK), 23) * _P2 + _P3) & _MASK
        position += 4
    while position < len(view):
        result = rotate(result ^ (view[position] * _P5 & _MASK), 11) * _P1 & _MASK
        position += 1
    result ^= result >> 33
    result = result * _P2 & _MASK
    result ^= result >> 29
    result = result * _P3 & _MASK
    result ^= result >> 32
    return result & _MASK


def write_p3a(
    destination: Path,
    entries: Sequence[tuple[str, Path]],
    *,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    """Write validated stored entries to a new P3A archive."""
    if not entries or len(entries) > 200_000:
        raise UnsupportedFormat("Unsupported P3A entry count")
    prepared: list[tuple[bytes, str, Path, int, int]] = []
    folded_names: set[str] = set()
    for name, source in entries:
        try:
            encoded = name.encode("utf-8")
        except UnicodeEncodeError as error:
            raise UnsupportedFormat("P3A name is not UTF-8 encodable") from error
        if not encoded or b"\0" in encoded or len(encoded) > 255 or unsafe_name(name):
            raise UnsupportedFormat("Unsafe or unsupported P3A name")
        folded = name.casefold()
        if folded in folded_names:
            raise UnsupportedFormat("Duplicate P3A name")
        folded_names.add(folded)
        prepared.append((encoded, name, source, 0, 0))
    prepared.sort(key=lambda item: item[0])

    measured: list[tuple[bytes, str, Path, int, int]] = []
    for encoded, name, source, _, _ in prepared:
        if cancelled is not None and cancelled():
            raise ReadCancelled("P3A write cancelled")
        data = source.read_bytes()
        measured.append((encoded, name, source, len(data), xxh64(data)))

    header24 = b"PH3ARCV\0" + struct.pack("<IIQ", 0, 1200, len(measured))
    offset = 48 + len(measured) * 304
    records = bytearray()
    for encoded, _, _, size, digest in measured:
        records.extend(encoded.ljust(256, b"\0"))
        records.extend(struct.pack("<QQQQQ", 0, size, size, offset, digest))
        records.extend(struct.pack("<Q", digest))
        offset += size
    tail = struct.pack("<II", 16, 304)
    prefix = (
        header24
        + struct.pack("<Q", xxh64(header24))
        + struct.pack("<Q", xxh64(tail))
        + tail
        + records
    )

    created = False
    try:
        with destination.open("xb") as output:
            created = True
            output.write(prefix)
            for _, _, source, expected_size, expected_hash in measured:
                if cancelled is not None and cancelled():
                    raise ReadCancelled("P3A write cancelled")
                data = source.read_bytes()
                if len(data) != expected_size or xxh64(data) != expected_hash:
                    raise MalformedFormat("P3A source changed while writing")
                output.write(data)
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
