from types import SimpleNamespace

import pytest
from e3_installed import (
    _control_algorithm,
    _format_key,
    _format_pair,
    _partition_location,
    _read_block,
    _read_prefix,
    _scan,
    _status_for_hash,
    reconstruct_chunk,
)
from unreal_index import Block


def test_reconstructs_multiblock_chunk_with_nonzero_inblock_offset():
    chunk = SimpleNamespace(
        offset=2,
        length=5,
        compression_blocks=(
            Block(0, 4, 4, "none"),
            Block(4, 4, 4, "none"),
        ),
    )
    values = {0: b"abcd", 4: b"efgh"}

    output = reconstruct_chunk(chunk, 4, lambda block: values[block.offset], None)

    assert output == b"cdefg"


def test_partition_location_uses_retoc_partition_suffix(tmp_path):
    base = tmp_path / "container.ucas"
    base.write_bytes(b"")
    block = Block(6, 2, 2, "oodle")

    path, offset = _partition_location(base, block, 4)

    assert path.name == "container_s1.ucas"
    assert offset == 2


@pytest.mark.parametrize("partition_size", [0, (1 << 64) - 1])
def test_zero_and_max_partition_sizes_use_single_file(tmp_path, partition_size):
    base = tmp_path / "container.ucas"
    base.write_bytes(b"012345")

    path, offset = _partition_location(base, Block(3, 2, 2, "none"), partition_size)

    assert path == base
    assert offset == 3


def test_reports_chunk_hash_mismatch():
    import blake3

    digest = blake3.blake3(b"actual").digest()

    assert _status_for_hash(blake3.blake3(b"actual"), digest, 6, 6) == "hash_match"
    assert _status_for_hash(blake3.blake3(b"wrong!"), digest, 6, 6) == "hash_mismatch"


def test_rejects_truncated_ucas_block(tmp_path):
    base = tmp_path / "container.ucas"
    base.write_bytes(b"abc")

    with pytest.raises(EOFError):
        _read_block(base, Block(2, 2, 2, "oodle"), 0)


def test_reads_raw_iostore_header_bytes_and_rejects_short_prefix(tmp_path):
    base = tmp_path / "container.ucas"
    base.write_bytes(b"\x8c\x86payload")

    assert _read_prefix(base, Block(0, 9, 16, "oodle"), 0) == b"\x8c\x86"
    assert _format_pair(b"\x8c\x86") == (6, True)
    assert _format_pair(b"\x00\x86") is None
    with pytest.raises(EOFError):
        _read_prefix(base, Block(0, 1, 1, "oodle"), 0)


def test_mixed_decoder_ids_collapse_to_one_format_key():
    assert _format_key({(6, False), (10, True)}) == ("mixed", None)
    assert _format_key({(6, False)}) == (6, False)


@pytest.mark.parametrize(
    ("controls", "blake3_matches", "sha1_matches", "expected"),
    [
        (4, 4, 0, "blake3"),
        (4, 0, 4, "sha1"),
        (4, 0, 0, None),
    ],
)
def test_control_selects_hash_only_when_all_controls_match(
    controls, blake3_matches, sha1_matches, expected
):
    assert _control_algorithm(controls, blake3_matches, sha1_matches) == expected


def test_scan_counts_oversized_toc_without_reading_it(tmp_path, monkeypatch):
    import e3_installed

    toc_path = tmp_path / "oversized.utoc"
    toc_path.write_bytes(b"too large")
    monkeypatch.setattr(e3_installed, "MAX_INDEX_SIZE", len(b"too large") - 1)

    def fail_if_parsed(_data):
        pytest.fail("oversized TOC was read and parsed")

    monkeypatch.setattr(e3_installed, "parse_utoc", fail_if_parsed)

    _containers, totals, _reservoirs = _scan((tmp_path,))

    assert totals["oversized_toc_files"] == 1
    assert totals["parse_failures_by_exception"] == {}


def test_scan_counts_directory_index_and_chunk_path_availability(tmp_path, monkeypatch):
    import e3_installed

    toc_path = tmp_path / "container.utoc"
    toc_path.write_bytes(b"small")
    (tmp_path / "container.ucas").write_bytes(b"")
    toc = SimpleNamespace(
        signed=False,
        encrypted=False,
        directory_paths=("Audio.ogg", None, "Asset.uasset"),
        chunks=(
            SimpleNamespace(compression_blocks=()),
            SimpleNamespace(compression_blocks=()),
            SimpleNamespace(compression_blocks=()),
        ),
    )
    monkeypatch.setattr(e3_installed, "_read_toc", lambda _path: toc)

    _containers, totals, _reservoirs = _scan((tmp_path,))

    assert totals["containers_with_readable_directory_index"] == 1
    assert totals["chunks_with_path"] == 2
    assert totals["chunks_without_path"] == 1
