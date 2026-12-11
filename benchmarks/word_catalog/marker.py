"""Freeze-marker bindings shared by the scorer, freezer, and runner."""

from __future__ import annotations

import hashlib
import json
import platform
import unicodedata
from pathlib import Path
from typing import Any

from corpus import corpus_findings, rows_sha256

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
EXPOSED_T1_TEST_ID_PREFIX = "t1-test-"
HARNESS_FILES = (
    "benchmarks/word_catalog/matcher.py",
    "benchmarks/word_catalog/model.py",
    "benchmarks/word_catalog/corpus.py",
    "benchmarks/word_catalog/score.py",
    "benchmarks/word_catalog/marker.py",
    "benchmarks/word_catalog/adapters_text.py",
    "benchmarks/word_catalog/adapters_structured.py",
    "benchmarks/word_catalog/run_candidates.py",
    "benchmarks/word_catalog/test_execution.py",
    "benchmarks/word_catalog/freeze.py",
    "benchmarks/word_catalog/review_sample.py",
)


def exposed_t1_test_rows(corpus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return retained, exposed v1 T1 TEST rows in the current draft."""
    return [
        row
        for row in corpus
        if row.get("family") == "T1"
        and row.get("split") == "test"
        and isinstance(row.get("id"), str)
        and row["id"].startswith(EXPOSED_T1_TEST_ID_PREFIX)
    ]


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def file_sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def corpus_sha256(rows: list[dict[str, Any]]) -> str:
    return rows_sha256(rows)


def corpus_files_sha256(directory: Path) -> str:
    return sha256_bytes(
        b"".join(path.read_bytes() for path in sorted(directory.glob("*.jsonl")))
    )


def harness_hashes() -> dict[str, str]:
    return {name: file_sha256(REPO_ROOT / name) for name in HARNESS_FILES}


def input_digests(corpus_dir: Path, candidate_files: dict[str, Path]) -> dict[str, Any]:
    return {
        "corpus_files_sha256": corpus_files_sha256(corpus_dir),
        "candidate_files": {
            name: file_sha256(path) for name, path in sorted(candidate_files.items())
        },
        "harness_files": harness_hashes(),
    }


def verify_marker(
    marker_path: str | Path,
    corpus_rows: list[dict[str, Any]],
    candidate_files: dict[str, Path] | None,
    entry_counts: dict[str, int] | None,
    *,
    corpus_dir: Path | None = None,
    binding_digests: dict[str, Any] | None = None,
) -> list[str]:
    """Return binding mismatches; malformed/incomplete markers refuse cleanly."""
    try:
        marker = json.loads(Path(marker_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("freeze marker is unreadable or invalid JSON") from exc
    if not isinstance(marker, dict):
        raise ValueError("freeze marker must be a JSON object")
    required = {
        "git_commit",
        "corpus_sha256",
        "corpus_files_sha256",
        "harness_files",
        "candidate_files",
        "entry_counts",
        "corpus_shortfalls",
        "corpus_findings",
        "python_version",
        "unicodedata_version",
        "frozen_at",
    }
    if not required <= marker.keys():
        raise ValueError("freeze marker is missing required fields")
    if not all(
        isinstance(marker[key], dict)
        for key in ("harness_files", "candidate_files", "entry_counts")
    ) or not isinstance(marker["corpus_shortfalls"], list):
        raise ValueError("freeze marker has invalid binding fields")
    mismatches = []
    if marker["corpus_sha256"] != corpus_sha256(corpus_rows):
        mismatches.append("corpus hash")
    if marker["corpus_findings"] != corpus_findings(corpus_rows):
        mismatches.append("corpus findings")
    actual = binding_digests
    if actual is None and corpus_dir is not None and candidate_files is not None:
        actual = input_digests(corpus_dir, candidate_files)
    if actual is not None and marker["corpus_files_sha256"] != actual.get(
        "corpus_files_sha256"
    ):
        mismatches.append("corpus files hash")
    if actual is None:
        try:
            current_harness = harness_hashes()
        except OSError:
            current_harness = {}
        if marker["harness_files"] != current_harness:
            mismatches.append("harness file hashes")
    elif marker["harness_files"] != actual.get("harness_files"):
        mismatches.append("harness file hashes")
    if candidate_files is None or entry_counts is None:
        mismatches.append("candidate file hashes or entry counts unavailable")
    else:
        if actual is not None:
            current_candidates = actual.get("candidate_files")
        else:
            try:
                current_candidates = {
                    name: file_sha256(path)
                    for name, path in sorted(candidate_files.items())
                }
            except OSError:
                current_candidates = {}
        if marker["candidate_files"] != current_candidates:
            mismatches.append("candidate file hashes")
        if marker["entry_counts"] != entry_counts:
            mismatches.append("entry counts")
    if marker["python_version"] != f"Python {platform.python_version()}":
        mismatches.append("python version")
    if marker["unicodedata_version"] != unicodedata.unidata_version:
        mismatches.append("Unicode database version")
    return mismatches
