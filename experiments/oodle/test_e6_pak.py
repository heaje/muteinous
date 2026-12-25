import struct

import pytest
from e6_pak import (
    MAX_ENTRY_SIZE,
    EntryValidationError,
    _absolute_block_offset,
    _data_header_size,
    _entry_ranges,
    _read_ranges,
    _stored_sha1_matches,
    _validate_data_entry,
)
from unreal_index import Block, Entry, _entry_offset_for_encoded


@pytest.mark.parametrize(
    ("version", "entry_offset", "block_offset", "expected"),
    [
        (4, 1000, 72, 72),
        (5, 1000, 72, 1072),
        # V10/V11 use encoded index entries, whose decoded entry offset is absolute.
        (10, 9000, 72, 9072),
        (11, 12000, 72, 12072),
    ],
)
def test_pak_block_offsets_match_repaks_version_rules(
    version, entry_offset, block_offset, expected
):
    assert _absolute_block_offset(version, entry_offset, block_offset) == expected


def test_stored_sha1_mismatch_is_a_separate_read_control():
    import hashlib

    payload = b"stored compressed bytes"
    assert _stored_sha1_matches([payload], hashlib.sha1(payload).digest())
    assert not _stored_sha1_matches([payload], hashlib.sha1(b"wrong").digest())
    assert not _stored_sha1_matches([payload], None)


def test_encoded_v11_entry_uses_its_absolute_entry_offset_for_relative_blocks():
    bits = (1 << 23) | (1 << 31)
    encoded = struct.pack("<II", bits, 0x20000)
    offset = _entry_offset_for_encoded(encoded, 0, bits, 20, 1, False, 0, 12, 20)
    entry = Entry(
        "synthetic.wem",
        offset,
        12,
        20,
        "oodle",
        (Block(64, 12, 20, "oodle"),),
        20,
    )

    assert entry.offset == 0x20000
    assert _entry_ranges(11, entry.offset, 64, entry) == [(0x20040, 12)]


def test_read_ranges_reports_truncated_payload(tmp_path):
    data = tmp_path / "truncated.pak"
    data.write_bytes(b"short")

    with pytest.raises(EOFError):
        _read_ranges(data, [(2, 5)])


def test_data_header_block_count_is_bounded_by_available_bytes():
    fixed = 48
    fixed_prefix = bytearray(fixed)
    fixed_prefix[24:28] = struct.pack("<I", 1)
    prefix = bytes(fixed_prefix) + struct.pack("<I", 2)

    with pytest.raises(EntryValidationError, match="out_of_file_bounds"):
        _data_header_size(
            11,
            ("oodle",),
            prefix,
            expected_block_count=2,
            available_bytes=fixed + 4 + 16 + 5,
        )


def test_data_header_rejects_uncompressed_size_over_entry_limit():
    oversized = MAX_ENTRY_SIZE + 1
    index_entry = Entry(
        "oversized.wem",
        100,
        10,
        oversized,
        "oodle",
        (Block(64, 10, oversized, "oodle"),),
        oversized,
    )
    header = index_entry

    with pytest.raises(EntryValidationError, match="uncompressed_entry_size"):
        _validate_data_entry(index_entry, header, 11, 64, 1000)


def test_data_header_rejects_index_size_disagreement():
    index_entry = Entry(
        "inconsistent.wem",
        100,
        10,
        20,
        "oodle",
        (Block(64, 10, 20, "oodle"),),
        20,
    )
    header = Entry(
        "inconsistent.wem",
        100,
        9,
        20,
        "oodle",
        (Block(64, 9, 20, "oodle"),),
        20,
    )

    with pytest.raises(EntryValidationError, match="data_header_entry_mismatch"):
        _validate_data_entry(index_entry, header, 11, 64, 1000)
