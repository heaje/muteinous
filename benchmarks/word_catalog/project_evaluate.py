"""External freeze/one-use formal evaluator and development-only regression run."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sqlite3
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_catalog import load_project_catalog
from project_holdout import load_holdout
from project_provenance import NOTICE, PROVENANCE, inventory
from project_predecessor_audit import SNAPSHOT
from project_score import _authorize_claimed_execution, evaluate
from regression import (HISTORICAL_DIRECTORY, PUBLIC_DOMAIN_DEVELOPMENT, SYNTHETIC_DEVELOPMENT,
                        load_regression, load_public_domain_development, load_synthetic_development, row_fingerprint)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG = Path(__file__).with_name("project_data") / "catalog.json"
BINDINGS = (
    "project_catalog.py", "project_holdout.py", "project_score.py",
    "project_evaluate.py", "qualification_metrics.py", "regression.py",
    "model.py", "matcher.py", "score.py", "test_execution.py", "marker.py", "corpus.py",
    "project_provenance.py", "project_predecessor_audit.py",
    # Bound for semantic dependence: the evaluator does not import this module.
    "project_upstream_audit.py",
)
HARNESS_DIR = Path(__file__).parent
UPSTREAM_SNAPSHOT = DEFAULT_CATALOG.with_name("upstream_overlap_review.json")
NOTICES_RECORD = NOTICE.with_name("NOTICES.md")
CRITERIA = (
    "docs/word-catalog-qualification.md",
    "docs/word-catalog-requirements.md",
    "docs/word-catalog-evaluation-protocol-detail.md",
    "docs/architecture/decisions-amendments-december.md",
)
CLAIMS = Path.home() / ".cache" / "word-catalog-evaluation" / "project-claims.sqlite3"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def _outside(path: Path) -> Path:
    resolved = path.resolve()
    if resolved.is_relative_to(ROOT.resolve()):
        raise ValueError("formal dataset, marker and outputs must be outside the worktree")
    return resolved


def _bindings(catalog_path: Path, dataset: Path) -> dict[str, Any]:
    if _git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("formal evaluation requires a clean worktree")
    return {
        "git_commit": _git("rev-parse", "HEAD"),
        "catalog_file": _sha(catalog_path),
        "provenance": _sha(PROVENANCE),
        "predecessor_review": _sha(SNAPSHOT),
        "upstream_overlap_review": _sha(UPSTREAM_SNAPSHOT),
        "upstream_notice": _sha(NOTICE),
        "notices_record": _sha(NOTICES_RECORD),
        "holdout": {name: _sha(dataset / name) for name in ("manifest.json", "cases.json")},
        "harness": {name: _sha(HARNESS_DIR / name) for name in BINDINGS},
        "criteria": {name: _sha(ROOT / name) for name in CRITERIA},
        "public_domain_development": _sha(PUBLIC_DOMAIN_DEVELOPMENT),
        "synthetic_development": _sha(SYNTHETIC_DEVELOPMENT),
        "historical_fixtures": {p.name: _sha(p) for p in sorted(HISTORICAL_DIRECTORY.glob("*.jsonl"))},
        "environment": {
            "python": sys.version,
            "implementation": platform.python_implementation(),
            "unicode": unicodedata.unidata_version,
            "platform": platform.platform(),
            "sqlite": sqlite3.sqlite_version,
            "dependency_scope": "Python standard library only",
        },
    }


def _write_exclusive(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def _claim(rows: list[dict[str, Any]], run_id: str, database: Path = CLAIMS) -> None:
    """Atomically reserve all exact-content fingerprints before measurement.

    Full runs do not reuse any previously consumed cases, even under new IDs.
    Manual provenance review is still necessary for near-duplicates and actual
    independence. A failed/crashed run remains consumed after reservation.
    """
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS consumed (fingerprint TEXT PRIMARY KEY, run_id TEXT NOT NULL)"
        )
        with connection:
            connection.executemany(
                "INSERT INTO consumed VALUES (?, ?)",
                [(fingerprint, run_id) for fingerprint in sorted({row_fingerprint(r) for r in rows})],
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError("one or more holdout cases were consumed by a previous run") from exc
    finally:
        connection.close()


def freeze(catalog_path: Path, dataset: Path, marker: Path) -> None:
    dataset, marker = _outside(dataset), _outside(marker)
    before = _bindings(catalog_path, dataset)
    catalog = load_project_catalog(catalog_path)
    source_inventory = inventory(catalog)
    manifest, _, shortfalls = load_holdout(dataset)
    if _bindings(catalog_path, dataset) != before:
        raise ValueError("inputs changed during freeze")
    _write_exclusive(marker, {
        "schema": 1, "bindings": before, "catalog_id": catalog.catalog_id,
        "catalog_version": catalog.version, "dataset_id": manifest["dataset_id"],
        "dataset_version": manifest["version"], "coverage_shortfalls": shortfalls,
        "source_inventory": source_inventory,
    })


def formal(catalog_path: Path, dataset: Path, marker: Path, output: Path) -> None:
    dataset, marker, output = _outside(dataset), _outside(marker), _outside(output)
    if output.exists():
        raise ValueError("result already exists")
    marker_bytes = marker.read_bytes()
    frozen = json.loads(marker_bytes)
    run_id = hashlib.sha256(marker_bytes).hexdigest()
    if frozen.get("schema") != 1 or _bindings(catalog_path, dataset) != frozen.get("bindings"):
        raise ValueError("freeze identity mismatch")
    catalog = load_project_catalog(catalog_path)
    manifest, rows, shortfalls = load_holdout(dataset)
    if (
        frozen.get("catalog_id") != catalog.catalog_id
        or frozen.get("catalog_version") != catalog.version
        or frozen.get("dataset_id") != manifest["dataset_id"]
        or frozen.get("dataset_version") != manifest["version"]
        or frozen.get("coverage_shortfalls") != shortfalls
        or frozen.get("source_inventory") != inventory(catalog)
        or catalog.sha256 != frozen["bindings"].get("catalog_file")
        or _bindings(catalog_path, dataset) != frozen["bindings"]
        or _sha(marker) != run_id
    ):
        raise ValueError("freeze identity mismatch")
    if shortfalls:
        raise ValueError("formal TEST refused: insufficient required coverage")
    # Reserve the result path before the irreversible claim: an unwritable or
    # already-used destination is refused while no case has been consumed.
    output.parent.mkdir(parents=True, exist_ok=True)
    stream = output.open("x", encoding="utf-8", newline="\n")
    try:
        _claim(rows, run_id)
    except BaseException:
        stream.close()
        output.unlink(missing_ok=True)
        raise
    with stream:
        execution = _authorize_claimed_execution(catalog, rows, run_id)
        report = evaluate(catalog, rows, execution=execution)
        if _bindings(catalog_path, dataset) != frozen["bindings"] or _sha(marker) != run_id:
            raise ValueError("inputs changed during evaluation; cases remain consumed")
        json.dump({
            "evidence_kind": "formal-reference-measurement",
            "freeze_sha256": run_id, "freeze": frozen,
            "manual_independence_review_required": True,
            "manual_rights_and_identity_review_required": True,
            "report": report,
        }, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("regression", "freeze", "test"))
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--marker", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "regression":
            if args.dataset or args.marker:
                parser.error("regression uses only retained development corpora")
            catalog = load_project_catalog(args.catalog)
            source_inventory = inventory(catalog)
            report = evaluate(catalog, load_regression() + load_public_domain_development() + load_synthetic_development())
            report["source_inventory"] = source_inventory
            result = {"evidence_kind": "development-regression", "report": report}
            if args.out:
                _write_exclusive(args.out, result)
            else:
                print(json.dumps(result, sort_keys=True, indent=2))
        elif args.mode == "freeze":
            if not args.dataset or not args.marker or args.out:
                parser.error("freeze requires --dataset and --marker")
            freeze(args.catalog, args.dataset, args.marker)
        else:
            if not args.dataset or not args.marker or not args.out:
                parser.error("test requires --dataset, --marker and --out")
            formal(args.catalog, args.dataset, args.marker, args.out)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError, sqlite3.Error) as exc:
        # Do not print exceptions that could include private paths or case data.
        parser.error(f"{args.mode} refused ({type(exc).__name__}); inspect locally")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
