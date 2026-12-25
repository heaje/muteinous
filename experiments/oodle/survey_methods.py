"""Aggregate-only, read-only survey of Unreal archive indexes."""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from unreal_index import ArchiveError, Entry, Pak, parse_file  # noqa: E402

METHODS = ("none", "zlib", "gzip", "zstd", "lz4", "oodle", "other")
AUDIO = {".wem", ".bnk", ".ogg", ".wav", ".mp3", ".fsb", ".bank", ".awb", ".acb"}
PACKAGE = {".uasset", ".ubulk", ".uexp"}


def _roots() -> tuple[Path, ...]:
    from muteinous.plugins.video_games.discovery.service import discover_installations

    result = discover_installations()
    return tuple(
        dict.fromkeys(
            c.path for c in result.candidates if c.availability == "available"
        )
    )


def _method(name: str) -> str:
    value = name.lower()
    if value in METHODS:
        return value
    return "other"


def survey(roots: tuple[Path, ...]) -> dict:
    installs = collections.Counter()
    versions = {"pak": collections.Counter(), "utoc": collections.Counter()}
    encrypted = collections.Counter()
    reasons = collections.Counter()
    footer_versions = collections.Counter()
    footer_offsets = collections.Counter()
    other_method_names: set[str] = set()
    by_container_kind = {
        "pak": collections.Counter(),
        "iostore": collections.Counter(),
    }
    iostore_path_chunks = collections.Counter()
    methods = {
        name: {
            "installs": set(),
            "entries": 0,
            "chunks": 0,
            "blocks": 0,
            "uncompressed_bytes": 0,
            "audio_entries": 0,
            "package_entries": 0,
        }
        for name in METHODS
    }

    def add_entry(root_index: int, item: Entry | object, is_chunk: bool) -> None:
        container_kind = "iostore" if is_chunk else "pak"
        path = item.path if isinstance(item, Entry) else ""
        suffix = Path(path).suffix.lower()
        kind = "chunks" if is_chunk else "entries"
        if is_chunk:
            iostore_path_chunks["with_path" if path else "without_path"] += 1
        if isinstance(item, Entry):
            blocks = item.blocks
            methods_for_item = [block.method for block in blocks]
            if not methods_for_item:
                methods_for_item = [item.method]
        else:
            blocks = item.compression_blocks
            methods_for_item = [block.method for block in blocks] or ["none"]
        method_names = [_method(name) for name in methods_for_item]
        method = next((name for name in method_names if name != "none"), "none")
        row = methods[method]
        row["installs"].add(root_index)
        row[kind] += 1
        for block in blocks:
            block_method = _method(block.method)
            block_row = methods[block_method]
            block_row["installs"].add(root_index)
            block_row["blocks"] += 1
            block_row["uncompressed_bytes"] += block.uncompressed_size
        if suffix in AUDIO:
            row["audio_entries"] += 1
            by_container_kind[container_kind]["audio_entries"] += 1
        if suffix in PACKAGE:
            row["package_entries"] += 1
            by_container_kind[container_kind]["package_entries"] += 1

    for root_index, root in enumerate(roots):
        found_kind: set[str] = set()
        try:
            paths = root.rglob("*")
            for path in paths:
                try:
                    if not path.is_file() or path.suffix.lower() not in {
                        ".pak",
                        ".utoc",
                    }:
                        continue
                    archive = parse_file(path)
                except ArchiveError as exc:
                    if exc.footer_evidence:
                        reasons["pak_magic_present_not_parsed"] += 1
                        for version, offset in exc.footer_evidence:
                            footer_versions[str(version)] += 1
                            footer_offsets[str(offset)] += 1
                    else:
                        reasons[str(exc)] += 1
                    continue
                except OSError:
                    reasons["io_error"] += 1
                    continue
                if isinstance(archive, Pak):
                    found_kind.add("pak")
                    versions["pak"][str(archive.version)] += 1
                    other_method_names.update(
                        name for name in archive.methods if _method(name) == "other"
                    )
                    if archive.encrypted_index:
                        encrypted["pak_index"] += 1
                    if archive.encrypted:
                        encrypted["pak_entries"] += 1
                    for entry in archive.entries:
                        add_entry(root_index, entry, False)
                else:
                    found_kind.add("utoc")
                    versions["utoc"][str(archive.version)] += 1
                    other_method_names.update(
                        name for name in archive.methods if _method(name) == "other"
                    )
                    if archive.encrypted:
                        encrypted["utoc_container"] += 1
                    for i, chunk in enumerate(archive.chunks):
                        path_name = (
                            archive.directory_paths[i] or ""
                            if i < len(archive.directory_paths)
                            else ""
                        )
                        add_entry(
                            root_index,
                            Entry(
                                path_name,
                                chunk.offset,
                                sum(
                                    b.compressed_size for b in chunk.compression_blocks
                                ),
                                chunk.length,
                                "none",
                                chunk.compression_blocks,
                                archive.compression_block_size,
                            ),
                            True,
                        )
        except OSError:
            reasons["io_error"] += 1
        for kind in found_kind:
            installs[kind] += 1

    return {
        "install_count": len(roots),
        "installs_with_archive_kind": dict(installs),
        "container_counts_by_version": {
            kind: dict(sorted(counts.items())) for kind, counts in versions.items()
        },
        "encrypted_counts": dict(sorted(encrypted.items())),
        "unparsed_pak_footer_versions": dict(sorted(footer_versions.items())),
        "unparsed_pak_footer_magic_offsets": dict(sorted(footer_offsets.items())),
        "other_method_names": sorted(other_method_names),
        "counts_by_container_kind": {
            kind: {
                "audio_entries": counts["audio_entries"],
                "package_entries": counts["package_entries"],
            }
            for kind, counts in by_container_kind.items()
        },
        "iostore_chunks_with_path": iostore_path_chunks["with_path"],
        "iostore_chunks_without_path": iostore_path_chunks["without_path"],
        "methods": {
            name: {
                **{key: value for key, value in row.items() if key != "installs"},
                "installs": len(row["installs"]),
            }
            for name, row in methods.items()
        },
        "parse_failures_by_reason": dict(sorted(reasons.items())),
    }


def crosscheck_repak(directory: Path) -> dict[str, object]:
    expected_files = {
        "test.txt",
        "test.png",
        "zeros.bin",
        "directory/nested.txt",
    }
    good = 0
    checked = 0
    parse_failures: collections.Counter[str] = collections.Counter()
    file_mismatches = 0
    method_mismatches = 0
    method_mismatch_kinds: collections.Counter[str] = collections.Counter()
    invalid_footer_offsets: collections.Counter[str] = collections.Counter()
    for path in directory.rglob("pack_v*.pak"):
        if "encrypt" in path.stem:
            continue
        try:
            archive = parse_file(path)
        except (ArchiveError, OSError) as exc:
            reason = str(exc) if isinstance(exc, ArchiveError) else "io_error"
            if isinstance(exc, ArchiveError) and reason == "invalid_footer":
                try:
                    data = path.read_bytes()
                    detected = {
                        str(int.from_bytes(data[pos + 4 : pos + 8], "little"))
                        for pos in range(max(0, len(data) - 256), len(data) - 7)
                        if data[pos : pos + 4] == b"\xe1\x12oZ"
                    }
                    reason = "footer_versions:" + ",".join(sorted(detected))
                    for pos in range(max(0, len(data) - 256), len(data) - 7):
                        if data[pos : pos + 4] == b"\xe1\x12oZ":
                            invalid_footer_offsets[str(pos - len(data))] += 1
                except OSError:
                    reason = "io_error"
            parse_failures[reason] += 1
            continue
        if not isinstance(archive, Pak) or archive.encrypted_index:
            continue
        checked += 1
        actual_files = {entry.path for entry in archive.entries}
        actual_methods = {entry.method for entry in archive.entries}
        if "_compress" in path.stem:
            methods_match = actual_methods - {"none"} == {"zlib"}
        else:
            methods_match = actual_methods == {"none"}
        if actual_files != expected_files:
            file_mismatches += 1
        if not methods_match:
            method_mismatches += 1
            method_mismatch_kinds[",".join(sorted(actual_methods))] += 1
        if actual_files == expected_files and methods_match:
            good += 1
    return {
        "checked_unencrypted": checked,
        "exact_files_and_methods": good,
        "file_mismatches": file_mismatches,
        "method_mismatches": method_mismatches,
        "method_mismatch_kinds": dict(method_mismatch_kinds),
        "invalid_footer_magic_offsets": dict(invalid_footer_offsets),
        "parse_failures": dict(parse_failures),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repak-crosscheck", type=Path)
    args = parser.parse_args()
    if args.repak_crosscheck:
        print(json.dumps(crosscheck_repak(args.repak_crosscheck), sort_keys=True))
        return
    result = survey(_roots())
    destination = HERE / "results" / "e1.json"
    destination.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
