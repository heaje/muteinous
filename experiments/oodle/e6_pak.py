"""Aggregate-only sampling of Oodle entries in installed PAK archives."""

from __future__ import annotations

import collections
import hashlib
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from e3_installed import DECODERS, DecoderRunner  # noqa: E402
from survey_methods import AUDIO, _roots  # noqa: E402
from unreal_index import ArchiveError, Entry, Pak, Reader, _read_entry, parse_file  # noqa: E402

SEED = 0xE665
MAX_ENTRY_SIZE = 64 * 1024**2
MAX_DECOMPRESSED_BYTES = 10_000_000_000


class EntryValidationError(ArchiveError):
    """The index and copied data header disagree or exceed safe bounds."""


def _data_header_size(
    version: int,
    methods: tuple[str, ...],
    prefix: bytes,
    expected_block_count: int,
    available_bytes: int,
) -> int:
    compression_width = 1 if version == 8 and len(methods) == 4 else 4
    fixed = 24 + compression_width + (8 if version == 1 else 0) + 20
    if len(prefix) < fixed:
        raise EOFError
    compression = int.from_bytes(prefix[24 : 24 + compression_width], "little")
    size = fixed
    if version >= 3 and compression:
        if len(prefix) < fixed + 4:
            raise EOFError
        block_count = int.from_bytes(prefix[fixed : fixed + 4], "little")
        if block_count != expected_block_count:
            raise EntryValidationError("data_header_block_count_mismatch")
        if block_count > max(0, (available_bytes - fixed - 9) // 16):
            raise EntryValidationError("data_header_blocks_out_of_file_bounds")
        size += 4 + block_count * 16
    if version >= 3:
        size += 5
    if size > available_bytes:
        raise EntryValidationError("data_header_out_of_file_bounds")
    return size


def _read_data_header(stream, entry: Entry, version: int, methods: tuple[str, ...]):
    stream.seek(0, 2)
    file_size = stream.tell()
    if entry.offset < 0 or entry.offset > file_size:
        raise EntryValidationError("entry_header_out_of_file_bounds")
    stream.seek(entry.offset)
    compression_width = 1 if version == 8 and len(methods) == 4 else 4
    fixed = 24 + compression_width + (8 if version == 1 else 0) + 20
    prefix = stream.read(fixed)
    if len(prefix) < fixed:
        raise EOFError
    compression = int.from_bytes(prefix[24 : 24 + compression_width], "little")
    expected_block_count = len(entry.blocks)
    if version >= 3 and compression:
        prefix += stream.read(4)
        if len(prefix) < fixed + 4:
            raise EOFError
    total = _data_header_size(
        version,
        methods,
        prefix,
        expected_block_count,
        file_size - entry.offset,
    )
    if len(prefix) < total:
        prefix += stream.read(total - len(prefix))
    if len(prefix) != total:
        raise EOFError
    header = _read_entry(Reader(prefix), version, list(methods), entry.path)
    return header, total


def _validate_data_entry(
    index_entry: Entry,
    header: Entry,
    version: int,
    header_size: int,
    file_size: int,
) -> list[tuple[int, int]]:
    if (
        header.compressed_size != index_entry.compressed_size
        or header.uncompressed_size != index_entry.uncompressed_size
        or header.method != index_entry.method
        or header.encrypted != index_entry.encrypted
        or (
            index_entry.sha1 is not None
            and header.sha1 is not None
            and header.sha1 != index_entry.sha1
        )
    ):
        raise EntryValidationError("data_header_entry_mismatch")
    if header.encrypted:
        raise EntryValidationError("encrypted_data_header")
    if header.uncompressed_size <= 0 or header.uncompressed_size > MAX_ENTRY_SIZE:
        raise EntryValidationError("uncompressed_entry_size_out_of_bounds")

    if len(header.blocks) != len(index_entry.blocks):
        raise EntryValidationError("data_header_block_count_mismatch")
    for index_block, header_block in zip(
        index_entry.blocks, header.blocks, strict=True
    ):
        if (
            header_block.compressed_size != index_block.compressed_size
            or header_block.uncompressed_size != index_block.uncompressed_size
        ):
            raise EntryValidationError("data_header_block_size_mismatch")

    payload_start = index_entry.offset + header_size
    payload_end = payload_start + header.compressed_size
    if (
        header.compressed_size <= 0
        or header.compressed_size > MAX_ENTRY_SIZE
        or payload_start < 0
        or payload_end > file_size
    ):
        raise EntryValidationError("compressed_entry_size_out_of_bounds")

    if header.blocks:
        if header.compression_block_size <= 0:
            raise EntryValidationError("invalid_compression_block_size")
        if (
            sum(block.compressed_size for block in header.blocks)
            != header.compressed_size
        ):
            raise EntryValidationError("compressed_block_sum_mismatch")
        if (
            sum(block.uncompressed_size for block in header.blocks)
            != header.uncompressed_size
        ):
            raise EntryValidationError("uncompressed_block_sum_mismatch")
        ranges = []
        for block in header.blocks:
            if (
                block.compressed_size <= 0
                or block.compressed_size > MAX_ENTRY_SIZE
                or block.uncompressed_size <= 0
                or block.uncompressed_size > header.compression_block_size
                or block.uncompressed_size > MAX_ENTRY_SIZE
            ):
                raise EntryValidationError("block_size_out_of_bounds")
            offset = _absolute_block_offset(version, index_entry.offset, block.offset)
            end = offset + block.compressed_size
            if (
                offset < 0
                or end > file_size
                or offset < payload_start
                or end > payload_end
            ):
                raise EntryValidationError("compressed_block_out_of_file_bounds")
            ranges.append((offset, block.compressed_size))
        return ranges

    if header.method != "none":
        raise EntryValidationError("compressed_entry_missing_blocks")
    return [(payload_start, header.compressed_size)]


def _absolute_block_offset(version: int, entry_offset: int, block_start: int) -> int:
    """Match repak: v5+ block offsets are entry-relative; earlier are absolute."""
    return entry_offset + block_start if version >= 5 else block_start


def _signature(suffix: str, data: bytes) -> str:
    if suffix in {".wem", ".wav"}:
        return (
            "match"
            if data.startswith(b"RIFF")
            or (suffix == ".wem" and data.startswith(b"RIFX"))
            else "mismatch"
        )
    if suffix == ".bnk":
        return "match" if data.startswith(b"BKHD") else "mismatch"
    if suffix == ".ogg":
        return "match" if data.startswith(b"OggS") else "mismatch"
    if suffix == ".mp3":
        valid = data.startswith(b"ID3") or (
            len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0
        )
        return "match" if valid else "mismatch"
    if suffix == ".fsb":
        return "match" if data.startswith((b"FSB4", b"FSB5")) else "mismatch"
    if suffix == ".awb":
        return "match" if data.startswith(b"AFS2") else "mismatch"
    if suffix == ".acb":
        return "match" if data.startswith(b"@UTF") else "mismatch"
    return "unsupported"


def _read_ranges(path: Path, ranges: list[tuple[int, int]]) -> list[bytes]:
    result = []
    with path.open("rb") as stream:
        for offset, size in ranges:
            if offset < 0 or size < 0:
                raise EOFError
            stream.seek(offset)
            data = stream.read(size)
            if len(data) != size:
                raise EOFError
            result.append(data)
    return result


def _stored_sha1_matches(payloads: list[bytes], expected: bytes | None) -> bool:
    return (
        expected is not None and hashlib.sha1(b"".join(payloads)).digest() == expected
    )


def _entry_ranges(version: int, entry_offset: int, header_size: int, header: Entry):
    if not header.blocks:
        return [(entry_offset + header_size, header.compressed_size)]
    return [
        (
            _absolute_block_offset(version, entry_offset, block.offset),
            block.compressed_size,
        )
        for block in header.blocks
    ]


def _decode_entry(runner: DecoderRunner, payloads: list[bytes], header: Entry):
    expected_sizes = (
        [block.uncompressed_size for block in header.blocks]
        if header.blocks
        else [header.uncompressed_size]
    )
    results = {}
    for decoder in DECODERS:
        pieces = []
        status = "output"
        for payload, expected in zip(payloads, expected_sizes, strict=True):
            state, output = runner.decode(decoder, payload, expected)
            if state != "output" or output is None:
                status = state
                break
            pieces.append(output)
        results[decoder] = (status, b"".join(pieces) if status == "output" else None)
    return results


def _run():
    candidates = []
    parse_failures = collections.Counter()
    encrypted_indexes = collections.Counter()
    encrypted_entries = collections.Counter()
    audio_controls = collections.defaultdict(collections.Counter)
    roots = _roots()
    for install, root in enumerate(roots):
        for path in root.rglob("*.pak"):
            try:
                archive = parse_file(path)
            except (ArchiveError, OSError) as exc:
                parse_failures[type(exc).__name__] += 1
                continue
            if not isinstance(archive, Pak):
                continue
            version = str(archive.version)
            if archive.encrypted_index:
                encrypted_indexes[version] += 1
                continue
            with path.open("rb") as stream:
                for entry in archive.entries:
                    if entry.encrypted:
                        encrypted_entries[version] += 1
                        continue
                    suffix = Path(entry.path).suffix.lower()
                    if suffix in AUDIO and entry.method == "none":
                        try:
                            header, header_size = _read_data_header(
                                stream, entry, archive.version, archive.methods
                            )
                            if header.encrypted:
                                encrypted_entries[version] += 1
                                continue
                            signature_bytes = _read_ranges(
                                path,
                                [
                                    (
                                        entry.offset + header_size,
                                        min(16, header.compressed_size),
                                    )
                                ],
                            )[0]
                            audio_controls[suffix][
                                _signature(suffix, signature_bytes)
                            ] += 1
                        except OSError, EOFError, ArchiveError:
                            audio_controls[suffix]["read_failure"] += 1
                    if entry.method == "oodle":
                        candidates.append(
                            (install, path, archive, entry, suffix in AUDIO, suffix)
                        )

    too_large = []
    eligible = []
    for candidate in candidates:
        if candidate[3].uncompressed_size > MAX_ENTRY_SIZE:
            too_large.append(candidate)
        else:
            eligible.append(candidate)
    rng = random.Random(SEED)
    audio = [item for item in eligible if item[4]]
    other = [item for item in eligible if not item[4]]
    rng.shuffle(audio)
    rng.shuffle(other)
    candidate_bytes = sum(item[3].uncompressed_size for item in eligible)
    ordered = audio + other
    if candidate_bytes <= MAX_DECOMPRESSED_BYTES:
        selected = ordered
    else:
        selected = []
        spent = 0
        for candidate in ordered:
            size = candidate[3].uncompressed_size
            if spent + size <= MAX_DECOMPRESSED_BYTES:
                selected.append(candidate)
                spent += size
    selected_ids = {id(item[3]) for item in selected}
    skipped_cap = sum(id(item[3]) not in selected_ids for item in eligible)

    runner = DecoderRunner()
    outcomes = {name: collections.Counter() for name in DECODERS}
    suffix_outcomes = {
        name: collections.defaultdict(collections.Counter) for name in DECODERS
    }
    signature_outcomes = {
        name: collections.defaultdict(collections.Counter) for name in DECODERS
    }
    read_failures = collections.Counter()
    validation_failures = collections.Counter()
    sha1_mismatches = collections.Counter()
    sha1_matches = collections.Counter()
    identical = collections.Counter()
    census = collections.Counter()
    census_by_install = collections.Counter()
    census_unreadable = collections.Counter()
    decoded_bytes = collections.Counter()
    try:
        for install, path, archive, entry, is_audio, suffix in selected:
            version = str(archive.version)
            try:
                with path.open("rb") as stream:
                    header, header_size = _read_data_header(
                        stream, entry, archive.version, archive.methods
                    )
                    stream.seek(0, 2)
                    file_size = stream.tell()
                ranges = _validate_data_entry(
                    entry, header, archive.version, header_size, file_size
                )
                payloads = _read_ranges(path, ranges)
            except EntryValidationError:
                validation_failures[version] += 1
                continue
            except OSError, EOFError, ArchiveError:
                read_failures[version] += 1
                continue
            for payload in payloads:
                if len(payload) < 2:
                    census_unreadable[version] += 1
                    continue
                if payload[0] & 0x0F != 0x0C:
                    census["invalid_header"] += 1
                    continue
                decoder_id, checksum = payload[1] & 0x7F, bool(payload[1] & 0x80)
                census[(decoder_id, checksum)] += 1
                census_by_install[(install, decoder_id, checksum)] += 1
            if not _stored_sha1_matches(payloads, header.sha1):
                sha1_mismatches[version] += 1
                continue
            sha1_matches[version] += 1
            decoded = _decode_entry(runner, payloads, header)
            digests = []
            complete = True
            for decoder, (status, output) in decoded.items():
                if status != "output" or output is None:
                    outcomes[decoder][status] += 1
                    suffix_outcomes[decoder][suffix][status] += 1
                    complete = False
                    continue
                status = (
                    "length_match"
                    if len(output) == header.uncompressed_size
                    else "length_mismatch"
                )
                outcomes[decoder][status] += 1
                if is_audio:
                    suffix_outcomes[decoder][suffix][status] += 1
                decoded_bytes[decoder] += len(output)
                digests.append(hashlib.sha256(output).digest())
                if is_audio:
                    signature_outcomes[decoder][suffix][
                        _signature(suffix, output[:16])
                    ] += 1
            identical["byte_identical"] += int(complete and len(set(digests)) == 1)
            identical["byte_different_or_missing"] += int(
                not complete or len(set(digests)) != 1
            )
    finally:
        runner.close()

    return {
        "containers": {
            "install_count": len(roots),
            "encrypted_indexes_by_pak_version": dict(sorted(encrypted_indexes.items())),
            "encrypted_entries_by_pak_version": dict(sorted(encrypted_entries.items())),
            "parse_failures_by_exception": dict(sorted(parse_failures.items())),
            "oodle_entries": len(candidates),
        },
        "sampling": {
            "seed": SEED,
            "global_decompressed_byte_cap": MAX_DECOMPRESSED_BYTES,
            "max_entry_bytes": MAX_ENTRY_SIZE,
            "candidate_uncompressed_bytes": candidate_bytes,
            "sampled_entries": len(selected),
            "skipped_over_size": len(too_large),
            "skipped_by_cap": skipped_cap,
        },
        "read_control": {
            "sha1_matches_by_pak_version": dict(sorted(sha1_matches.items())),
            "sha1_mismatches_by_pak_version": dict(sorted(sha1_mismatches.items())),
            "read_failures_by_pak_version": dict(sorted(read_failures.items())),
            "validation_failures_by_pak_version": dict(
                sorted(validation_failures.items())
            ),
        },
        "decoders": {
            name: {
                "outcomes": dict(sorted(outcomes[name].items())),
                "outcomes_by_audio_suffix": {
                    suffix: dict(sorted(counts.items()))
                    for suffix, counts in sorted(suffix_outcomes[name].items())
                },
                "audio_signatures_by_suffix": {
                    suffix: dict(sorted(counts.items()))
                    for suffix, counts in sorted(signature_outcomes[name].items())
                },
                "decoded_bytes": decoded_bytes[name],
            }
            for name in DECODERS
        },
        "uncompressed_audio_signature_controls": {
            suffix: dict(sorted(counts.items()))
            for suffix, counts in sorted(audio_controls.items())
        },
        "decoder_header_census": {
            "rows": [
                {
                    "decoder_id": decoder_id,
                    "checksum": checksum,
                    "blocks": count,
                    "install_count": len(
                        {
                            install
                            for install, decoder, check in census_by_install
                            if decoder == decoder_id and check == checksum
                        }
                    ),
                }
                for (decoder_id, checksum), count in sorted(
                    (key, value)
                    for key, value in census.items()
                    if isinstance(key, tuple)
                )
            ],
            "invalid_headers": census["invalid_header"],
            "unreadable_by_pak_version": dict(sorted(census_unreadable.items())),
        },
        "output_identity": dict(sorted(identical.items())),
    }


def main():
    try:
        result = _run()
    except Exception as exc:
        result = {"status": "blocked", "failure_type": type(exc).__name__}
    (HERE / "results" / "e6.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
