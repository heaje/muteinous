"""Check harness-owned files without displaying any matched content."""

from __future__ import annotations

import argparse
from pathlib import Path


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
    forbidden = (
        ("C:" + chr(92) + "Users").encode(),
        ("App" + "Data").encode(),
        ("core" + "y").encode(),
    )
    failures: list[tuple[str, int, int]] = []
    deny_matches = forbidden_matches = 0
    files = files_to_check(args.root)
    for path in files:
        content = path.read_bytes()
        deny_hits = sum(content.count(term) for term in denied)
        forbidden_hits = sum(content.count(term) for term in forbidden)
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
