"""Verified, one-use authorization for aggregate TEST scoring."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

from marker import corpus_sha256, file_sha256, verify_marker

_AUTHORITY = object()


def _test_rows_sha256(rows: list[dict[str, Any]]) -> str:
    return corpus_sha256([row for row in rows if row.get("split") == "test"])


@dataclass(frozen=True)
class VerifiedTestExecution:
    test_rows_sha256: str
    corpus_sha256: str
    freeze_marker_sha256: str
    _authority: object = field(repr=False, compare=False)

    def require(self, rows: list[dict[str, Any]]) -> None:
        if (
            self._authority is not _AUTHORITY
            or self.test_rows_sha256 != _test_rows_sha256(rows)
            or self.corpus_sha256 != corpus_sha256(rows)
        ):
            raise ValueError("TEST scoring requires verified claimed execution context")


def authorize_test_execution(
    marker_path: Path,
    rows: list[dict[str, Any]],
    candidate_files: dict[str, Path],
    entry_counts: dict[str, int],
    corpus_dir: Path,
    binding_digests: dict[str, Any],
    current_commit: str,
    claim_directory: Path,
) -> VerifiedTestExecution:
    """Verify all marker bindings, atomically claim the TEST rows, then authorize."""
    mismatches = verify_marker(
        marker_path,
        rows,
        candidate_files,
        entry_counts,
        corpus_dir=corpus_dir,
        binding_digests=binding_digests,
    )
    if mismatches:
        raise ValueError("freeze marker mismatch: " + ", ".join(mismatches))
    try:
        marker_data = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("freeze marker is unreadable or invalid JSON") from exc
    if marker_data.get("git_commit") != current_commit:
        raise ValueError("freeze marker git_commit mismatch")

    test_digest = _test_rows_sha256(rows)
    corpus_digest = corpus_sha256(rows)
    marker_digest = file_sha256(marker_path)
    claim_directory.mkdir(parents=True, exist_ok=True)
    claim_path = claim_directory / f"test-consumed-{test_digest}.json"
    try:
        with claim_path.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(
                {
                    "test_rows_sha256": test_digest,
                    "corpus_sha256": corpus_digest,
                    "freeze_marker_sha256": marker_digest,
                    "git_commit": current_commit,
                    "consumed_at": datetime.now(timezone.utc).isoformat(),
                },
                stream,
                sort_keys=True,
                indent=2,
            )
            stream.write("\n")
    except FileExistsError as exc:
        raise ValueError("TEST rows already have a consumed claim") from exc
    return VerifiedTestExecution(test_digest, corpus_digest, marker_digest, _AUTHORITY)


class ExecutionContextTests(unittest.TestCase):
    def test_test_context_binds_test_rows_and_whole_corpus(self):
        from model import Catalog
        from score import score_catalog

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker_path = root / "marker.json"
            marker_path.write_text('{"git_commit":"commit"}', encoding="utf-8")
            rows = [
                {"id": "test", "split": "test", "term": "synthetic"},
                {"id": "dev", "split": "dev", "term": "development"},
            ]
            with patch("test_execution.verify_marker", return_value=[]):
                context = authorize_test_execution(
                    marker_path, rows, {}, {}, root, {}, "commit", root / "claims"
                )
            changed_dev = [dict(rows[0]), dict(rows[1], term="changed dev")]
            with self.assertRaisesRegex(ValueError, "verified claimed execution"):
                score_catalog(
                    Catalog("synthetic", "1", ()),
                    changed_dev,
                    "test",
                    test_context=context,
                )
            changed_test = [dict(rows[0], term="changed test"), dict(rows[1])]
            with self.assertRaisesRegex(ValueError, "verified claimed execution"):
                score_catalog(
                    Catalog("synthetic", "1", ()),
                    changed_test,
                    "test",
                    test_context=context,
                )
