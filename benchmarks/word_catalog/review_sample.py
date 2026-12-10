"""Seeded stratified corpus sampler for maintainer label review."""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus import DEFAULT_DIR, load_corpus  # noqa: E402


def _workspace() -> Path:
    import os

    return Path(
        os.environ.get(
            "WORD_CATALOG_WORKSPACE", Path.home() / ".cache/word-catalog-evaluation"
        )
    )


def sample(rows: list[dict[str, Any]], seed: int, n: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    families = ("T1", "T3", "T4", "T5", "T8", "T2")
    by_family: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("family") in families:
            by_family[row["family"]].append(row)
    active = [family for family in families if by_family[family]]
    size = min(max(0, n), len(rows))
    quotas = {family: 1 for family in active[:size]}
    left = size - sum(quotas.values())
    while left and active:
        family = max(active, key=lambda f: len(by_family[f]) / (quotas.get(f, 0) + 1))
        if quotas.get(family, 0) >= len(by_family[family]):
            active.remove(family)
            continue
        quotas[family] = quotas.get(family, 0) + 1
        left -= 1

    picks: list[dict[str, Any]] = []
    for family, quota in quotas.items():
        candidates = by_family[family]
        strata: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
        for row in candidates:
            key = (
                row.get("split"),
                row.get("category") if family in ("T1", "T5", "T8") else None,
                row.get("tier") if family in ("T1", "T5", "T8") else None,
                tuple(row.get("regions") or [])
                if family in ("T1", "T5", "T8")
                else None,
            )
            strata[key].append(row)
        for values in strata.values():
            rng.shuffle(values)
        selected: list[dict[str, Any]] = []
        strata_order = sorted(strata, key=lambda key: (len(strata[key]), str(key)))
        while len(selected) < quota and strata_order:
            for key in strata_order[:]:
                if strata[key]:
                    selected.append(strata[key].pop())
                    if len(selected) == quota:
                        break
                else:
                    strata_order.remove(key)
        picks.extend(selected)
    return picks


def markdown(rows: list[dict[str, Any]]) -> str:
    fields = (
        "category",
        "tier",
        "regions",
        "objectionable_in_regions",
        "expected_preset",
        "contextual",
        "expected",
    )
    lines = [
        "| id | family | split | content | category | tier | regions | objectionable_in_regions | expected_preset | contextual | expected | maintainer ruling |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        content = row.get("text") or row.get("term") or ""
        expected = row.get("expected")
        target = expected.get("target_span") if isinstance(expected, dict) else None
        if target and isinstance(content, str):
            a, b = target
            content = content[:a] + "**" + content[a:b] + "**" + content[b:]
        values = [
            str(row.get("id", "")),
            str(row.get("family", "")),
            str(row.get("split", "")),
            str(content),
        ]
        values.extend(str(row.get(field)) for field in fields)
        lines.append(
            "| " + " | ".join(value.replace("|", "\\|") for value in values) + " |  |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--seed", type=int, default=9401)
    parser.add_argument("--n", type=int, default=60)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    rows, problems = load_corpus(args.dir, strict_minima=False)
    failures = [
        problem
        for problem in problems
        if not problem.startswith(
            (
                "SHORTFALL (counts only per protocol):",
                "Allowed T1/T4 overlaps:",
                "T8: DEV share below 25%",
                "T8: total below 120",
            )
        )
    ]
    if failures:
        raise SystemExit("\n".join(failures))
    selected = sample(rows, args.seed, args.n)
    output = args.out or _workspace() / "review-sample.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(markdown(selected), encoding="utf-8")
    output.with_suffix(".jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in selected),
        encoding="utf-8",
    )
    print(f"seed={args.seed}")
    print("sampled ids: " + ", ".join(row["id"] for row in selected))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
