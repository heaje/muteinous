"""Synthetic BIFF V1 archive builder."""

import struct


def build_bif(entries: list[tuple[int, bytes, int]]) -> bytes:
    table_offset = 20
    data_offset = table_offset + 16 * len(entries)
    table = bytearray()
    payload = bytearray()
    for index, data, resource_type in entries:
        table.extend(
            struct.pack(
                "<IIIHH", index, data_offset + len(payload), len(data), resource_type, 0
            )
        )
        payload.extend(data)
    return (
        b"BIFFV1  "
        + struct.pack("<III", len(entries), 0, table_offset)
        + table
        + payload
    )
