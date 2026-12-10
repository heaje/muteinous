"""Explicitly bind a legacy words.json using its sibling metrics.json."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def bind(book: Path, words_json: Path, output: Path) -> None:
    if output.resolve() in {book.resolve(), words_json.resolve()}:
        raise ValueError("output must differ from the book and legacy words.json")
    if output.exists():
        raise FileExistsError(output)
    source_hash = _hash(book)
    analysis = json.loads(words_json.read_text(encoding="utf-8"))
    metrics = json.loads(
        words_json.with_name("metrics.json").read_text(encoding="utf-8")
    )
    metrics_hash = metrics.get("source_before", {}).get("sha256")
    if metrics_hash != source_hash:
        raise ValueError("sibling metrics.json source hash does not match the book")
    if analysis.get("source_sha256") not in (None, source_hash):
        raise ValueError("words.json is already bound to a different source")
    analysis["source_sha256"] = source_hash
    analysis.setdefault("pipeline_signature", metrics.get("pipeline_signature"))
    with output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(analysis, ensure_ascii=True, indent=2))
    if _hash(book) != source_hash:
        output.unlink(missing_ok=True)
        raise ValueError("book changed while binding legacy words.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--book", required=True, type=Path)
    parser.add_argument("--words-json", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    bind(args.book, args.words_json, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
