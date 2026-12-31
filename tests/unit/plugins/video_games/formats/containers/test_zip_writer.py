"""Contract tests for staged ZIP rewriting."""

import io
import struct
import zipfile
import zlib
from pathlib import Path
from typing import BinaryIO, cast

import pytest

from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers import zip_writer
from muteinous.plugins.video_games.formats.containers.zip_writer import (
    extract_entry,
    read_layout,
    write_zip,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

pytestmark = pytest.mark.portable


def _archive(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.comment = b"fixture"
        archive.writestr(
            "stored.bin", b"original stored", compress_type=zipfile.ZIP_STORED
        )
        archive.writestr(
            "compressed.bin",
            b"original compressed" * 20,
            compress_type=zipfile.ZIP_DEFLATED,
        )
        archive.writestr("folder/", b"", compress_type=zipfile.ZIP_STORED)


class _NonSeekable:
    def __init__(self, stream: io.BytesIO) -> None:
        self.stream = stream

    def write(self, data: bytes) -> int:
        return self.stream.write(data)

    def flush(self) -> None:
        self.stream.flush()

    def seekable(self) -> bool:
        return False


def _variant_archive(path: Path, variant: str, monkeypatch: pytest.MonkeyPatch) -> None:
    stream = io.BytesIO()
    target: object = _NonSeekable(stream) if variant == "descriptor" else stream
    patch_zip64 = variant in {"zip64", "zip64-extra"}
    if patch_zip64:
        monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 10)
        monkeypatch.setattr(zipfile, "ZIP_FILECOUNT_LIMIT", 1)
    with zipfile.ZipFile(cast(BinaryIO, target), "w") as archive:
        archive.comment = b"round-trip"
        for name, content, method in (
            ("replace-stored", b"old stored payload", zipfile.ZIP_STORED),
            ("replace-deflated", b"old compressed payload" * 20, zipfile.ZIP_DEFLATED),
            ("untouched", b"unchanged bytes" * 5, zipfile.ZIP_STORED),
        ):
            info = zipfile.ZipInfo(name, (2020, 2, 3, 4, 5, 6))
            info.compress_type = method
            info.comment = b"entry-comment"
            info.external_attr = 0x81A40000
            if variant == "zip64-extra":
                info.extra = b"\x34\x12\x03\x00abc"
            if variant == "local64":
                with archive.open(info, "w", force_zip64=True) as output:
                    output.write(content)
            else:
                archive.writestr(info, content)
    path.write_bytes(stream.getvalue())
    if variant == "zip64-extra":
        raw = bytearray(path.read_bytes())
        eocd = raw.rfind(b"PK\x05\x06")
        zoff = int.from_bytes(raw[eocd - 12 : eocd - 4], "little")
        cd_offset = int.from_bytes(raw[zoff + 48 : zoff + 56], "little")
        pos = cd_offset
        while raw[pos : pos + 4] == b"PK\x01\x02":
            name_len = int.from_bytes(raw[pos + 28 : pos + 30], "little")
            extra_len = int.from_bytes(raw[pos + 30 : pos + 32], "little")
            extra_start = pos + 46 + name_len
            extra = bytes(raw[extra_start : extra_start + extra_len])
            records = []
            cursor = 0
            while cursor + 4 <= len(extra):
                length = int.from_bytes(extra[cursor + 2 : cursor + 4], "little")
                records.append(extra[cursor : cursor + 4 + length])
                cursor += 4 + length
            if len(records) > 1 and int.from_bytes(records[0][:2], "little") == 1:
                raw[extra_start : extra_start + extra_len] = records[1] + records[0]
            pos += (
                46
                + name_len
                + extra_len
                + int.from_bytes(raw[pos + 32 : pos + 34], "little")
            )
        path.write_bytes(raw)


def _non_zip64_extra(extra: bytes) -> bytes:
    result = bytearray()
    pos = 0
    while len(extra) - pos >= 4:
        kind = int.from_bytes(extra[pos : pos + 2], "little")
        length = int.from_bytes(extra[pos + 2 : pos + 4], "little")
        record = extra[pos : pos + 4 + length]
        if kind != 1:
            result.extend(record)
        pos += len(record)
    return bytes(result)


@pytest.mark.parametrize(
    "variant", ["plain", "descriptor", "local64", "zip64", "zip64-extra"]
)
def test_round_trip_archive_variants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variant: str
) -> None:
    source, staged = tmp_path / "source.zip", tmp_path / "staged.zip"
    large, small = tmp_path / "large", tmp_path / "small"
    _variant_archive(source, variant, monkeypatch)
    large.write_bytes(b"replacement stored payload" * 8)
    small.write_bytes(b"tiny")
    original_layout = read_layout(source)
    original_raw = source.read_bytes()
    source_before = source.read_bytes()
    untouched = next(e for e in original_layout.entries if e.name == "untouched")
    assert (
        original_raw[untouched.start : untouched.end]
        == source.read_bytes()[untouched.start : untouched.end]
    )
    if variant == "descriptor":
        assert any(e.flags & 8 for e in original_layout.entries)
    if variant == "local64":
        local = next(e for e in original_layout.entries if e.name == "replace-stored")
        assert b"\xff\xff\xff\xff" in local.local[:30]
    if variant in {"zip64", "zip64-extra"}:
        assert original_layout.zip64
    if variant == "zip64-extra":
        first = next(e for e in original_layout.entries if e.name == "replace-stored")
        assert first.central_extra[:2] == b"\x34\x12"
        assert b"\x01\x00" in first.central_extra
    write_zip(
        source,
        staged,
        {"replace-stored": large, "replace-deflated": small},
        fingerprint=fingerprint_file(source),
    )
    with zipfile.ZipFile(source) as before, zipfile.ZipFile(staged) as after:
        assert after.comment == before.comment
        assert after.namelist() == before.namelist()
        assert after.testzip() is None
        assert after.read("replace-stored") == large.read_bytes()
        assert after.read("replace-deflated") == small.read_bytes()
        assert after.read("untouched") == b"unchanged bytes" * 5
        for old, new in zip(before.infolist(), after.infolist(), strict=True):
            assert (
                new.filename,
                new.orig_filename,
                new.date_time,
                new.comment,
                new.external_attr,
                new.compress_type,
                new.create_system,
                new.create_version,
                new.extract_version,
                new.internal_attr,
                new.flag_bits,
                new.volume,
                new.reserved,
                _non_zip64_extra(new.extra),
            ) == (
                old.filename,
                old.orig_filename,
                old.date_time,
                old.comment,
                old.external_attr,
                old.compress_type,
                old.create_system,
                old.create_version,
                old.extract_version,
                old.internal_attr,
                old.flag_bits,
                old.volume,
                old.reserved,
                _non_zip64_extra(old.extra),
            )
    new_layout = read_layout(staged)
    new_untouched = next(e for e in new_layout.entries if e.name == "untouched")
    assert (
        original_raw[untouched.start : untouched.end]
        == staged.read_bytes()[new_untouched.start : new_untouched.end]
    )
    assert source.read_bytes() == source_before


def test_replace_keeps_unchanged_entries_and_metadata(tmp_path: Path) -> None:
    source, staged, replacement = (
        tmp_path / name for name in ("source.zip", "staged.zip", "replacement")
    )
    _archive(source)
    replacement.write_bytes(b"new, substantially larger content" * 9)
    before = source.read_bytes()
    result = write_zip(
        source,
        staged,
        {"stored.bin": replacement},
        fingerprint=fingerprint_file(source),
    )
    assert result == fingerprint_file(staged)
    assert source.read_bytes() == before
    with zipfile.ZipFile(staged) as archive:
        assert archive.comment == b"fixture"
        assert archive.namelist() == ["stored.bin", "compressed.bin", "folder/"]
        assert archive.read("stored.bin") == replacement.read_bytes()
        assert archive.read("compressed.bin") == b"original compressed" * 20
        assert archive.testzip() is None


def test_extract_entry_returns_fingerprint(tmp_path: Path) -> None:
    source, output = tmp_path / "source.zip", tmp_path / "output"
    _archive(source)
    layout = read_layout(source)
    assert extract_entry(source, layout, "compressed.bin", output) == fingerprint_file(
        _write_expected(tmp_path)
    )
    assert output.read_bytes() == b"original compressed" * 20


def _write_expected(path: Path) -> Path:
    expected = path / "expected"
    expected.write_bytes(b"original compressed" * 20)
    return expected


def test_extract_crc_failure_removes_destination(tmp_path: Path) -> None:
    source, output = tmp_path / "source.zip", tmp_path / "output"
    _archive(source)
    layout = read_layout(source)
    entry = layout.entries[0]
    raw = bytearray(source.read_bytes())
    raw[entry.data] ^= 1
    source.write_bytes(raw)
    with pytest.raises(MalformedFormat):
        extract_entry(source, layout, entry.name, output)
    assert not output.exists()


def test_replace_deflated_and_extract_stored(tmp_path: Path) -> None:
    source, staged, replacement, output = (
        tmp_path / name
        for name in ("source.zip", "staged.zip", "replacement", "output")
    )
    _archive(source)
    replacement.write_bytes(b"x" * 7)
    layout = read_layout(source)
    extract_entry(source, layout, "stored.bin", output)
    assert output.read_bytes() == b"original stored"
    write_zip(
        source,
        staged,
        {"compressed.bin": replacement},
        fingerprint=fingerprint_file(source),
    )
    with zipfile.ZipFile(staged) as archive:
        assert archive.read("compressed.bin") == b"x" * 7
        assert archive.testzip() is None


def test_stale_and_cancelled_leave_no_staged_file(tmp_path: Path) -> None:
    source, staged, replacement = (
        tmp_path / name for name in ("source.zip", "staged.zip", "replacement")
    )
    _archive(source)
    replacement.write_bytes(b"new")
    with pytest.raises(StaleSourceEvidenceError):
        write_zip(
            source,
            staged,
            {"stored.bin": replacement},
            fingerprint=SourceFingerprint("blake3:stale"),
        )
    with pytest.raises(ReadCancelled):
        write_zip(
            source,
            staged,
            {"stored.bin": replacement},
            fingerprint=fingerprint_file(source),
            cancelled=lambda: True,
        )
    assert not staged.exists()


@pytest.mark.parametrize("kind", ["copy", "compressed", "central"])
def test_verification_rejects_corrupt_staged_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    source, staged, replacement = (
        tmp_path / name for name in ("source.zip", "staged.zip", "replacement")
    )
    _archive(source)
    replacement.write_bytes(b"replacement data" * 3)
    original_copy = zip_writer._copy
    original_compress = zip_writer._compress_into
    original_values = zip_writer._patch_central
    if kind == "copy":

        def corrupt_copy(
            src: object, dst: object, start: int, end: int, cancelled: object
        ) -> None:
            original_copy(src, dst, start, end, cancelled)  # type: ignore[arg-type]
            position = dst.tell() - 1  # type: ignore[attr-defined]
            dst.seek(position)  # type: ignore[attr-defined]
            dst.write(b"!")  # type: ignore[attr-defined]
            dst.seek(0, io.SEEK_END)  # type: ignore[attr-defined]

        monkeypatch.setattr(zip_writer, "_copy", corrupt_copy)
    elif kind == "compressed":

        def corrupt_compress(
            src: object, dst: object, method: int, flags: int, cancelled: object
        ) -> tuple[int, int, int]:
            result = original_compress(src, dst, method, flags, cancelled)  # type: ignore[arg-type]
            pos = dst.tell() - 1  # type: ignore[attr-defined]
            dst.seek(pos)  # type: ignore[attr-defined]
            dst.write(b"!")  # type: ignore[attr-defined]
            dst.seek(0, io.SEEK_END)  # type: ignore[attr-defined]
            return result

        monkeypatch.setattr(zip_writer, "_compress_into", corrupt_compress)
    else:

        def corrupt_values(
            record: bytearray, name_length: int, values: tuple[int, int, int]
        ) -> None:
            original_values(record, name_length, values)
            record[38] ^= 1

        monkeypatch.setattr(zip_writer, "_patch_central", corrupt_values)
    with pytest.raises(MalformedFormat):
        write_zip(
            source,
            staged,
            {"stored.bin": replacement},
            fingerprint=fingerprint_file(source),
        )
    assert not staged.exists()


@pytest.mark.parametrize("mutation", ["trailing", "prefix", "disk"])
def test_layout_refuses_invalid_archive_shapes(tmp_path: Path, mutation: str) -> None:
    source = tmp_path / "source.zip"
    _archive(source)
    data = bytearray(source.read_bytes())
    if mutation == "trailing":
        data.extend(b"tail")
    elif mutation == "prefix":
        data[:0] = b"prefix"
    else:
        eocd = data.rfind(b"PK\x05\x06")
        data[eocd + 4] = 1
    source.write_bytes(data)
    with pytest.raises((MalformedFormat, UnsupportedFormat)):
        read_layout(source)


def test_empty_replacements_are_refused(tmp_path: Path) -> None:
    source, staged = tmp_path / "source.zip", tmp_path / "staged.zip"
    _archive(source)
    with pytest.raises(UnsupportedFormat):
        write_zip(source, staged, {}, fingerprint=fingerprint_file(source))
    assert not staged.exists()


@pytest.mark.parametrize(
    ("name", "unicode_extra"),
    [("aaa\\bbb.wav", False), ("plain.wav", True)],
)
def test_backslash_name_and_matching_unicode_path_rewrite(
    tmp_path: Path, name: str, unicode_extra: bool
) -> None:
    source, staged, replacement = (
        tmp_path / item for item in ("source.zip", "staged.zip", "replacement")
    )
    stored_name = "aaa_bbb.wav" if name == "aaa\\bbb.wav" else name
    info = zipfile.ZipInfo(stored_name, (2020, 2, 3, 4, 5, 6))
    if unicode_extra:
        encoded = stored_name.encode("utf-8")
        body = b"\x01" + struct.pack("<I", zlib.crc32(encoded)) + encoded
        info.extra = struct.pack("<HH", 0x7075, len(body)) + body
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr(info, b"before")
    if name == "aaa\\bbb.wav":
        source.write_bytes(source.read_bytes().replace(b"aaa_bbb.wav", b"aaa\\bbb.wav"))
    original = source.read_bytes()
    layout = read_layout(source)
    assert layout.entries[0].name == name
    raw_name = layout.entries[0].raw_name
    replacement.write_bytes(b"after")
    write_zip(source, staged, {name: replacement}, fingerprint=fingerprint_file(source))
    output_layout = read_layout(staged)
    assert output_layout.entries[0].name == name
    assert output_layout.entries[0].raw_name == raw_name
    assert staged.read_bytes().count(raw_name) >= 2
    assert source.read_bytes() == original
    with zipfile.ZipFile(staged) as archive:
        assert archive.read(archive.infolist()[0]) == b"after"


def test_target_with_unreproducible_flag_is_refused(tmp_path: Path) -> None:
    source, staged, replacement = (
        tmp_path / item for item in ("source.zip", "staged.zip", "replacement")
    )
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("target", b"before")
    raw = bytearray(source.read_bytes())
    layout = read_layout(source)
    local = layout.entries[0].start
    central = raw.find(b"PK\x01\x02")
    local_flags = int.from_bytes(raw[local + 6 : local + 8], "little") | 0x10
    central_flags = int.from_bytes(raw[central + 8 : central + 10], "little") | 0x10
    raw[local + 6 : local + 8] = local_flags.to_bytes(2, "little")
    raw[central + 8 : central + 10] = central_flags.to_bytes(2, "little")
    source.write_bytes(raw)
    replacement.write_bytes(b"after")
    with pytest.raises(
        UnsupportedFormat, match="ZIP entry uses features that cannot be reproduced"
    ):
        write_zip(
            source,
            staged,
            {"target": replacement},
            fingerprint=fingerprint_file(source),
        )
    assert not staged.exists()


def _central_records(raw: bytearray, cd_offset: int) -> list[tuple[int, int]]:
    records: list[tuple[int, int]] = []
    pos = cd_offset
    while raw[pos : pos + 4] == b"PK\x01\x02":
        name_len = int.from_bytes(raw[pos + 28 : pos + 30], "little")
        extra_len = int.from_bytes(raw[pos + 30 : pos + 32], "little")
        comment_len = int.from_bytes(raw[pos + 32 : pos + 34], "little")
        size = 46 + name_len + extra_len + comment_len
        records.append((pos, size))
        pos += size
    return records


def test_central_order_differs_from_physical_and_is_preserved(tmp_path: Path) -> None:
    source, staged, replacement = (
        tmp_path / name for name in ("source.zip", "staged.zip", "replacement")
    )
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("first", b"first")
        archive.writestr("other", b"second")
    raw = bytearray(source.read_bytes())
    eocd = raw.rfind(b"PK\x05\x06")
    records = _central_records(
        raw, int.from_bytes(raw[eocd + 16 : eocd + 20], "little")
    )
    first, second = records
    left = bytes(raw[first[0] : first[0] + first[1]])
    right = bytes(raw[second[0] : second[0] + second[1]])
    raw[first[0] : first[0] + first[1]] = right
    raw[second[0] : second[0] + second[1]] = left
    source.write_bytes(raw)
    replacement.write_bytes(b"changed")
    before = read_layout(source)
    write_zip(
        source, staged, {"first": replacement}, fingerprint=fingerprint_file(source)
    )
    after = read_layout(staged)
    assert [before.entries[i].name for i in before.central_order] == [
        after.entries[i].name for i in after.central_order
    ]
    assert [entry.name for entry in before.entries] == [
        entry.name for entry in after.entries
    ]


def _mutate_refusal_archive(source: Path, kind: str) -> None:
    if kind in {"duplicate", "case-colliding", "signed"}:
        with zipfile.ZipFile(source, "w") as archive:
            if kind == "duplicate":
                archive.writestr("same", b"a")
                archive.writestr("same", b"b")
            elif kind == "case-colliding":
                archive.writestr("Name", b"a")
                archive.writestr("name", b"b")
            else:
                archive.writestr("META-INF/X.SF", b"signature")
                archive.writestr("target", b"data")
        return
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("target", b"first", compress_type=zipfile.ZIP_STORED)
        archive.writestr("other", b"second", compress_type=zipfile.ZIP_STORED)
    raw = bytearray(source.read_bytes())
    eocd = raw.rfind(b"PK\x05\x06")
    cd = int.from_bytes(raw[eocd + 16 : eocd + 20], "little")
    entries = read_layout(source).entries
    if kind == "prefix":
        raw[:0] = b"prefix"
    elif kind == "trailing":
        raw.extend(b"trailing")
    elif kind == "spanned":
        raw[eocd + 4] = 1
    elif kind == "local-name":
        raw[entries[0].start + 30] ^= 1
    elif kind == "local-patched":
        local_flags = int.from_bytes(
            raw[entries[0].start + 6 : entries[0].start + 8], "little"
        )
        raw[entries[0].start + 6 : entries[0].start + 8] = (
            local_flags | 0x20
        ).to_bytes(2, "little")
    elif kind == "encrypted":
        raw[entries[0].start + 6 : entries[0].start + 8] = b"\x01\x00"
        raw[cd + 8 : cd + 10] = b"\x01\x00"
    elif kind == "bzip2":
        method = zipfile.ZIP_BZIP2.to_bytes(2, "little")
        raw[entries[0].start + 8 : entries[0].start + 10] = method
        raw[cd + 10 : cd + 12] = method
    elif kind == "gap":
        insertion = entries[1].start
        raw[insertion:insertion] = b"junk"
        eocd += 4
        cd += 4
        for record_pos, _ in _central_records(raw, cd):
            offset = int.from_bytes(raw[record_pos + 42 : record_pos + 46], "little")
            if offset >= insertion:
                raw[record_pos + 42 : record_pos + 46] = (offset + 4).to_bytes(
                    4, "little"
                )
        raw[eocd + 16 : eocd + 20] = cd.to_bytes(4, "little")
    elif kind == "cd-gap":
        raw[cd:cd] = b"junk"
        raw[eocd + 16 : eocd + 20] = (cd + 4).to_bytes(4, "little")
    source.write_bytes(raw)


@pytest.mark.parametrize(
    "kind",
    [
        "encrypted",
        "bzip2",
        "duplicate",
        "case-colliding",
        "prefix",
        "trailing",
        "gap",
        "cd-gap",
        "spanned",
        "signed",
        "local-name",
        "local-patched",
    ],
)
def test_write_refuses_unsupported_archive(tmp_path: Path, kind: str) -> None:
    source, staged, replacement = (
        tmp_path / name for name in ("source.zip", "staged.zip", "replacement")
    )
    _mutate_refusal_archive(source, kind)
    replacement.write_bytes(b"replacement")
    target_name = "Name" if kind == "case-colliding" else "target"
    with pytest.raises((MalformedFormat, UnsupportedFormat)):
        write_zip(
            source,
            staged,
            {target_name: replacement},
            fingerprint=fingerprint_file(source),
        )
    assert not staged.exists()
