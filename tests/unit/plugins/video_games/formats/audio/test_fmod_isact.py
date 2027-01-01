from __future__ import annotations

import io
import struct
from collections.abc import Callable
from typing import cast

import pytest

from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    SoundListing,
    StagedBank,
)
from muteinous.plugins.video_games.formats.audio.fsb import fmod_format, fsb_format
from muteinous.plugins.video_games.formats.audio.isb import isb_format
from muteinous.plugins.video_games.formats.audio.sead import (
    _check_material,
    sead_format,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    SkippedContent,
    UnsupportedFormat,
)
from tests.support.audio_banks import (
    fmod_bank,
    fmod_container,
    fsb4,
    fsb5,
    isb_bank,
    sead_bank,
)
from tests.support.wwise import stand_in_provider


def _stage(format_: AudioFormat, value: bytes) -> StagedBank:
    assert format_.stage is not None
    return format_.stage(io.BytesIO(value), len(value))


def _list(format_: AudioFormat, value: bytes) -> SoundListing:
    assert format_.sounds is not None
    return format_.sounds(io.BytesIO(value), len(value))


def test_fsb5_chain_padding_and_leftover_problem() -> None:
    one, two = fsb5(), fsb5()
    value = one + bytes(256) + two + b"junk"
    listing = _list(fsb_format(), value)
    assert len(listing.sounds) == 2
    assert len(listing.problems) == 1
    assert isinstance(listing.problems[0].error, UnsupportedFormat)
    trailing = one + bytes(5000)
    assert len(_list(fsb_format(), trailing).sounds) == 1


def test_fsb_truncation_and_fsb4_encryption() -> None:
    with pytest.raises(MalformedFormat):
        _list(fsb_format(), b"FSB5")
    with pytest.raises(UnsupportedFormat):
        _list(fsb_format(), fsb4(encrypted=True))


def test_fsb4_leftover_message_does_not_name_fsb5() -> None:
    listing = _list(fsb_format(), fsb4() + b"junk")
    assert len(listing.problems) == 1
    assert str(listing.problems[0].error) == "data after the FSB bank is not read"


def test_fmod_encrypted_payload_refusal_and_metadata_only_bank() -> None:
    encrypted = fmod_bank(b"secret")
    listing = _list(fmod_format(), encrypted)
    assert not listing.sounds
    assert isinstance(listing.problems[0].error, UnsupportedFormat)
    body = b"FEV "
    empty = b"RIFF" + struct.pack("<I", len(body)) + body
    assert _list(fmod_format(), empty).sounds == ()


def test_fmod_reports_each_bad_snd_chunk() -> None:
    listing = _list(fmod_format(), fmod_container([b"bad!", b"nope"]))
    assert [problem.key for problem in listing.problems] == ["skipped0", "skipped1"]


@pytest.mark.parametrize(
    ("format_factory", "bank"),
    [
        (fsb_format, fsb5()),
        (fmod_format, fmod_bank()),
        (isb_format, isb_bank()),
    ],
)
def test_staging_counts_and_opens_bank_subsounds(
    format_factory: Callable[..., AudioFormat], bank: bytes
) -> None:
    staged = _stage(format_factory(stand_in_provider()), bank)
    try:
        assert staged.count() == 2
        reader = staged.open(2)
        assert reader.native_encoding.startswith(format_factory().id + "-")
        assert b"".join(reader.blocks()) == b"\x03\x00\x04\x00"
    finally:
        staged.close()
        staged.close()


def test_staging_checks_decoder_before_copy_and_honors_cancellation() -> None:
    bank = fsb5()
    with pytest.raises(DecoderUnavailable):
        _stage(fsb_format(), bank)
    with pytest.raises(ReadCancelled):
        descriptor = fsb_format(stand_in_provider())
        assert descriptor.stage is not None
        descriptor.stage(io.BytesIO(bank), len(bank), cancelled=lambda: True)


@pytest.mark.parametrize("kind", [b"sabf", b"mabf"])
def test_sead_encryption_flags_and_ciph_refuse(kind: bytes) -> None:
    descriptor = sead_format(stand_in_provider())
    assert descriptor.stage is not None
    for value in (
        sead_bank(kind, flag=1),
        sead_bank(kind, ciph=1),
        sead_bank(kind, ciph=56),
        sead_bank(kind, ciph=56, high_bits=True),
    ):
        staged = descriptor.stage(io.BytesIO(value), len(value))
        try:
            with pytest.raises(UnsupportedFormat, match="encrypted SEAD"):
                staged.open(1)
        finally:
            staged.close()


@pytest.mark.parametrize("kind", [b"sabf", b"mabf"])
def test_sead_clean_hca_and_non_hca_decode(kind: bytes) -> None:
    descriptor = sead_format(stand_in_provider())
    assert descriptor.stage is not None
    for value in (sead_bank(kind), sead_bank(kind, codec=1)):
        staged = descriptor.stage(io.BytesIO(value), len(value))
        try:
            assert staged.count() == 1
            assert b"".join(staged.open(1).blocks()) == b"\x01\x00\x02\x00"
        finally:
            staged.close()


def test_sead_codec_zero_skips_empty_and_refuses_data() -> None:
    descriptor = sead_format(stand_in_provider())
    assert descriptor.stage is not None
    for value, error in (
        (sead_bank(codec=0), SkippedContent),
        (sead_bank(codec=0, codec_zero_has_data=True), UnsupportedFormat),
    ):
        staged = descriptor.stage(io.BytesIO(value), len(value))
        try:
            with pytest.raises(error):
                staged.open(1)
        finally:
            staged.close()


@pytest.mark.parametrize("kind", [b"sabf", b"mabf"])
def test_sead_bank_without_materials_lists_empty(kind: bytes) -> None:
    listing = _list(sead_format(stand_in_provider()), sead_bank(kind, codecs=[]))
    assert listing.sounds == ()
    assert listing.problems == ()


@pytest.mark.parametrize("kind", [b"sabf", b"mabf"])
def test_sead_placeholder_material_offsets_list_empty(kind: bytes) -> None:
    empty = bytearray(sead_bank(kind))
    section = 0x20 + (4 if kind == b"sabf" else 3) * 0x10
    struct.pack_into("<I", empty, section + 0x10, 0xFFFFFFFF)
    listing = _list(sead_format(stand_in_provider()), bytes(empty))
    assert listing.sounds == ()
    assert listing.problems == ()

    mixed = bytearray(sead_bank(kind, codecs=[7, 7]))
    struct.pack_into("<I", mixed, section + 0x10, 0xFFFFFFFF)
    assert len(_list(sead_format(stand_in_provider()), bytes(mixed)).sounds) == 1


def test_sead_material_offset_table_past_end_is_malformed() -> None:
    value = bytearray(sead_bank())
    section = 0x20 + 4 * 0x10
    struct.pack_into("<H", value, section + 4, 100)
    with pytest.raises(MalformedFormat):
        _list(sead_format(), bytes(value))


def _isb_chunks(*chunks: bytes) -> bytes:
    body = b"isbf" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _isb_list(kind: bytes, *children: bytes) -> bytes:
    body = kind + b"".join(children)
    return b"LIST" + struct.pack("<I", len(body)) + body


def test_isb_well_formed_banks_without_samples_list_empty() -> None:
    for bank in (
        _isb_chunks(),
        _isb_chunks(b"JUNK" + struct.pack("<I", 2) + b"ok"),
        _isb_chunks(_isb_list(b"fldr")),
    ):
        listing = _list(isb_format(), bank)
        assert listing.sounds == ()
        assert listing.problems == ()


def test_isb_sample_lists_and_damaged_chunk_is_not_empty() -> None:
    sample = _isb_list(b"samp", b"sample")
    folder = _isb_list(b"fldr", sample)
    assert len(_list(isb_format(), _isb_chunks(sample)).sounds) == 1
    assert len(_list(isb_format(), _isb_chunks(folder)).sounds) == 1
    overrun = b"JUNK" + struct.pack("<I", 50) + b"x"
    assert len(_list(isb_format(), _isb_chunks(overrun)).sounds) == 1
    assert len(_list(isb_format(), isb_bank()).sounds) == 1


def test_isb_listing_honors_cancellation() -> None:
    descriptor = isb_format()
    assert descriptor.sounds is not None
    with pytest.raises(ReadCancelled):
        descriptor.sounds(
            io.BytesIO(_isb_chunks()), len(_isb_chunks()), cancelled=lambda: True
        )
    assert descriptor.minimum_temporary is not None
    with pytest.raises(ReadCancelled):
        descriptor.minimum_temporary(
            io.BytesIO(_isb_chunks()), len(_isb_chunks()), cancelled=lambda: True
        )


@pytest.mark.parametrize(
    ("version", "header_size", "count"),
    [(1, 36, 0), (1, 40, 9), (5, 72, 1), (5, 36, 8)],
)
def test_ys7_sai_table_layout_is_skipped(
    version: int, header_size: int, count: int
) -> None:
    value = b"YS7_SAI\0" + struct.pack(">I", version)
    value += bytes(header_size - len(value) + count * (1024 if version == 1 else 1216))
    with pytest.raises(SkippedContent, match="YS7_SAI table, not a SEAD bank"):
        _list(sead_format(), value)


@pytest.mark.parametrize(
    "value",
    [
        b"YS7_SAI\0" + struct.pack(">I", 2) + bytes(24),
        b"YS7_SAI\0" + struct.pack(">I", 1) + bytes(25),
        b"YS7_SAI\0" + struct.pack(">I", 1) + bytes(40 + 2 * 1024 - 12),
        b"YS7_SAI\0" + struct.pack(">I", 1),
        b"YS7_SAI!" + struct.pack(">I", 1) + bytes(24),
    ],
)
def test_nonmatching_ys7_sai_layout_remains_unsupported(value: bytes) -> None:
    with pytest.raises(UnsupportedFormat, match="not a SEAD bank") as caught:
        _list(sead_format(), value)
    assert not isinstance(caught.value, SkippedContent)


def test_sead_material_check_reads_constant_number_of_times() -> None:
    class CountingStream(io.BytesIO):
        def __init__(self, value: bytes) -> None:
            super().__init__(value)
            self.read_calls = 0

        def read(self, size: int | None = -1) -> bytes:
            self.read_calls += 1
            return super().read(size)

    class FakePath:
        def __init__(self, value: bytes) -> None:
            self.value = value
            self.stream: CountingStream | None = None

        def stat(self) -> object:
            return type("Stat", (), {"st_size": len(self.value)})()

        def open(self, *_args: object, **_kwargs: object) -> CountingStream:
            self.stream = CountingStream(self.value)
            return self.stream

    counts = []
    for count in (3, 400):
        path = FakePath(sead_bank(codecs=[1] * count))
        _check_material(path, count, None, len(path.value))  # type: ignore[arg-type]
        assert path.stream is not None
        counts.append(path.stream.read_calls)
    assert counts[0] == counts[1]


def test_find_embedded_sead_bank_requires_cooked_extent() -> None:
    from muteinous.plugins.video_games.formats.audio.sead import find_embedded_bank

    bank = sead_bank()
    cooked = b"properties" + bank + bytes.fromhex("c1832a9e")
    assert find_embedded_bank(cooked, len(cooked)) == (len(b"properties"), len(bank))
    mab = sead_bank(b"mabf")
    mab_asset = b"properties" + mab + bytes(8)
    assert find_embedded_bank(mab_asset, len(mab_asset), cooked_tag=False) == (
        len(b"properties"),
        len(mab),
    )
    rejected_then_valid = b"xabf" + bytes(13) + b"properties" + bank
    assert find_embedded_bank(
        rejected_then_valid, len(rejected_then_valid), cooked_tag=False
    ) == (len(b"xabf") + 13 + len(b"properties"), len(bank))
    wrong_size = bytearray(cooked)
    struct.pack_into("<I", wrong_size, len(b"properties") + 0x0C, len(bank) - 1)
    assert find_embedded_bank(bytes(wrong_size), len(cooked)) is None
    assert find_embedded_bank(bank, len(bank)) is None
    trailing_asset = b"properties" + bank + bytes(48)
    assert find_embedded_bank(trailing_asset, len(trailing_asset)) is None
    assert find_embedded_bank(
        trailing_asset, len(trailing_asset), cooked_tag=False
    ) == (len(b"properties"), len(bank))


def test_sead_refuses_vgmstream_big_endian_probe_at_listing_and_staging() -> None:
    # 0x06 selects big-endian (LE > BE); the file-size bytes are palindromic,
    # so the old size-only probe would incorrectly accept the listing.
    target_size = 0x00010100
    value = bytearray(sead_bank())
    value.extend(bytes(target_size - len(value)))
    value[0x06:0x08] = b"\x01\x02"
    struct.pack_into("<I", value, 0x0C, target_size)
    assert int.from_bytes(value[0x0C:0x10], "little") == int.from_bytes(
        value[0x0C:0x10], "big"
    )
    descriptor = sead_format(stand_in_provider())
    with pytest.raises(UnsupportedFormat, match="big-endian SEAD is unsupported"):
        _list(descriptor, bytes(value))
    with pytest.raises(UnsupportedFormat, match="big-endian SEAD is unsupported"):
        _stage(descriptor, bytes(value))


@pytest.mark.parametrize("header_length", [7, 0x30])
def test_sead_invalid_hca_extent_refuses_before_decoder(header_length: int) -> None:
    value = bytearray(sead_bank())
    # The synthetic material begins at 0x80 and its extradata at 0xA0.
    # Keep its declaration shorter than the HCA header's required extent.
    struct.pack_into("<I", value, 0x94, 0x10 + 0x2F)
    struct.pack_into(">H", value, 0xB6, header_length)
    decode_calls = 0

    class Decoder:
        def decode(self, *args: object, **kwargs: object) -> None:
            nonlocal decode_calls
            decode_calls += 1
            raise AssertionError("invalid HCA header reached the decoder")

    def decoder() -> Decoder:
        return Decoder()

    descriptor = sead_format(cast(Callable[[], VgmstreamDecoder], decoder))
    assert descriptor.stage is not None
    staged = descriptor.stage(io.BytesIO(value), len(value))
    try:
        with pytest.raises(MalformedFormat, match="SEAD HCA header"):
            staged.open(1)
        assert decode_calls == 0
    finally:
        staged.close()


def test_isb_extent_is_validated() -> None:
    value = isb_bank()
    assert len(_list(isb_format(), value).sounds) == 1
    with pytest.raises(MalformedFormat):
        _list(isb_format(), value + b"x")
