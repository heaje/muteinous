"""Fetch and verify the pinned public oozextract vectors."""

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = (
    "https://raw.githubusercontent.com/lvlvllvlvllvlvl/oozextract/"
    "f78768845bde41a7c528815e57660d5c5ceec369/"
)


def main():
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((ROOT / "vectors.json").read_text())
    for vector in manifest:
        for key, size_key, hash_key, upstream in (
            ("compressed", "compressed_size", "compressed_sha256", "testdata"),
            ("expected", "expected_size", "expected_sha256", "verify"),
        ):
            path = destination / vector[key]
            if not path.exists():
                relative = f"{upstream}/{vector[key]}"
                with urllib.request.urlopen(BASE + relative, timeout=60) as response:
                    path.write_bytes(response.read())
            content = path.read_bytes()
            if len(content) != vector[size_key]:
                raise ValueError(f"{path.name}: size mismatch")
            if hashlib.sha256(content).hexdigest() != vector[hash_key]:
                raise ValueError(f"{path.name}: SHA-256 mismatch")
    print(f"verified {len(manifest)} vectors")


if __name__ == "__main__":
    main()
