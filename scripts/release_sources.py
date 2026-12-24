"""Download and verify the source archives listed in the PyAV release manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen


def checked_bytes(data: bytes, expected_sha256: str, filename: str) -> bytes:
    if expected_sha256 == "UNRESOLVED":
        raise ValueError(f"{filename}: source hash is unresolved")
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected_sha256:
        raise ValueError(
            f"{filename}: SHA-256 mismatch (expected {expected_sha256}, got {actual})"
        )
    return data


def download_sources(manifest_path: Path, output_dir: Path) -> list[Path]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    archives = manifest["source_archives"]
    for archive in archives:
        filename = archive["filename"]
        if not filename or Path(filename).name != filename:
            raise ValueError(f"unsafe source filename: {filename}")
        if archive.get("sha256") == "UNRESOLVED":
            raise ValueError(f"{archive['name']}: source hash is unresolved")
        expected_sha256 = archive.get("sha256", "")
        if len(expected_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in expected_sha256
        ):
            raise ValueError(f"{archive['name']}: source hash is unresolved or invalid")
        url = archive.get("url", "")
        if urlsplit(url).scheme != "https" or not urlsplit(url).netloc:
            raise ValueError(
                f"{archive['name']}: source URL is unresolved or not HTTPS"
            )
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for archive in archives:
        filename = archive["filename"]
        with urlopen(archive["url"], timeout=120) as response:
            content = checked_bytes(response.read(), archive["sha256"], filename)
        destination = output_dir / filename
        destination.write_bytes(content)
        written.append(destination)
    return written


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    manifest = (
        Path(__file__).resolve().parents[1]
        / "third_party/pyav-19.1.0-win_amd64/manifest.json"
    )
    paths = download_sources(manifest, args.output_directory)
    print(f"Verified and wrote {len(paths)} source archives to {args.output_directory}")


if __name__ == "__main__":
    main()
