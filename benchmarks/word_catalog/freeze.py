"""Freeze the word-catalog evaluation inputs for a single TEST run."""

from __future__ import annotations

import argparse
import csv
import json
import platform
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import marker  # noqa: E402
from corpus import corpus_findings, load_corpus, unapproved_shortfalls  # noqa: E402
from run_candidates import _candidate_paths, _loaded_candidates  # noqa: E402

REPO_ROOT = marker.REPO_ROOT
_corpus_files_sha256 = marker.corpus_files_sha256
_corpus_hash = marker.corpus_sha256
_sha256 = marker.file_sha256
_harness_hashes = marker.harness_hashes
_exposed_t1_test_rows = marker.exposed_t1_test_rows


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _git_output(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("git command failed")
    return result.stdout.strip()


def _valid_corpus(directory: Path) -> tuple[list[dict[str, Any]], list[str]]:
    corpus, report = load_corpus(directory, strict_minima=True, return_report=True)
    shortfalls = report["shortfalls"]
    if unapproved_shortfalls(shortfalls):
        raise ValueError("corpus has unsupported shortfalls")
    hard_problems = report["format_problems"] + report["problems"]
    if hard_problems:
        raise ValueError("corpus validation failed")
    return corpus, shortfalls


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates-root", type=Path, required=True)
    parser.add_argument("--hushpatch", type=Path, required=True)
    parser.add_argument("--corpus-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if _inside(out, REPO_ROOT):
        parser.error("--out must resolve outside the git worktree")
    if out.exists():
        parser.error("freeze refused: output file already exists")
    try:
        if _git_output(REPO_ROOT, "status", "--porcelain"):
            parser.error("freeze refused: repository working tree is not clean")
        commit = _git_output(REPO_ROOT, "rev-parse", "HEAD")
        try:
            corpus, shortfalls = _valid_corpus(args.corpus_dir)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            csv.Error,
            RuntimeError,
        ) as exc:
            parser.error(f"corpus load failed ({type(exc).__name__})")
        if _exposed_t1_test_rows(corpus):
            parser.error("freeze refused: corpus retains exposed v1 T1 TEST rows")
        from regression import reject_historical_test

        try:
            reject_historical_test([row for row in corpus if row.get("split") == "test"])
        except ValueError as exc:
            parser.error(str(exc))
        try:
            catalogs, _, entry_counts = _loaded_candidates(
                args.candidates_root,
                args.hushpatch,
                {"dsojevic", "mod-tc", "ldnoobw", "words", "mmguero", "hushpatch"},
            )
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            csv.Error,
            RuntimeError,
        ) as exc:
            parser.error(f"candidate load failed ({type(exc).__name__})")
        candidate_paths = _candidate_paths(args.candidates_root, args.hushpatch)
        harness = _harness_hashes()
        candidate_hashes = {
            name: _sha256(path) for name, path in sorted(candidate_paths.items())
        }
        corpus_hash = _corpus_hash(corpus)
        corpus_files_hash = _corpus_files_sha256(args.corpus_dir)
        if _git_output(REPO_ROOT, "status", "--porcelain", "--untracked-files=all"):
            parser.error("freeze refused: repository working tree is not clean")
        if _git_output(REPO_ROOT, "rev-parse", "HEAD") != commit:
            parser.error("freeze refused: HEAD changed during freeze")
        marker = {
            "git_commit": commit,
            "corpus_sha256": corpus_hash,
            "corpus_files_sha256": corpus_files_hash,
            "corpus_shortfalls": shortfalls,
            "corpus_findings": corpus_findings(corpus),
            "harness_files": harness,
            "candidate_files": candidate_hashes,
            "entry_counts": entry_counts,
            "python_version": f"Python {platform.python_version()}",
            "unicodedata_version": unicodedata.unidata_version,
            "frozen_at": datetime.now(timezone.utc).isoformat(),
        }
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        AttributeError,
        csv.Error,
    ) as exc:
        parser.error(f"freeze failed ({type(exc).__name__})")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(marker, stream, ensure_ascii=False, sort_keys=True, indent=2)
            stream.write("\n")
    except FileExistsError:
        parser.error("freeze refused: output file already exists")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
