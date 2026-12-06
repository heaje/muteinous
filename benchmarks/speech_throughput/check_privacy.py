"""Narrow privacy backstop for harness-owned files; not a comprehensive scanner."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

DRIVE_PATH = re.compile(rb"(?<![A-Za-z0-9+.-])[A-Za-z]:(?:/|\\\\)")


def match_counts(content: bytes, denied: list[bytes]) -> tuple[int, int]:
    forbidden = (
        ("C:" + chr(92) + "Users").encode(),
        ("App" + "Data").encode(),
        ("core" + "y").encode(),
    )
    deny_hits = sum(content.count(term) for term in denied)
    forbidden_hits = sum(content.count(term) for term in forbidden)
    drive_matches = list(DRIVE_PATH.finditer(content))
    windows_user_paths = list(re.finditer(re.escape(forbidden[0]), content))
    forbidden_hits += sum(
        not any(path.start() == user_path.start() for user_path in windows_user_paths)
        for path in drive_matches
    )
    return deny_hits, forbidden_hits


def files_to_check(root: Path) -> list[Path]:
    return [
        path
        for path in root.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--deny-list", type=Path, required=True)
    args = parser.parse_args()
    denied = [
        value.encode("utf-8")
        for value in args.deny_list.read_text(encoding="utf-8").splitlines()
        if value
    ]
    failures: list[tuple[str, int, int]] = []
    deny_matches = forbidden_matches = 0
    files = files_to_check(args.root)
    for path in files:
        content = path.read_bytes()
        deny_hits, forbidden_hits = match_counts(content, denied)
        deny_matches += deny_hits
        forbidden_matches += forbidden_hits
        if deny_hits or forbidden_hits:
            failures.append((path.name, deny_hits, forbidden_hits))
    if failures:
        print(
            f"FAIL files={len(failures)} deny_matches={deny_matches} "
            f"forbidden_matches={forbidden_matches}"
        )
        for name, deny_hits, forbidden_hits in failures:
            print(f"{name} deny_matches={deny_hits} forbidden_matches={forbidden_hits}")
        raise SystemExit(1)
    print(f"PASS files={len(files)} deny_matches=0 forbidden_matches=0")


if __name__ == "__main__":
    main()
