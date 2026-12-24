"""Build PyAV release notices from hash-pinned source material."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from urllib.request import urlopen


def valid_sha256(expected_sha256: str, source: str) -> None:
    if len(expected_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in expected_sha256
    ):
        raise ValueError(f"{source}: SHA-256 is unresolved or invalid")


def checked_bytes(data: bytes, expected_sha256: str, filename: str) -> bytes:
    valid_sha256(expected_sha256, filename)
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected_sha256:
        raise ValueError(
            f"{filename}: SHA-256 mismatch (expected {expected_sha256}, got {actual})"
        )
    return data


def download_sources(
    manifest_path: Path, output_dir: Path, cache_dir: Path | None = None
) -> list[Path]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    archives = manifest["source_archives"]
    for archive in archives:
        filename = archive["filename"]
        if not filename or Path(filename).name != filename:
            raise ValueError(f"unsafe source filename: {filename}")
        expected_sha256 = archive.get("sha256", "")
        valid_sha256(expected_sha256, archive["name"])
        url = archive.get("url", "")
        if urlsplit(url).scheme != "https" or not urlsplit(url).netloc:
            raise ValueError(
                f"{archive['name']}: source URL is unresolved or not HTTPS"
            )
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for archive in archives:
        filename = archive["filename"]
        destination = output_dir / filename
        if destination.exists():
            if not destination.is_file():
                raise ValueError(f"{filename}: existing archive path is not a file")
            checked_bytes(destination.read_bytes(), archive["sha256"], filename)
            written.append(destination)
            continue
        cached = cache_dir / filename if cache_dir is not None else None
        if cached is not None and cached.is_file():
            content = checked_bytes(cached.read_bytes(), archive["sha256"], filename)
        else:
            with urlopen(archive["url"], timeout=120) as response:
                content = checked_bytes(response.read(), archive["sha256"], filename)
        destination.write_bytes(content)
        written.append(destination)
    return written


def safe_output_path(root: Path, relative_path: str) -> Path:
    if (
        not relative_path
        or "\\" in relative_path
        or ":" in relative_path
        or relative_path.startswith("/")
    ):
        raise ValueError(f"unsafe output path: {relative_path}")
    parts = relative_path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError(f"unsafe output path: {relative_path}")
    relative = PurePosixPath(relative_path)
    root_resolved = root.resolve()
    destination = root.joinpath(*relative.parts)
    if destination.resolve().is_relative_to(root_resolved) is False:
        raise ValueError(f"unsafe output path: {relative_path}")
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"unsafe output path: {relative_path}")
    return destination


def archive_member(archive_path: Path, member_name: str, label: str) -> bytes:
    with tarfile.open(archive_path, mode="r:*") as archive:
        matches = [
            member
            for member in archive.getmembers()
            if member.name == member_name and member.isfile()
        ]
        if len(matches) != 1:
            raise ValueError(
                f"{label}: expected one archive member {member_name!r}, "
                f"found {len(matches)}"
            )
        stream = archive.extractfile(matches[0])
        if stream is None:
            raise ValueError(f"{label}: cannot read archive member {member_name!r}")
        return stream.read()


NOTICE_MARKERS = re.compile(
    rb"copyright|\(c\)|\xc2\xa9|licen[cs]e|permission|redistribut|"
    rb"public[ \t-]+domain|spdx",
    re.IGNORECASE,
)


def _comment_blocks(
    source: bytes, suffix: str, *, include_all: bool = False
) -> list[bytes]:
    data = source.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    blocks: list[bytes] = []
    index = 0
    line_start = 0
    quote: int | None = None
    escaped = False
    asm = suffix.lower() == ".asm"
    length = len(data)

    while index < length:
        character = data[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif character == ord("\\"):
                escaped = True
            elif character == quote:
                quote = None
            if character == ord("\n"):
                line_start = index + 1
            index += 1
            continue

        if character in (ord('"'), ord("'")):
            quote = character
            index += 1
            continue

        if data.startswith(b"/*", index):
            end = data.find(b"*/", index + 2)
            if end < 0:
                raise ValueError("unterminated block comment in listed header")
            end += 2
            block = data[index:end]
            if include_all or NOTICE_MARKERS.search(block):
                blocks.append(block.rstrip(b"\n"))
            index = end
            line_start = data.rfind(b"\n", 0, index) + 1
            continue

        delimiter: bytes | None = None
        if data.startswith(b"//", index):
            delimiter = b"//"
        elif asm and character == ord(";"):
            delimiter = b";"
        elif character == ord("#") and not data[line_start:index].strip():
            delimiter = b"#"

        if delimiter is not None:
            start = line_start if not data[line_start:index].strip() else index
            end = data.find(b"\n", index)
            end = length if end < 0 else end
            while end < length:
                next_start = end + 1
                next_end = data.find(b"\n", next_start)
                next_end = length if next_end < 0 else next_end
                if re.match(
                    rb"^[ \t]*" + re.escape(delimiter), data[next_start:next_end]
                ):
                    end = next_end
                else:
                    break
            block = data[start:end]
            if include_all or NOTICE_MARKERS.search(block):
                blocks.append(block.rstrip(b"\n"))
            index = end
            line_start = data.rfind(b"\n", 0, index) + 1
            continue

        if character == ord("\n"):
            line_start = index + 1
        index += 1

    return blocks


def _source_bytes(
    source: dict[str, str],
    archive_paths: dict[str, Path],
    label: str,
) -> bytes:
    if "archive" in source:
        archive_name = source["archive"]
        try:
            archive_path = archive_paths[archive_name]
        except KeyError as error:
            raise ValueError(
                f"{label}: unknown source archive {archive_name}"
            ) from error
        return archive_member(archive_path, source["member"], label)

    url = source.get("url", "")
    if urlsplit(url).scheme != "https" or not urlsplit(url).netloc:
        raise ValueError(f"{label}: source URL must use HTTPS")
    expected_sha256 = source.get("sha256", "")
    valid_sha256(expected_sha256, label)
    with urlopen(url, timeout=120) as response:
        return checked_bytes(response.read(), expected_sha256, label)


def generate_notices(
    manifest_path: Path, output_dir: Path, archive_dir: Path
) -> list[Path]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    archive_paths = {
        archive["name"]: archive_dir / archive["filename"]
        for archive in manifest["source_archives"]
    }
    archive_hashes = {
        archive["name"]: archive["sha256"] for archive in manifest["source_archives"]
    }
    for archive_name, archive_path in archive_paths.items():
        checked_bytes(
            archive_path.read_bytes(),
            archive_hashes[archive_name],
            archive_path.name,
        )
    notice_root = output_dir / "notices"
    notice_root.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for item in manifest["notice_outputs"]:
        relative_path = item["path"]
        destination = safe_output_path(notice_root, relative_path)
        source = item["source"]
        if "repository_file" in source:
            repository_source = safe_output_path(
                manifest_path.parent, source["repository_file"]
            )
            data = repository_source.read_bytes()
            checked_bytes(data, source["sha256"], relative_path)
        else:
            data = _source_bytes(source, archive_paths, relative_path)
            if "sha256" in source:
                checked_bytes(data, source["sha256"], relative_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        written.append(destination)

    header = manifest["header_notices"]
    sections: list[bytes] = []
    for item in header["files"]:
        package = item["package"]
        member_path = item["path"]
        source = _source_bytes(
            {"archive": item["archive"], "member": item["member"]},
            archive_paths,
            f"{package}: {member_path}",
        )
        all_blocks = _comment_blocks(
            source, PurePosixPath(member_path).suffix, include_all=True
        )
        additional_indices = set(item.get("additional_comment_indices", []))
        blocks = [
            block
            for index, block in enumerate(all_blocks)
            if NOTICE_MARKERS.search(block) or index in additional_indices
        ]
        if not any(NOTICE_MARKERS.search(block) for block in blocks):
            raise ValueError(f"{package}: {member_path}: no rights notice comment")
        section = [f"===== {package}: {member_path} =====".encode()]
        section.extend(blocks)
        sections.append(b"\n\n".join(section))

    header_data = b"\n\n".join(sections) + b"\n"
    checked_bytes(header_data, header["sha256"], "licenses/THIRD-PARTY-HEADERS.txt")
    header_path = safe_output_path(notice_root, header["path"])
    header_path.parent.mkdir(parents=True, exist_ok=True)
    header_path.write_bytes(header_data)
    written.append(header_path)
    return written


def build_release_material(
    manifest_path: Path, output_dir: Path, cache_dir: Path | None = None
) -> list[Path]:
    archives = download_sources(manifest_path, output_dir, cache_dir)
    notices = generate_notices(manifest_path, output_dir, output_dir)
    return [*archives, *notices]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output_directory", type=Path)
    parser.add_argument("--archive-cache-dir", type=Path)
    args = parser.parse_args()
    manifest = (
        Path(__file__).resolve().parents[1]
        / "third_party/pyav-19.1.0-win_amd64/manifest.json"
    )
    paths = build_release_material(
        manifest, args.output_directory, args.archive_cache_dir
    )
    print(f"Verified and wrote {len(paths)} release inputs to {args.output_directory}")


if __name__ == "__main__":
    main()
