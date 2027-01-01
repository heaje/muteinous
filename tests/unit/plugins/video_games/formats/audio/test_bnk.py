from __future__ import annotations

from io import BytesIO

import pytest

from muteinous.plugins.video_games.formats.audio import bnk
from muteinous.plugins.video_games.formats.audio.bnk import BankMedia, read_bank
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.wwise_banks import build_bank


def test_lists_media_in_didx_order_at_nonzero_base() -> None:
    bank = build_bank([(9, b"abc"), (3, b"xy")])
    prefix = b"prefix!"
    result = read_bank(BytesIO(prefix + bank), len(prefix), len(bank))
    data_body = len(prefix) + 16 + 32 + 8
    assert result == (
        BankMedia(9, data_body, 3),
        BankMedia(3, data_body + 3, 2),
    )


def test_no_media_bank_returns_empty() -> None:
    assert read_bank(BytesIO(build_bank([])), 0, len(build_bank([]))) == ()


@pytest.mark.parametrize(
    "bank",
    [
        b"BKHD" + b"\x08\x00\x00\x00" + b"\x80\x00",
        build_bank([(1, b"a")]) + b"x",
    ],
)
def test_rejects_truncated_or_trailing_data(bank: bytes) -> None:
    with pytest.raises(MalformedFormat):
        read_bank(BytesIO(bank), 0, len(bank))


def test_rejects_out_of_range_media_entry() -> None:
    bank = b"".join(
        [
            b"BKHD\x08\x00\x00\x00" + b"\x80\x00\x00\x00" + b"\x01\x00\x00\x00",
            b"DIDX\x0c\x00\x00\x00"
            + b"\x01\x00\x00\x00\x00\x00\x00\x00\x02\x00\x00\x00",
            b"DATA\x01\x00\x00\x00x",
        ]
    )
    with pytest.raises(MalformedFormat):
        read_bank(BytesIO(bank), 0, len(bank))


def test_rejects_duplicate_media_id() -> None:
    bank = build_bank([(4, b"a"), (4, b"b")])
    with pytest.raises(MalformedFormat):
        read_bank(BytesIO(bank), 0, len(bank))


def test_count_limits_are_unsupported_and_truncation_stays_malformed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bnk, "_MAX_CHUNKS", 1)
    bank_data = build_bank([], extra_chunks=[(b"STID", b"")])
    with pytest.raises(UnsupportedFormat, match="chunk count"):
        read_bank(BytesIO(bank_data), 0, len(bank_data))
    with pytest.raises(MalformedFormat):
        read_bank(BytesIO(bank_data[:-1]), 0, len(bank_data) - 1)


def test_oversized_didx_with_bad_media_is_malformed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bnk, "_MAX_MEDIA", 1)
    bank_data = build_bank([(1, b"a"), (2, b"b")])
    damaged = bytearray(bank_data)
    # First DIDX relative offset is outside the DATA chunk.
    damaged[28:32] = (100).to_bytes(4, "little")
    with pytest.raises(MalformedFormat, match="media entries"):
        read_bank(BytesIO(damaged), 0, len(damaged))


@pytest.mark.parametrize(
    ("media", "extra_chunks", "max_chunks", "message"),
    [
        ([(1, b"a")], [(b"DIDX", b"")], 3, "duplicate DIDX"),
        ([], [(b"STID", b""), (b"DIDX", b"x")], 2, "DIDX size"),
        ([(1, b"a")], [(b"DATA", b"")], 3, "duplicate DATA"),
    ],
)
def test_chunk_limit_does_not_mask_current_chunk_corruption(
    monkeypatch: pytest.MonkeyPatch,
    media: list[tuple[int, bytes]],
    extra_chunks: list[tuple[bytes, bytes]],
    max_chunks: int,
    message: str,
) -> None:
    monkeypatch.setattr(bnk, "_MAX_CHUNKS", max_chunks)
    bank_data = build_bank(media, extra_chunks=extra_chunks)
    with pytest.raises(MalformedFormat, match=message):
        read_bank(BytesIO(bank_data), 0, len(bank_data))


@pytest.mark.parametrize(
    "bank",
    [
        b"BKHD" + (8).to_bytes(4, "big") + (128).to_bytes(4, "big") + b"\0" * 4,
        build_bank([], version=26),
    ],
)
def test_rejects_big_endian_and_old_versions(bank: bytes) -> None:
    with pytest.raises(UnsupportedFormat):
        read_bank(BytesIO(bank), 0, len(bank))


def test_cancellation_is_reported() -> None:
    bank = build_bank([(1, b"payload")])
    with pytest.raises(ReadCancelled):
        read_bank(BytesIO(bank), 0, len(bank), cancelled=lambda: True)
