"""Small synthetic AKPK package builder for contract tests."""

from __future__ import annotations

import struct
from collections.abc import Iterable


def build_package(
    *,
    banks: Iterable[tuple[int, int, bytes | int]] = (),
    streams: Iterable[tuple[int, int, bytes | int]] = (),
    externals: Iterable[tuple[int, int, bytes | int]] = (),
    languages: Iterable[tuple[int, str]] = ((0, "English"),),
    block_size: int = 1,
) -> bytes:
    """Build AKPK v1; records are ``(id, language_id, payload)`` tuples."""
    lang_items = tuple(languages)
    lang_rows = bytearray(4 + 8 * len(lang_items))
    struct.pack_into("<I", lang_rows, 0, len(lang_items))
    for index, (language_id, name) in enumerate(lang_items):
        encoded = name.encode("utf-16-le") + b"\0\0"
        struct.pack_into("<II", lang_rows, 4 + index * 8, len(lang_rows), language_id)
        lang_rows.extend(encoded)

    bank_records = tuple(banks)
    stream_records = tuple(streams)
    external_records = tuple(externals)
    tables = [
        bytes(4 + 20 * len(bank_records)),
        bytes(4 + 20 * len(stream_records)),
        bytes(4 + 24 * len(external_records)),
    ]
    header_size = 20 + len(lang_rows) + sum(map(len, tables))
    data_start = 8 + header_size
    next_offset = ((data_start + block_size - 1) // block_size) * block_size
    payloads: list[tuple[int, bytes]] = []

    def make_table(
        records: tuple[tuple[int, int, bytes | int], ...], external: bool
    ) -> bytes:
        nonlocal next_offset
        rows = bytearray(struct.pack("<I", len(records)))
        for file_id, language_id, payload in records:
            next_offset = ((next_offset + block_size - 1) // block_size) * block_size
            contents = payload if isinstance(payload, bytes) else bytes((payload,))
            offset = next_offset
            next_offset += len(contents)
            payloads.append((offset, contents))
            if external:
                rows.extend(
                    struct.pack(
                        "<6I",
                        file_id & 0xFFFFFFFF,
                        file_id >> 32,
                        block_size,
                        len(contents),
                        offset // block_size,
                        language_id,
                    )
                )
            else:
                rows.extend(
                    struct.pack(
                        "<5I",
                        file_id,
                        block_size,
                        len(contents),
                        offset // block_size,
                        language_id,
                    )
                )
        return bytes(rows)

    tables = [
        make_table(bank_records, False),
        make_table(stream_records, False),
        make_table(external_records, True),
    ]
    header = (
        b"AKPK"
        + struct.pack(
            "<6I", header_size, 1, len(lang_rows), *(len(table) for table in tables)
        )
        + bytes(lang_rows)
        + b"".join(tables)
    )
    body = bytearray(next_offset)
    body[: len(header)] = header
    for offset, contents in payloads:
        body[offset : offset + len(contents)] = contents
    return bytes(body)
