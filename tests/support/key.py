"""Synthetic KEY V1 builder."""

import struct


def build_key(bifs: list[bytes], resources: list[tuple[int, int, int, bytes]]) -> bytes:
    header_size = 24
    bif_offset = header_size
    table_offset = bif_offset + len(bifs) * 12
    names_offset = table_offset + len(resources) * 14
    names = bytearray()
    bif_table = bytearray()
    for bif in bifs:
        encoded = bif + b"\0"
        bif_table.extend(
            struct.pack("<IIHH", 0, names_offset + len(names), len(encoded), 0)
        )
        names.extend(encoded)
    resource_table = bytearray()
    for bif_index, file_index, resource_type, name in resources:
        resource_table.extend(
            struct.pack(
                "<8sHI",
                name[:8].ljust(8, b"\0"),
                resource_type,
                (bif_index << 20) | file_index,
            )
        )
    return (
        b"KEY V1  "
        + struct.pack("<IIII", len(bifs), len(resources), bif_offset, table_offset)
        + bif_table
        + resource_table
        + names
    )
