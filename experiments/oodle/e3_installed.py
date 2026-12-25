"""Aggregate-only IoStore Oodle sampling against installed-container hashes."""

from __future__ import annotations

import collections
import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import blake3  # noqa: E402
from e2_public import Client, working_set  # noqa: E402
from survey_methods import AUDIO, _roots  # noqa: E402
from unreal_index import MAX_INDEX_SIZE, Block, Chunk, Utoc, parse_utoc  # noqa: E402

SEED = 0xE365
DECODERS = ("pyooz", "oozextract", "lztans")
MAX_CHUNK_SIZE = 64 * 1024**2
MAX_DECOMPRESSED_BYTES = 10_000_000_000
MAX_CENSUS_BLOCKS = 200_000
PER_CONTAINER_SAMPLE = 100
TIMEOUT_SECONDS = 30
PARTITION_SENTINEL = (1 << 64) - 1


@dataclass(frozen=True)
class Container:
    install: int
    toc_path: Path
    ucas_path: Path
    toc: Utoc


@dataclass(frozen=True)
class Selection:
    container: Container
    chunk_index: int
    chunk: Chunk
    kind: str
    audio_suffix: str | None = None
    control: bool = False


class OversizedTocError(ValueError):
    """A TOC exceeds the parser's documented in-memory index limit."""


@dataclass
class ChunkState:
    selection: Selection
    blake3_hashes: dict[str, object] = field(default_factory=dict)
    sha1_hashes: dict[str, object] = field(default_factory=dict)
    output_hashes: dict[str, object] = field(default_factory=dict)
    lengths: dict[str, int] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)
    pieces: dict[str, int] = field(default_factory=dict)
    format_pairs: set[tuple[int, bool]] = field(default_factory=set)


def _partition_location(
    base: Path, block: Block, partition_size: int
) -> tuple[Path, int]:
    if partition_size in (0, PARTITION_SENTINEL):
        return base, block.offset
    index = block.offset // partition_size
    position = block.offset % partition_size
    path = base if index == 0 else base.with_name(f"{base.stem}_s{index}{base.suffix}")
    return path, position


def _read_block(base: Path, block: Block, partition_size: int) -> bytes:
    path, position = _partition_location(base, block, partition_size)
    size = path.stat().st_size
    if position < 0 or block.compressed_size < 0:
        raise EOFError
    if position + block.compressed_size > size:
        raise EOFError
    with path.open("rb") as stream:
        stream.seek(position)
        data = stream.read(block.compressed_size)
    if len(data) != block.compressed_size:
        raise EOFError
    return data


def _read_prefix(base: Path, block: Block, partition_size: int) -> bytes:
    path, position = _partition_location(base, block, partition_size)
    if block.compressed_size < 2 or position + 2 > path.stat().st_size:
        raise EOFError
    with path.open("rb") as stream:
        stream.seek(position)
        data = stream.read(2)
    if len(data) != 2:
        raise EOFError
    return data


def _decode_payload(method: str, payload: bytes, expected: int, decode) -> bytes:
    if method == "none":
        output = payload
    elif method == "oodle":
        output = decode(payload, expected)
    else:
        raise NotImplementedError
    if len(output) != expected:
        raise ValueError("decoded_size_mismatch")
    return output


def reconstruct_chunk(
    chunk: Chunk,
    block_size: int,
    read_block,
    decode,
) -> bytes:
    """Small injectable reconstruction primitive used by synthetic tests."""
    if block_size <= 0:
        raise ValueError("invalid_block_size")
    start = chunk.offset % block_size
    output = bytearray()
    for index, block in enumerate(chunk.compression_blocks):
        raw = read_block(block)
        block_data = _decode_payload(block.method, raw, block.uncompressed_size, decode)
        left = start if index == 0 else 0
        needed = chunk.length - len(output)
        output.extend(block_data[left : left + needed])
        if len(output) == chunk.length:
            break
    if len(output) != chunk.length:
        raise EOFError
    return bytes(output)


def _format_name(decoder_id: int) -> str:
    return {
        5: "LZNA",
        6: "Kraken",
        10: "Mermaid/Selkie",
        11: "BitKnit",
        12: "Leviathan",
    }.get(decoder_id, f"other:{decoder_id}")


def _is_audio(path: str | None) -> bool:
    return bool(path and Path(path).suffix.lower() in AUDIO)


def _audio_suffix(path: str | None) -> str | None:
    suffix = Path(path).suffix.lower() if path else ""
    return suffix if suffix in AUDIO else None


def _counter_row() -> collections.Counter[str]:
    return collections.Counter()


def _read_toc(toc_path: Path) -> Utoc:
    size = toc_path.stat().st_size
    if size > MAX_INDEX_SIZE:
        raise OversizedTocError
    return parse_utoc(toc_path.read_bytes())


def _category(status: str) -> str:
    return {
        "match": "ok",
        "hash_match": "ok",
        "decoder_error": "error",
        "decoder_panic": "panic",
        "decoder_crash": "crash",
        "timeout": "timeout",
        "unreadable_truncated": "unreadable",
        "unsupported_method": "unsupported",
        "skipped": "skipped",
        "unverifiable": "unverifiable",
    }.get(status, "mismatch")


class DecoderRunner:
    def __init__(self):
        self.clients: dict[str, Client | None] = {name: None for name in DECODERS}
        self.seconds = collections.Counter()
        self.decoded_bytes = collections.Counter()
        self.peak_memory = collections.Counter()
        self.crash_codes = {name: collections.Counter() for name in DECODERS}

    def _client(self, name: str) -> Client:
        client = self.clients[name]
        if client is None:
            client = Client(name, timeout=TIMEOUT_SECONDS)
            self.clients[name] = client
        return client

    def decode(self, name: str, payload: bytes, expected_size: int):
        try:
            client = self._client(name)
        except Exception:
            return "decoder_crash", None
        began = time.perf_counter()
        result = client.decode(payload, expected_size)
        elapsed = time.perf_counter() - began
        self.seconds[name] += elapsed
        self.peak_memory[name] = max(
            self.peak_memory[name], working_set(client.hello["pid"]) or 0
        )
        status = result.get("status")
        if status == "output":
            output = result.get("output", b"")
            if len(output) != expected_size:
                return "decoder_error", None
            self.decoded_bytes[name] += len(output)
            return "output", output
        if status == "timeout":
            self._replace(name)
            return "timeout", None
        if status == "panicked":
            return "decoder_panic", None
        if status in ("error", "refused", "cancelled"):
            return "decoder_error", None
        if status == "crashed":
            code = result.get("exit_code")
            if code is None:
                code = client.child_exit_code()
            self.crash_codes[name]["unavailable" if code is None else str(code)] += 1
            self._replace(name)
            return "decoder_crash", None
        return "decoder_error", None

    def _replace(self, name: str):
        client = self.clients[name]
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        self.clients[name] = None

    def close(self):
        for name in DECODERS:
            self._replace(name)


def _reservoir_sample(values, count: int, rng: random.Random):
    if len(values) <= count:
        return list(values)
    return rng.sample(values, count)


def _scan(roots: tuple[Path, ...]):
    containers: list[Container] = []
    totals = collections.Counter()
    failures = collections.Counter()
    signed = 0
    encrypted = 0
    missing_ucas = 0
    oversized_tocs = 0
    install_containers = collections.Counter()
    per_install_oodle_blocks: list[list[tuple[Container, Block]]] = [[] for _ in roots]
    per_install_oodle_seen = [0 for _ in roots]
    census_quota = max(
        1, (MAX_CENSUS_BLOCKS + max(1, len(roots)) - 1) // max(1, len(roots))
    )
    census_rngs = [random.Random(SEED + i) for i in range(len(roots))]

    for install, root in enumerate(roots):
        try:
            paths = root.rglob("*.utoc")
            for toc_path in paths:
                try:
                    toc = _read_toc(toc_path)
                except OversizedTocError:
                    oversized_tocs += 1
                    continue
                except Exception as exc:
                    failures[type(exc).__name__] += 1
                    continue
                if toc.signed:
                    signed += 1
                if toc.encrypted:
                    encrypted += 1
                    totals["encrypted_containers"] += 1
                    continue
                base = toc_path.with_suffix(".ucas")
                if not base.is_file():
                    missing_ucas += 1
                    continue
                container = Container(install, toc_path, base, toc)
                containers.append(container)
                install_containers[install] += 1
                if toc.directory_paths:
                    totals["containers_with_directory_index"] += 1
                totals["total_chunks"] += len(toc.chunks)
                for index, chunk in enumerate(toc.chunks):
                    path = (
                        toc.directory_paths[index]
                        if index < len(toc.directory_paths)
                        else None
                    )
                    suffix = Path(path).suffix.lower() if path else ""
                    totals["chunks_with_path" if path else "chunks_without_path"] += 1
                    if suffix in AUDIO:
                        totals["audio_chunks"] += 1
                    elif suffix == ".ubulk":
                        totals["ubulk_chunks"] += 1
                    elif suffix in {".uasset", ".uexp"}:
                        totals["package_chunks"] += 1
                    if any(
                        block.method == "oodle" for block in chunk.compression_blocks
                    ):
                        totals["total_oodle_chunks"] += 1
                for block in {
                    (
                        block.offset,
                        block.compressed_size,
                        block.uncompressed_size,
                        block.method,
                    ): block
                    for chunk in toc.chunks
                    for block in chunk.compression_blocks
                    if block.method == "oodle"
                }.values():
                    totals["total_oodle_blocks"] += 1
                    per_install_oodle_seen[install] += 1
                    seen = per_install_oodle_seen[install]
                    reservoir = per_install_oodle_blocks[install]
                    if len(reservoir) < census_quota:
                        reservoir.append((container, block))
                    else:
                        position = census_rngs[install].randrange(seen)
                        if position < census_quota:
                            reservoir[position] = (container, block)
        except Exception as exc:
            failures[type(exc).__name__] += 1
    return (
        containers,
        {
            "install_count": len(roots),
            "installs_with_utoc": len(install_containers),
            "container_count": len(containers) + encrypted + missing_ucas,
            "encrypted_containers": encrypted,
            "signed_containers": signed,
            "missing_ucas_containers": missing_ucas,
            "oversized_toc_files": oversized_tocs,
            "parse_failures_by_exception": dict(sorted(failures.items())),
            "containers_with_readable_directory_index": totals[
                "containers_with_directory_index"
            ],
            "chunks_with_path": totals["chunks_with_path"],
            "chunks_without_path": totals["chunks_without_path"],
            "total_chunks": totals["total_chunks"],
            "total_oodle_chunks": totals["total_oodle_chunks"],
            "total_oodle_blocks": totals["total_oodle_blocks"],
            "audio_chunks": totals["audio_chunks"],
            "ubulk_chunks": totals["ubulk_chunks"],
            "uasset_uexp_chunks": totals["package_chunks"],
        },
        per_install_oodle_blocks,
    )


def _make_selections(containers: list[Container], install_count: int):
    rng = random.Random(SEED)
    skipped = collections.Counter()
    selected_count = collections.Counter()
    total_cap = MAX_DECOMPRESSED_BYTES
    per_install_cap = total_cap // max(1, install_count)
    spent = collections.Counter()
    candidates_by_install: dict[int, list[Selection]] = collections.defaultdict(list)
    for container in containers:
        oodle: list[tuple[int, Chunk, bool]] = []
        controls: list[tuple[int, Chunk, bool]] = []
        for index, chunk in enumerate(container.toc.chunks):
            path = (
                container.toc.directory_paths[index]
                if index < len(container.toc.directory_paths)
                else None
            )
            audio = _is_audio(path)
            methods = [block.method for block in chunk.compression_blocks]
            if methods and any(method == "oodle" for method in methods):
                oodle.append((index, chunk, audio))
            if methods and all(method == "none" for method in methods):
                controls.append((index, chunk, audio))
        random_oodle = _reservoir_sample(oodle, PER_CONTAINER_SAMPLE, rng)
        audio_oodle = _reservoir_sample(
            [item for item in oodle if item[2]], PER_CONTAINER_SAMPLE, rng
        )
        controls_sample = _reservoir_sample(controls, PER_CONTAINER_SAMPLE, rng)
        seen: set[int] = set()
        candidates = []
        for item in random_oodle + audio_oodle:
            if item[0] not in seen:
                candidates.append(item)
                seen.add(item[0])
        for index, chunk, audio in candidates:
            path = (
                container.toc.directory_paths[index]
                if index < len(container.toc.directory_paths)
                else None
            )
            candidates_by_install[container.install].append(
                Selection(
                    container,
                    index,
                    chunk,
                    "audio" if audio else "other",
                    _audio_suffix(path),
                )
            )
        for index, chunk, audio in controls_sample:
            path = (
                container.toc.directory_paths[index]
                if index < len(container.toc.directory_paths)
                else None
            )
            candidates_by_install[container.install].append(
                Selection(
                    container,
                    index,
                    chunk,
                    "audio" if audio else "other",
                    _audio_suffix(path),
                    control=True,
                )
            )
    chosen = []
    controls_total = 0
    for install, candidates in candidates_by_install.items():
        rng.shuffle(candidates)
        for selection in candidates:
            label = "control" if selection.control else selection.kind
            if selection.chunk.length > MAX_CHUNK_SIZE:
                skipped[f"size_{label}"] += 1
                continue
            if spent[install] + selection.chunk.length > per_install_cap:
                skipped[f"cap_{label}"] += 1
                continue
            chosen.append(selection)
            spent[install] += selection.chunk.length
            if selection.control:
                controls_total += 1
            else:
                selected_count[selection.kind] += 1
    return chosen, skipped, selected_count, controls_total, spent


def _census(samples: list[tuple[Container, Block]]):
    rows: dict[tuple[int, bool], collections.Counter[str]] = {}
    installs: dict[tuple[int, bool], set[int]] = collections.defaultdict(set)
    unreadable = 0
    invalid_headers = 0
    for container, block in samples[:MAX_CENSUS_BLOCKS]:
        try:
            prefix = _read_prefix(
                container.ucas_path, block, container.toc.partition_size
            )
        except Exception:
            unreadable += 1
            continue
        pair = _format_pair(prefix)
        if pair is None:
            invalid_headers += 1
            continue
        decoder_id, checksum = pair
        key = pair
        row = rows.setdefault(key, collections.Counter())
        row["sampled_blocks"] += 1
        row["valid_magic_blocks"] += 1
        row["stored_blocks"] += int(bool(prefix[0] & 0x40))
        installs[key].add(container.install)
    output = []
    for (decoder_id, checksum), row in sorted(rows.items()):
        output.append(
            {
                "decoder_id": decoder_id,
                "decoder_name": _format_name(decoder_id),
                "checksum": checksum,
                "sampled_blocks": row["sampled_blocks"],
                "valid_magic_blocks": row["valid_magic_blocks"],
                "stored_blocks": row["stored_blocks"],
                "install_count": len(installs[(decoder_id, checksum)]),
            }
        )
    return output, unreadable, invalid_headers


def _status_for_hash(hasher, expected: bytes, length: int, wanted: int) -> str:
    if length != wanted:
        return "unreadable_truncated"
    return "hash_match" if hasher.digest()[:20] == expected[:20] else "hash_mismatch"


def _format_pair(prefix: bytes) -> tuple[int, bool] | None:
    if len(prefix) != 2 or prefix[0] & 0x0F != 0x0C:
        return None
    return prefix[1] & 0x7F, bool(prefix[1] & 0x80)


def _format_key(pairs: set[tuple[int, bool]]):
    if len(pairs) > 1:
        return ("mixed", None)
    return next(iter(pairs), None)


def _control_algorithm(controls: int, blake3_matches: int, sha1_matches: int):
    if controls and blake3_matches == controls:
        return "blake3"
    if controls and sha1_matches == controls:
        return "sha1"
    return None


def _decode_samples(selections: list[Selection], runner: DecoderRunner):
    by_decoder = {
        decoder: {category: _counter_row() for category in ("audio", "other")}
        for decoder in DECODERS
    }
    formats = {
        decoder: collections.defaultdict(collections.Counter) for decoder in DECODERS
    }
    audio_suffix_outcomes = {
        decoder: collections.defaultdict(collections.Counter) for decoder in DECODERS
    }
    disagreements = collections.Counter()
    completed_installs: dict[int, list[str]] = collections.defaultdict(list)
    states: dict[int, ChunkState] = {}
    block_references: dict[tuple[Path, int, int, int, str], list[tuple[int, int]]] = (
        collections.defaultdict(list)
    )
    block_values: dict[tuple[Path, int, int, int, str], Block] = {}

    for state_id, selection in enumerate(selections):
        state = ChunkState(selection)
        state.blake3_hashes = {name: blake3.blake3() for name in DECODERS}
        state.sha1_hashes = {name: hashlib.sha1() for name in DECODERS}
        state.output_hashes = {name: hashlib.sha256() for name in DECODERS}
        state.lengths = {name: 0 for name in DECODERS}
        state.pieces = {name: 0 for name in DECODERS}
        states[state_id] = state
        for index, block in enumerate(selection.chunk.compression_blocks):
            key = (
                selection.container.toc_path,
                block.offset,
                block.compressed_size,
                block.uncompressed_size,
                block.method,
            )
            block_values[key] = block
            block_references[key].append((state_id, index))
            if block.method == "oodle":
                try:
                    prefix = _read_prefix(
                        selection.container.ucas_path,
                        block,
                        selection.container.toc.partition_size,
                    )
                    pair = _format_pair(prefix)
                    if pair is not None:
                        state.format_pairs.add(pair)
                except Exception:
                    pass

    block_results: dict[
        tuple[Path, int, int, int, str], dict[str, tuple[str, bytes | None]]
    ] = {}
    for key, block in sorted(block_values.items(), key=lambda pair: pair[0][0]):
        representative_state = states[block_references[key][0][0]]
        container = representative_state.selection.container
        result_by_decoder: dict[str, tuple[str, bytes | None]] = {}
        try:
            raw = _read_block(container.ucas_path, block, container.toc.partition_size)
        except Exception:
            result_by_decoder = {
                name: ("unreadable_truncated", None) for name in DECODERS
            }
        else:
            if block.method == "none":
                if len(raw) != block.uncompressed_size:
                    result_by_decoder = {
                        name: ("unreadable_truncated", None) for name in DECODERS
                    }
                else:
                    result_by_decoder = {name: ("output", raw) for name in DECODERS}
            elif block.method == "oodle":
                for name in DECODERS:
                    status, output = runner.decode(name, raw, block.uncompressed_size)
                    result_by_decoder[name] = (status, output)
            else:
                result_by_decoder = {
                    name: ("unsupported_method", None) for name in DECODERS
                }
        block_results[key] = result_by_decoder

        for state_id, block_index in block_references[key]:
            state = states[state_id]
            chunk_start = (
                state.selection.chunk.offset
                % state.selection.container.toc.compression_block_size
                if block_index == 0
                else 0
            )
            for name in DECODERS:
                status, output = result_by_decoder[name]
                if status != "output":
                    if name not in state.failures:
                        state.failures[name] = status
                    continue
                assert output is not None
                remaining = state.selection.chunk.length - state.lengths[name]
                piece = output[chunk_start : chunk_start + remaining]
                state.blake3_hashes[name].update(piece)
                state.sha1_hashes[name].update(piece)
                state.output_hashes[name].update(piece)
                state.lengths[name] += len(piece)
                state.pieces[name] += 1

    control_checks: dict[str, collections.Counter[str]] = collections.defaultdict(
        collections.Counter
    )
    control_totals = collections.Counter()
    meta_zero = collections.Counter()
    meta_totals = collections.Counter()
    for state in states.values():
        if not state.selection.control:
            continue
        version = str(state.selection.container.toc.version)
        control_totals[version] += 1
        expected = state.selection.chunk.chunk_meta_hash[:20]
        meta_totals[version] += 1
        meta_zero[version] += int(not any(expected))
        for name in DECODERS:
            if name in state.failures:
                continue
            if state.blake3_hashes[name].digest()[:20] == expected:
                control_checks[version]["blake3_match"] += 1
            if state.sha1_hashes[name].digest()[:20] == expected:
                control_checks[version]["sha1_match"] += 1
    hash_algorithms = {}
    for version, total in control_totals.items():
        b3 = control_checks[version]["blake3_match"] // len(DECODERS)
        sha = control_checks[version]["sha1_match"] // len(DECODERS)
        hash_algorithms[version] = _control_algorithm(total, b3, sha)
        control_checks[version]["controls"] = total

    control_by_decoder: dict[str, dict[str, collections.Counter[str]]] = {
        name: collections.defaultdict(collections.Counter) for name in DECODERS
    }
    version_outcomes: dict[str, dict[str, dict[str, collections.Counter[str]]]] = {
        name: {
            category: collections.defaultdict(collections.Counter)
            for category in ("audio", "other")
        }
        for name in DECODERS
    }
    for state_id, state in states.items():
        selection = state.selection
        version = str(selection.container.toc.version)
        algorithm = hash_algorithms.get(version)
        row_results: dict[str, str] = {}
        for name in DECODERS:
            if name in state.failures:
                result = state.failures[name]
            elif algorithm is None:
                result = "unverifiable"
            else:
                hasher = (
                    state.blake3_hashes[name]
                    if algorithm == "blake3"
                    else state.sha1_hashes[name]
                )
                result = _status_for_hash(
                    hasher,
                    selection.chunk.chunk_meta_hash,
                    state.lengths[name],
                    selection.chunk.length,
                )
            row_results[name] = result
            label = _category(result)
            if selection.control:
                control_by_decoder[name][version][label] += 1
            else:
                by_decoder[name][selection.kind][label] += 1
                version_outcomes[name][selection.kind][version][label] += 1
                if selection.audio_suffix is not None:
                    audio_suffix_outcomes[name][selection.audio_suffix][label] += 1
                format_key = _format_key(state.format_pairs)
                if format_key is not None:
                    decoder_id, checksum = format_key
                    formats[name][(decoder_id, checksum, version)][label] += 1
        if selection.control:
            continue
        valid_outputs = [
            state.output_hashes[name].digest()
            for name in DECODERS
            if name not in state.failures
        ]
        byte_identical = (
            len(valid_outputs) == len(DECODERS) and len(set(valid_outputs)) == 1
        )
        disagreements["byte_identical"] += int(byte_identical)
        disagreements["byte_different_or_missing"] += int(not byte_identical)
        pattern = ", ".join(
            f"{name} {_category(row_results[name])}" for name in DECODERS
        )
        disagreements[
            "all_agree" if len(set(row_results.values())) == 1 else pattern
        ] += 1
        if all(row_results[name] == "hash_match" for name in DECODERS):
            completed_installs[selection.container.install].append("match")
        elif all(row_results[name] == "unverifiable" for name in DECODERS):
            completed_installs[selection.container.install].append("unverifiable")
        else:
            completed_installs[selection.container.install].append("not_match")

    format_rows = {}
    for name in DECODERS:
        format_rows[name] = [
            {
                "decoder_id": decoder_id,
                "decoder_name": (
                    _format_name(decoder_id)
                    if isinstance(decoder_id, int)
                    else decoder_id
                ),
                "checksum": checksum,
                "toc_version": version,
                "outcomes": dict(sorted(counts.items())),
            }
            for (decoder_id, checksum, version), counts in sorted(
                formats[name].items(), key=lambda item: str(item[0])
            )
        ]
    result = {
        "decoders": {
            name: {
                "outcomes": {
                    category: dict(sorted(counts.items()))
                    for category, counts in by_decoder[name].items()
                },
                "outcomes_by_toc_version": {
                    category: {
                        version: dict(sorted(counts.items()))
                        for version, counts in sorted(
                            version_outcomes[name][category].items()
                        )
                    }
                    for category in ("audio", "other")
                },
                "audio_outcomes_by_suffix": {
                    suffix: dict(sorted(counts.items()))
                    for suffix, counts in sorted(audio_suffix_outcomes[name].items())
                },
                "elapsed_seconds": round(runner.seconds[name], 6),
                "decoded_bytes": runner.decoded_bytes[name],
                "throughput_mb_s": round(
                    runner.decoded_bytes[name]
                    / max(runner.seconds[name], 1e-12)
                    / 1_000_000,
                    3,
                ),
                "peak_child_memory_bytes": runner.peak_memory[name] or None,
                "crash_exit_codes": dict(runner.crash_codes[name]),
            }
            for name in DECODERS
        },
        "control": {
            "outcomes_by_decoder_and_toc_version": {
                name: {
                    version: dict(sorted(counts.items()))
                    for version, counts in sorted(control_by_decoder[name].items())
                }
                for name in DECODERS
            },
            "hash_algorithm_by_toc_version": hash_algorithms,
            "hash_checks_by_toc_version": {
                version: dict(sorted(counts.items()))
                for version, counts in sorted(control_checks.items())
            },
            "meta_hash_zero_count_by_toc_version": dict(sorted(meta_zero.items())),
            "control_count_by_toc_version": dict(sorted(meta_totals.items())),
        },
        "disagreement_patterns": dict(sorted(disagreements.items())),
        "format_outcomes_by_decoder": format_rows,
        "tested_install_count": len(completed_installs),
        "installs_all_sampled_chunks_match": sum(
            bool(values) and all(value == "match" for value in values)
            for values in completed_installs.values()
        ),
        "installs_with_only_unverifiable_samples": sum(
            bool(values) and all(value == "unverifiable" for value in values)
            for values in completed_installs.values()
        ),
    }
    return result


def _run():
    roots = _roots()
    containers, scan, reservoirs = _scan(roots)
    census_candidates = [item for per_install in reservoirs for item in per_install]
    if len(census_candidates) > MAX_CENSUS_BLOCKS:
        census_candidates = random.Random(SEED).sample(
            census_candidates, MAX_CENSUS_BLOCKS
        )
    census, census_unreadable, census_invalid = _census(census_candidates)
    iostore_installs = len({container.install for container in containers})
    selections, skipped, selected, controls_count, spent = _make_selections(
        containers, iostore_installs
    )
    runner = DecoderRunner()
    try:
        decoded = _decode_samples(selections, runner)
    finally:
        runner.close()

    for name in DECODERS:
        for category in ("audio", "other"):
            current = decoded["decoders"][name]["outcomes"][category]
            current["skipped_size"] = skipped[f"size_{category}"]
            current["skipped_cap"] = skipped[f"cap_{category}"]
        decoded["decoders"][name]["outcomes"] = {
            key: dict(sorted(value.items()))
            for key, value in decoded["decoders"][name]["outcomes"].items()
        }
    decoded.update(
        {
            "sampling": {
                "seed": SEED,
                "max_oodle_chunks_per_container": PER_CONTAINER_SAMPLE,
                "max_audio_oodle_chunks_per_container": PER_CONTAINER_SAMPLE,
                "max_control_chunks_per_container": PER_CONTAINER_SAMPLE,
                "max_chunk_bytes": MAX_CHUNK_SIZE,
                "global_decompressed_byte_cap": MAX_DECOMPRESSED_BYTES,
                "iostore_install_count": iostore_installs,
                "per_install_byte_cap": MAX_DECOMPRESSED_BYTES
                // max(1, iostore_installs),
                "sampled_oodle_chunks": selected["audio"] + selected["other"],
                "sampled_control_chunks": controls_count,
                "skipped_chunks": dict(sorted(skipped.items())),
                "decompressed_bytes_budgeted": sum(spent.values()),
                "total_chunks": scan["total_chunks"],
                "total_oodle_chunks": scan["total_oodle_chunks"],
                "sampled_census_blocks": len(census_candidates),
                "total_oodle_blocks": scan["total_oodle_blocks"],
            },
            "containers": scan,
            "format_census": {
                "rows": census,
                "unreadable_prefixes": census_unreadable,
                "invalid_headers": census_invalid,
            },
        }
    )
    return decoded


def main():
    try:
        result = _run()
    except Exception as exc:
        result = {"status": "blocked", "failure_type": type(exc).__name__}
    target = HERE / "results" / "e3.json"
    target.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
