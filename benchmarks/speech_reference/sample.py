"""Build a private human-reference sample from WAV roots.

Within each root, the requested share is distributed proportionally over
(directory group, duration bucket) strata, with one slot reserved per
non-empty stratum when the root's allocation permits. Largest remainders
resolve proportional ties. A seeded RNG shuffles candidates within each
stratum and shuffles the final selections before assigning opaque IDs. Excluded
paths are removed before allocation. Hash exclusions and duplicate-content
checks are lazy: only a drawn candidate is hashed; a rejected candidate is
replaced from its same stratum, and a depleted stratum produces a shortfall.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import sys
import tempfile
import wave
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from schema import load_manifest

BUCKETS = ("<1", "1-3", "3-10", ">=10")


@dataclass(frozen=True)
class Candidate:
    path: Path
    root_label: str
    relative_path: str
    group: str
    duration: float
    sample_rate: int
    channels: int
    bits: int

    @property
    def bucket(self) -> str:
        if self.duration < 1:
            return "<1"
        if self.duration < 3:
            return "1-3"
        if self.duration < 10:
            return "3-10"
        return ">=10"


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", required=True, metavar="LABEL=PATH")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--count", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--group-depth", type=int, default=1)
    parser.add_argument("--exclude-manifest", action="append", default=[], type=Path)
    args = parser.parse_args()
    if args.count < 0:
        parser.error("--count must be nonnegative")
    if args.group_depth < 0:
        parser.error("--group-depth must be nonnegative")
    return args


def _roots(specifications: list[str]) -> dict[str, Path]:
    roots: dict[str, Path] = {}
    for specification in specifications:
        label, separator, raw_path = specification.partition("=")
        if not separator or not label or not raw_path or label in roots:
            raise ValueError("invalid or duplicate root")
        root = Path(raw_path).resolve()
        if not root.is_dir():
            raise ValueError("root must be an existing directory")
        roots[label] = root
    if not roots:
        raise ValueError("at least one root is required")
    return roots


def _validate_output(output: Path, roots: dict[str, Path]) -> Path:
    resolved = output.resolve()
    repository = Path(__file__).resolve().parents[2]
    for forbidden in (repository, *roots.values()):
        forbidden = forbidden.resolve()
        if resolved.is_relative_to(forbidden) or forbidden.is_relative_to(resolved):
            raise ValueError("output must resolve outside and separate from the repository and input roots")
    if resolved.exists() and any(resolved.iterdir()):
        raise ValueError("output directory must be new or empty")
    return resolved


def _excluded(exclusion_paths: list[Path]) -> tuple[set[tuple[str, str]], set[str]]:
    paths: set[tuple[str, str]] = set()
    hashes: set[str] = set()
    for path in exclusion_paths:
        manifest = load_manifest(path)
        for clip in manifest["clips"]:
            paths.add((clip["root"], clip["source_relative_path"]))
            hashes.add(clip["source_sha256"].lower())
    return paths, hashes


def _enumerate(
    roots: dict[str, Path], depth: int, excluded_paths: set[tuple[str, str]]
) -> tuple[dict[str, list[Candidate]], dict[str, int], dict[str, int]]:
    candidates: dict[str, list[Candidate]] = {label: [] for label in roots}
    found: dict[str, int] = {}
    unreadable: dict[str, int] = {}
    for label, root in roots.items():
        paths = sorted(
            (
                path
                for path in root.rglob("*")
                if path.is_file() and path.suffix.lower() == ".wav"
            ),
            key=lambda path: (
                path.relative_to(root).as_posix().casefold(),
                path.relative_to(root).as_posix(),
            ),
        )
        found[label] = len(paths)
        unreadable[label] = 0
        for path in paths:
            relative = path.relative_to(root).as_posix()
            if (label, relative) in excluded_paths:
                continue
            try:
                with wave.open(str(path), "rb") as source:
                    if source.getcomptype() != "NONE":
                        raise ValueError("unsupported WAV compression")
                    frames = source.getnframes()
                    rate = source.getframerate()
                    channels = source.getnchannels()
                    bits = source.getsampwidth() * 8
                    if rate <= 0 or channels <= 0 or frames < 0:
                        raise ValueError("invalid WAV header")
                    duration = frames / rate
            except OSError, EOFError, wave.Error, ValueError:
                unreadable[label] += 1
                continue
            components = Path(relative).parts
            group_parts = components[:-1][:depth]
            group = label + ("/" + "/".join(group_parts) if group_parts else "")
            candidates[label].append(
                Candidate(path, label, relative, group, duration, rate, channels, bits)
            )
    return candidates, found, unreadable


def _allocate(total: int, capacities: dict[str, int]) -> dict[str, int]:
    labels = sorted(capacities)
    allocation = {label: 0 for label in labels}
    remaining = min(total, sum(capacities.values()))
    while remaining:
        open_labels = [
            label for label in labels if allocation[label] < capacities[label]
        ]
        share, extra = divmod(remaining, len(open_labels))
        progress = 0
        for index, label in enumerate(open_labels):
            increment = min(
                capacities[label] - allocation[label],
                share + (1 if index < extra else 0),
            )
            allocation[label] += increment
            progress += increment
        remaining -= progress
    return allocation


def _allocate_strata(
    count: int, strata: dict[tuple[str, str], list[Candidate]]
) -> dict[tuple[str, str], int]:
    keys = sorted(strata)
    allocations = {key: 0 for key in keys}
    count = min(count, sum(map(len, strata.values())))
    if count == 0:
        return allocations
    if count >= len(keys):
        for key in keys:
            allocations[key] = 1
        count -= len(keys)
    while count:
        open_keys = [key for key in keys if allocations[key] < len(strata[key])]
        weight_total = sum(len(strata[key]) for key in open_keys)
        exact = {key: count * len(strata[key]) / weight_total for key in open_keys}
        additions = {
            key: min(len(strata[key]) - allocations[key], int(exact[key]))
            for key in open_keys
        }
        used = sum(additions.values())
        for key, amount in additions.items():
            allocations[key] += amount
        count -= used
        if count:
            order = sorted(
                open_keys,
                key=lambda key: (-(exact[key] - int(exact[key])), key),
            )
            for key in order:
                if not count:
                    break
                if allocations[key] < len(strata[key]):
                    allocations[key] += 1
                    count -= 1
        if used == 0 and not count:
            break
    return allocations


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json_atomic(path: Path, value: Any) -> None:
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as output:
            temporary = output.name
            json.dump(value, output, ensure_ascii=False, allow_nan=False, indent=2)
            output.write("\n")
        os.link(temporary, path)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


def sample(
    roots: dict[str, Path],
    output: Path,
    count: int,
    seed: int,
    group_depth: int = 1,
    exclude_manifests: list[Path] | None = None,
) -> dict[str, Any]:
    roots = {label: root.resolve() for label, root in roots.items()}
    output = _validate_output(output, roots)
    excluded_paths, excluded_hashes = _excluded(exclude_manifests or [])
    by_root, found, unreadable = _enumerate(roots, group_depth, excluded_paths)
    rng = random.Random(seed)
    root_counts = _allocate(
        count, {label: len(items) for label, items in by_root.items()}
    )
    chosen: list[tuple[Candidate, str]] = []
    chosen_hashes: set[str] = set()
    bucket_counts: Counter[str] = Counter()
    shortfalls: dict[str, int] = {}
    for label in sorted(roots):
        strata: dict[tuple[str, str], list[Candidate]] = {}
        for candidate in by_root[label]:
            strata.setdefault((candidate.group, candidate.bucket), []).append(candidate)
        allocations = _allocate_strata(root_counts[label], strata)
        for key in sorted(strata):
            pool = list(strata[key])
            rng.shuffle(pool)
            desired = allocations[key]
            accepted = 0
            while accepted < desired and pool:
                candidate = pool.pop()
                digest = _sha256(candidate.path)
                if digest in excluded_hashes or digest in chosen_hashes:
                    continue
                chosen_hashes.add(digest)
                chosen.append((candidate, digest))
                bucket_counts[candidate.bucket] += 1
                accepted += 1
            shortfalls[label] = shortfalls.get(label, 0) + desired - accepted
    rng.shuffle(chosen)
    output.mkdir(parents=True, exist_ok=True)
    clips_directory = output / "clips"
    clips_directory.mkdir(exist_ok=True)
    clips = []
    for index, (candidate, digest) in enumerate(chosen, start=1):
        clip_id = f"c{index:04d}"
        with candidate.path.open("rb") as source, (clips_directory / f"{clip_id}.wav").open("xb") as target:
            shutil.copyfileobj(source, target)
        clips.append(
            {
                "clip_id": clip_id,
                "root": candidate.root_label,
                "source_relative_path": candidate.relative_path,
                "source_sha256": digest,
                "duration_seconds": candidate.duration,
                "sample_rate": candidate.sample_rate,
                "channels": candidate.channels,
                "bits": candidate.bits,
                "group": candidate.group,
            }
        )
    manifest = {
        "schema": 1,
        "seed": seed,
        "created": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "roots": {label: str(path) for label, path in roots.items()},
        "clips": clips,
    }
    _write_json_atomic(output / "manifest.json", manifest)
    for root_number, label in enumerate(sorted(roots), start=1):
        print(
            f"root {root_number}: found={found[label]} unreadable={unreadable[label]} "
            f"chosen={sum(clip['root'] == label for clip in clips)} "
            f"shortfall={shortfalls.get(label, 0)}"
        )
    print(
        "duration buckets: "
        + " ".join(f"{bucket}={bucket_counts[bucket]}" for bucket in BUCKETS)
    )
    print(
        f"total: requested={count} chosen={len(clips)} "
        f"shortfall={max(0, count - len(clips))}"
    )
    return manifest


def main() -> int:
    try:
        args = _arguments()
        roots = _roots(args.root)
        sample(
            roots,
            args.out,
            args.count,
            args.seed,
            args.group_depth,
            args.exclude_manifest,
        )
        return 0
    except (OSError, ValueError) as error:
        print(f"sampling failed: {type(error).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
