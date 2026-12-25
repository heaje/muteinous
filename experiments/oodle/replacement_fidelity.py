"""Offline pak replacement fidelity experiment.

The version-8b layout follows repak (MIT OR Apache-2.0), pinned at
355b5f62f51959c7cc6dd5a51708646ef483065d: repak/src/{entry,pak,footer,data}.rs.
This module is an independent standard-library-only writer and reader check;
it does not use or execute repak.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

try:
    from compression import zstd
except ImportError:  # Python before 3.14, for importability in older test envs.
    zstd = None

sys.path.insert(0, str(Path(__file__).resolve().parent))

from unreal_index import parse_pak

MAGIC = 0x5A6F12E1
VERSION = 8
BLOCK_SIZE = 126_976
HEADER_SIZE = 53


def _ue_string(value: str) -> bytes:
    encoded = value.encode("utf-8") + b"\0"
    return struct.pack("<i", len(encoded)) + encoded


def _compress(data: bytes, method: str) -> bytes:
    if method == "none":
        return data
    if method == "zlib":
        return zlib.compress(data)
    if method == "zstd" and zstd is not None:
        return zstd.compress(data)
    raise ValueError(f"unsupported compression method: {method}")


def _decompress(data: bytes, method: str) -> bytes:
    if method == "none":
        return data
    if method == "zlib":
        return zlib.decompress(data)
    if method == "zstd" and zstd is not None:
        return zstd.decompress(data)
    raise ValueError(f"unsupported compression method: {method}")


def write_pak(files: dict[str, bytes], method: str = "none") -> bytes:
    """Write an unencrypted pak 8b with the legacy sequential index."""
    if method not in {"none", "zlib", "zstd"}:
        raise ValueError("method must be none, zlib or zstd")
    if method == "zstd" and zstd is None:
        raise RuntimeError("Python 3.14 compression.zstd is required")
    output = bytearray()
    records: list[tuple[str, int, int, int, int, bytes, list[tuple[int, int]]]] = []
    for path in sorted(files):
        raw = files[path]
        offset = len(output)
        chunks = (
            [raw[i : i + BLOCK_SIZE] for i in range(0, len(raw), BLOCK_SIZE)]
            if method != "none" and raw
            else []
        )
        encoded_blocks = [_compress(chunk, method) for chunk in chunks]
        encoded = b"".join(encoded_blocks) if chunks else raw
        comp_index = 1 if chunks else 0
        blocks: list[tuple[int, int]] = []
        header_size = HEADER_SIZE + (4 + 16 * len(encoded_blocks) if chunks else 0)
        cursor = header_size
        for block in encoded_blocks:
            blocks.append((cursor, cursor + len(block)))
            cursor += len(block)
        output.extend(struct.pack("<QQQI", 0, len(encoded), len(raw), comp_index))
        output.extend(hashlib.sha1(encoded).digest())
        if chunks:
            output.extend(struct.pack("<I", len(blocks)))
        for start, end in blocks:
            output.extend(struct.pack("<QQ", start, end))
        output.extend(b"\0")
        output.extend(struct.pack("<I", BLOCK_SIZE if chunks else 0))
        output.extend(encoded)
        records.append(
            (
                path,
                offset,
                len(encoded),
                len(raw),
                comp_index,
                hashlib.sha1(encoded).digest(),
                blocks,
            )
        )

    index_offset = len(output)
    index = bytearray(_ue_string("../mount/point/root/"))
    index.extend(struct.pack("<I", len(records)))
    for path, offset, compressed, uncompressed, comp_index, digest, blocks in records:
        index.extend(_ue_string(path))
        index.extend(struct.pack("<QQQI", offset, compressed, uncompressed, comp_index))
        index.extend(digest)
        if comp_index:
            index.extend(struct.pack("<I", len(blocks)))
            for start, end in blocks:
                index.extend(struct.pack("<QQ", start, end))
        index.extend(b"\0")
        index.extend(struct.pack("<I", BLOCK_SIZE if comp_index else 0))
    output.extend(index)
    index_hash = hashlib.sha1(index).digest()
    output.extend(bytes(16))
    output.extend(b"\0")
    output.extend(struct.pack("<IIQQ", MAGIC, VERSION, index_offset, len(index)))
    output.extend(index_hash)
    methods = (
        ("", "", "", "", "")
        if method == "none"
        else (
            ("Zstd", "Gzip", "Oodle", "", "")
            if method == "zstd"
            else ("Zlib", "Gzip", "Oodle", "", "")
        )
    )
    for name in methods:
        output.extend(name.encode("ascii")[:32].ljust(32, b"\0"))
    return bytes(output)


def read_pak(data: bytes) -> dict[str, bytes]:
    """Read this writer's stored/zlib/zstd pak entries through unreal_index."""
    parsed = parse_pak(data)
    if parsed.version != 8 or parsed.encrypted:
        raise ValueError("expected unencrypted pak version 8")
    output: dict[str, bytes] = {}
    for entry in parsed.entries:
        offset = entry.offset
        if offset + HEADER_SIZE > len(data):
            raise ValueError(f"invalid entry header for {entry.path}")
        if entry.method == "none":
            stored = data[
                offset + HEADER_SIZE : offset + HEADER_SIZE + entry.compressed_size
            ]
        else:
            stored = b"".join(
                data[
                    offset + block.offset : offset
                    + block.offset
                    + block.compressed_size
                ]
                for block in entry.blocks
            )
        digest = data[offset + 28 : offset + 48]
        if hashlib.sha1(stored).digest() != digest:
            raise ValueError(f"stored-byte SHA-1 mismatch for {entry.path}")
        if entry.method == "none":
            decoded = stored
        else:
            chunks = []
            for block in entry.blocks:
                start = entry.offset + block.offset
                block_data = data[start : start + block.compressed_size]
                chunks.append(_decompress(block_data, entry.method))
            decoded = b"".join(chunks)
        if len(decoded) != entry.uncompressed_size:
            raise ValueError(f"uncompressed size mismatch for {entry.path}")
        output[entry.path] = decoded
    return output


def _fixture_files(root: Path) -> dict[str, bytes]:
    base = root / "repak" / "tests" / "pack" / "root"
    return {
        path.relative_to(base).as_posix(): path.read_bytes()
        for path in sorted(base.rglob("*"))
        if path.is_file()
    }


def _entry_bytes(pack: bytes) -> dict[str, bytes]:
    # Repak's compressed fixture uses zlib blocks. This independent check
    # extracts each block using the metadata parsed by our own index reader.
    parsed = parse_pak(pack)
    result = {}
    for entry in parsed.entries:
        if entry.method == "none":
            data = pack[
                entry.offset + HEADER_SIZE : entry.offset
                + HEADER_SIZE
                + entry.compressed_size
            ]
        else:
            data = b"".join(
                zlib.decompress(
                    pack[
                        entry.offset + block.offset : entry.offset
                        + block.offset
                        + block.compressed_size
                    ]
                )
                for block in entry.blocks
            )
        result[entry.path] = data
    return result


def run_e5(fixture_root: Path) -> dict:
    files = _fixture_files(fixture_root)
    original = fixture_root / "repak" / "tests" / "packs" / "pack_v8b.pak"
    compressed = fixture_root / "repak" / "tests" / "packs" / "pack_v8b_compress.pak"
    rebuilt = write_pak(files)
    target = original.read_bytes()
    differing = [
        {
            "offset": index,
            "expected": f"{target[index]:02x}",
            "actual": f"{rebuilt[index]:02x}",
        }
        for index in range(min(len(target), len(rebuilt)))
        if target[index] != rebuilt[index]
    ]
    compressed_contents = _entry_bytes(compressed.read_bytes())
    if compressed_contents != files:
        raise AssertionError(
            "repak compressed fixture entries differ from source files"
        )
    replacement_files = dict(files)
    replacement_files["e5/multi-block.bin"] = bytes(range(251)) * 1800
    replacements = {}
    for method in ("none", "zlib", "zstd"):
        roundtrip = read_pak(write_pak(replacement_files, method))
        if roundtrip != replacement_files:
            raise AssertionError(f"{method} replacement did not round-trip")
        replacements[method] = {
            "entries": len(roundtrip),
            "byte_equal": True,
            "stored_sha1_valid": True,
        }
    return {
        "experiment": "E5",
        "scope": "offline synthetic repak fixtures; no engine or loader",
        "fixture_files": len(files),
        "source_pack_byte_length": len(target),
        "rebuilt_pack_byte_length": len(rebuilt),
        "stored_pack_byte_equal": target == rebuilt,
        "stored_pack_differing_offsets": differing[:100],
        "stored_pack_differing_offset_count": len(differing)
        + abs(len(target) - len(rebuilt)),
        "compressed_fixture_entries_equal_originals": True,
        "replacement_roundtrips": replacements,
        "multi_block_entry": next(
            (
                path
                for path, data in replacement_files.items()
                if len(data) > BLOCK_SIZE
            ),
            None,
        ),
        "verified_by": (
            "our writer, unreal_index parser and standard-library decompression"
        ),
        "not_verified_by": ["repak", "Unreal Engine", "a loader"],
        "iostore_rewriting_attempted": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fixtures",
        type=Path,
        default=Path.home() / "AppData/Local/Temp/opencode/oodle65/repak-packs",
    )
    parser.add_argument(
        "--output", type=Path, default=Path(__file__).parent / "results/e5.json"
    )
    args = parser.parse_args()
    result = run_e5(args.fixtures)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
