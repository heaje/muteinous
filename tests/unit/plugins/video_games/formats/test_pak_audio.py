from __future__ import annotations

import errno
import io
import struct
import sys
import tempfile
from types import ModuleType
from typing import BinaryIO, cast

import pytest

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.limits import LIMIT_RANGES, AudioLimits
from muteinous.infrastructure.storage._filesystem import InsufficientSpace
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.pak import (
    PakSound,
    check_pak_key,
    pak_format,
)
from muteinous.plugins.video_games.formats.audio.sead import sead_format
from muteinous.plugins.video_games.formats.containers import pak as pak_module
from muteinous.plugins.video_games.formats.containers.compression import decode_block
from muteinous.plugins.video_games.formats.errors import UnsupportedFormat
from tests.support.audio_banks import sead_bank
from tests.support.pak import (
    PakFixtureEntry,
    build_pak,
    build_v11_pak,
    build_v11_pak_many,
)


def _format() -> AudioFormat:
    def open_audio(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("listing must not open an inner decoder")

    return AudioFormat(
        "synthetic",
        frozenset({".aud"}),
        3,
        lambda head: head.startswith(b"AUD"),
        open_audio,  # type: ignore[arg-type]
    )


def test_entry_only_encrypted_audio_requires_verified_key() -> None:
    key = bytes(range(32))
    packed = build_pak(
        (PakFixtureEntry("folder/voice.aud", b"AUDsynthetic sound", encrypted=True),),
        key=key,
    )
    fmt = pak_format((_format(),), archive_key=ArchiveKey(key))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(packed), len(packed))
    assert [sound.key for sound in listing.sounds] == ["folder/voice.aud"]
    assert not listing.problems

    wrong = pak_format((_format(),), archive_key=ArchiveKey(bytes(reversed(key))))
    assert wrong.sounds is not None
    refused = wrong.sounds(io.BytesIO(packed), len(packed))
    assert not refused.sounds
    assert refused.problems
    assert "voice.aud" in refused.problems[0].key
    assert key.hex() not in str(refused.problems[0].error)


def test_pak_reusable_validates_encrypted_index_key() -> None:
    key = bytes(range(32))
    packed = build_pak(
        (PakFixtureEntry("folder/voice.aud", b"AUDsound"),),
        key=key,
        encrypted_index=True,
    )
    no_key = pak_format((_format(),))
    assert no_key.reusable is not None
    assert not no_key.reusable(io.BytesIO(packed), len(packed))

    correct = pak_format((_format(),), archive_key=ArchiveKey(key))
    assert correct.reusable is not None
    assert correct.reusable(io.BytesIO(packed), len(packed))

    wrong = pak_format((_format(),), archive_key=ArchiveKey(bytes(reversed(key))))
    assert wrong.reusable is not None
    assert not wrong.reusable(io.BytesIO(packed), len(packed))


def test_unsupported_encrypted_entry_does_not_hide_plain_audio() -> None:
    key = bytes(range(32))
    packed = build_v11_pak_many(
        (
            PakFixtureEntry("unsupported.bin", b"opaque", "Oodle", 0, encrypted=True),
            PakFixtureEntry("folder/voice.aud", b"AUDplain sound"),
        ),
        key=key,
    )
    fmt = pak_format((_format(),), archive_key=ArchiveKey(key))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(packed), len(packed))
    assert [sound.key for sound in listing.sounds] == ["folder/voice.aud"]


@pytest.mark.parametrize(
    ("path", "problem_key"),
    (("voice.aud", "voice.aud"), ("opaque.bin", "")),
)
def test_intact_foreign_zlib_is_reported_unsupported(
    path: str, problem_key: str
) -> None:
    packed = build_pak(
        (
            PakFixtureEntry(
                path,
                b"synthetic unrelated bytes",
                "Zlib",
                compressor=lambda _part: b"foreign synthetic block",
            ),
        )
    )
    fmt = pak_format((_format(),))
    assert fmt.sounds is not None

    listing = fmt.sounds(io.BytesIO(packed), len(packed))

    problem = next(item for item in listing.problems if item.key == problem_key)
    assert isinstance(problem.error, UnsupportedFormat)
    assert "intact pak entry data is not Zlib" in str(problem.error)


def test_key_verification_prioritizes_recognizable_entry_over_many_opaque_entries() -> (
    None
):
    key = bytes(range(32))
    entries = tuple(
        PakFixtureEntry(f"opaque/{index}.bin", b"opaque", encrypted=True)
        for index in range(40)
    ) + (PakFixtureEntry("audio/voice.aud", b"AUDproof", encrypted=True),)
    packed = build_pak(entries, key=key)
    fmt = pak_format((_format(),), archive_key=ArchiveKey(key))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(packed), len(packed))
    assert [sound.key for sound in listing.sounds] == ["audio/voice.aud"]


def test_unsupported_compressed_entries_do_not_consume_key_test_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def decode(
        method: str, data: bytes, expected: int, prefix: int | None = None
    ) -> bytes:
        if method == "Oodle":
            raise UnsupportedFormat("synthetic decoder unavailable")
        return decode_block(method, data, expected, prefix)

    monkeypatch.setattr(pak_module, "decode_block", decode)
    key = bytes(range(32))
    entries = tuple(
        PakFixtureEntry(
            f"opaque/{index}.bin",
            b"opaque encrypted block",
            "Oodle",
            encrypted=True,
        )
        for index in range(40)
    ) + (
        PakFixtureEntry(
            "audio/voice.aud",
            b"AUDcompressed proof",
            "Zlib",
            0,
            encrypted=True,
        ),
    )
    packed = build_v11_pak_many(entries, key=key)
    fmt = pak_format((_format(),), archive_key=ArchiveKey(key))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(packed), len(packed))
    assert [sound.key for sound in listing.sounds] == ["audio/voice.aud"]


def test_pak_format_lists_audio_by_content_and_preserves_entry_identity() -> None:
    data = b"AUDsynthetic sound"
    packed = build_pak((PakFixtureEntry("folder/voice.aud", data),), version=5)
    stream = io.BytesIO(packed)
    fmt = pak_format((_format(),))

    assert fmt.sounds is not None
    listing = fmt.sounds(stream, len(packed))

    assert len(listing.sounds) == 1
    sound = listing.sounds[0]
    assert isinstance(sound, PakSound)
    assert sound.key == "folder/voice.aud"
    assert sound.offset == 0
    assert sound.size == len(packed)
    assert not sound.extents


def test_v11_compressed_audio_listing_and_copy_work_without_hash_on_head() -> None:
    content = b"AUD" + b"short payload" * 4
    packed = build_v11_pak("voice.raw", content, method="Zlib", block_size=5)
    stream = io.BytesIO(packed)
    fmt = pak_format((_format(),))
    assert fmt.sounds is not None

    listing = fmt.sounds(stream, len(packed))
    assert len(listing.sounds) == 1
    sound = listing.sounds[0]
    output = io.BytesIO()
    assert fmt.copy_entry is not None
    fmt.copy_entry(stream, sound, output.write)

    assert output.getvalue() == content


def _oodle_block(block: bytes) -> bytes:
    """A synthetic block: a Kraken stream header, then the bytes unchanged."""
    return b"\x8c\x06" + block


def _fake_oodle(monkeypatch: pytest.MonkeyPatch) -> None:
    module = ModuleType("muteinous_oozextract")
    module.decompress = lambda data, _expected: data[2:]  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)


def test_custom_flag_before_version_8_reads_oodle_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_oodle(monkeypatch)
    key = bytes(range(32))
    content = b"AUDsynthetic sound in several blocks"
    packed = build_pak(
        (
            PakFixtureEntry(
                "folder/voice.aud", content, "Oodle", 8, compressor=_oodle_block
            ),
        ),
        version=4,
        key=key,
        encrypted_index=True,
    )
    stream = io.BytesIO(packed)
    fmt = pak_format((_format(),), archive_key=ArchiveKey(key))
    assert fmt.sounds is not None and fmt.copy_entry is not None

    listing = fmt.sounds(stream, len(packed))

    assert not listing.problems
    assert [sound.key for sound in listing.sounds] == ["folder/voice.aud"]
    output = io.BytesIO()
    fmt.copy_entry(stream, listing.sounds[0], output.write)
    assert output.getvalue() == content


def test_custom_flag_without_an_oodle_header_stays_unsupported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_oodle(monkeypatch)
    packed = build_pak(
        (
            PakFixtureEntry(
                "voice.aud",
                b"AUDsound",
                "Oodle",
                compressor=lambda block: b"\x00\x06" + block,
            ),
        ),
        version=4,
    )
    fmt = pak_format((_format(),))
    assert fmt.sounds is not None

    listing = fmt.sounds(io.BytesIO(packed), len(packed))

    assert not listing.sounds
    assert isinstance(listing.problems[0].error, UnsupportedFormat)
    assert "not Oodle" in str(listing.problems[0].error)


def test_absent_oodle_decoder_is_reported_before_version_8(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "muteinous_oozextract", None)
    packed = build_pak(
        tuple(
            PakFixtureEntry(path, b"AUDsound", "Oodle", compressor=_oodle_block)
            for path in ("voice.aud", "package.uasset")
        ),
        version=4,
    )
    fmt = pak_format((_format(),))
    assert fmt.sounds is not None

    listing = fmt.sounds(io.BytesIO(packed), len(packed))

    reported = {problem.key: str(problem.error) for problem in listing.problems}
    assert "muteinous-oozextract" in reported["voice.aud"]
    assert reported[""] == (
        "1 unclaimed pak entries had read errors; first: " + reported["voice.aud"]
    )


def test_custom_oodle_entries_verify_an_entry_only_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_oodle(monkeypatch)
    key = bytes(range(32))
    packed = build_pak(
        (
            PakFixtureEntry(
                "voice.aud",
                b"AUDsound",
                "Oodle",
                encrypted=True,
                compressor=_oodle_block,
            ),
        ),
        version=4,
        key=key,
    )

    def check(candidate: bytes) -> bool:
        return check_pak_key(
            io.BytesIO(packed), len(packed), ArchiveKey(candidate), (_format(),)
        )

    assert check(key)
    assert not check(bytes(reversed(key)))


def test_pak_declared_sound_size_limit_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(LIMIT_RANGES, "max_sound_bytes", (1, 100))
    packed = build_pak((PakFixtureEntry("voice.raw", b"AUD" + bytes(20)),))
    fmt = pak_format(
        (_format(),),
        AudioLimits(max_sound_bytes=8),
    )
    assert fmt.sounds is not None

    listing = fmt.sounds(io.BytesIO(packed), len(packed))

    assert not listing.sounds
    assert listing.problems


def test_embedded_sead_bank_contributes_temporary_space_estimate() -> None:
    bank = bytearray(sead_bank())
    bank.extend(bytes(8 * 1024 * 1024 - len(bank)))
    struct.pack_into("<I", bank, 0x0C, len(bank))
    uexp = b"properties" + bank + bytes.fromhex("c1832a9e")
    packed = build_pak(
        (
            PakFixtureEntry("Cooked/voice.uasset", bytes.fromhex("c1832a9e")),
            PakFixtureEntry("Cooked/voice.uexp", uexp),
        )
    )
    fmt = pak_format((sead_format(),))
    assert fmt.minimum_temporary is not None
    assert fmt.minimum_temporary(io.BytesIO(packed), len(packed)) == len(uexp)


def test_embedded_sead_spool_flush_errors_raise_insufficient_space(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = tempfile.SpooledTemporaryFile

    class FailingSpool:
        def __init__(self, max_size: int) -> None:
            self.file = cast(BinaryIO, original(max_size=max_size))

        def __enter__(self) -> FailingSpool:
            return self

        def seek(self, offset: int, whence: int = 0) -> int:
            if offset == 0:
                raise OSError(errno.ENOSPC, "synthetic disk full")
            return self.file.seek(offset, whence)

        def close(self) -> None:
            try:
                self.file.close()
            finally:
                raise OSError(errno.ENOSPC, "synthetic disk full")

        def __exit__(self, *_args: object) -> None:
            self.close()

        def write(self, data: bytes) -> int:
            return self.file.write(data)

        def tell(self) -> int:
            return self.file.tell()

    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", FailingSpool)
    bank = sead_bank(codec=1)
    uexp = b"properties" + bank + bytes.fromhex("c1832a9e")
    packed = build_pak(
        (
            PakFixtureEntry("Cooked/voice.uasset", bytes.fromhex("c1832a9e")),
            PakFixtureEntry("Cooked/voice.uexp", uexp),
        )
    )
    fmt = pak_format((sead_format(),))
    assert fmt.sounds is not None
    with pytest.raises(InsufficientSpace):
        fmt.sounds(io.BytesIO(packed), len(packed))
