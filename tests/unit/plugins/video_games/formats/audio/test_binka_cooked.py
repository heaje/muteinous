from __future__ import annotations

import io
import struct
from types import SimpleNamespace

import pytest

from muteinous.plugins.video_games.formats.audio import cooked as binka
from muteinous.plugins.video_games.formats.audio.cooked import BinkaReader
from muteinous.plugins.video_games.formats.containers.cooked import (
    parse_package,
    parse_soundwave,
)
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled
from tests.support.iostore import build_cooked_soundwave


@pytest.mark.parametrize(
    ("layout", "padding", "seek"),
    ((44, False, False), (52, False, True), (52, True, True)),
)
def test_binka_reader_decodes_streamed_synthetic_silence(
    layout: int, padding: bool, seek: bool
) -> None:
    package_data, bulk = build_cooked_soundwave(
        layout=layout, bulk_padding=padding, seek_block=seek
    )
    package = parse_package(package_data)
    assert package is not None
    audio = parse_soundwave(package_data, package)
    stream = audio.inline + bulk
    reader = BinkaReader(io.BytesIO(stream), len(stream))
    assert reader.native_encoding == "binka"
    assert reader.loop is None
    assert reader.info.frames == 3_840
    assert sum(map(len, reader.blocks())) == 3_840 * 4


def test_binka_reader_checks_cancellation_between_blocks() -> None:
    package_data, bulk = build_cooked_soundwave()
    package = parse_package(package_data)
    assert package is not None
    audio = parse_soundwave(package_data, package)
    reader = BinkaReader(
        io.BytesIO(audio.inline + bulk),
        len(audio.inline + bulk),
        cancelled=lambda: True,
    )
    with pytest.raises(ReadCancelled):
        tuple(reader.blocks())


def test_binka_reader_reports_truncated_audio_block() -> None:
    package_data, bulk = build_cooked_soundwave(layout=52, seek_block=True)
    package = parse_package(package_data)
    assert package is not None
    audio = parse_soundwave(package_data, package)
    stream = audio.inline + bulk[:-1]
    reader = BinkaReader(io.BytesIO(stream), len(stream))
    with pytest.raises(MalformedFormat):
        tuple(reader.blocks())


@pytest.mark.parametrize("sample_rate", (1 << 31, 0xFFFFFFFF))
def test_binka_reader_rejects_unrepresentable_sample_rate(sample_rate: int) -> None:
    package_data, _bulk = build_cooked_soundwave(sample_rate=sample_rate)
    package = parse_package(package_data)
    assert package is not None
    header_at = package_data.find(b"ABEU")
    assert header_at >= 0
    valid_package = bytearray(package_data)
    struct.pack_into("<I", valid_package, header_at + 8, 48_000)
    audio = parse_soundwave(bytes(valid_package), package)
    malformed_header = bytearray(audio.inline)
    struct.pack_into("<I", malformed_header, 8, sample_rate)
    with pytest.raises(MalformedFormat, match="header values"):
        BinkaReader(io.BytesIO(malformed_header), len(malformed_header))


def test_binka_reader_caps_surplus_across_block_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package_data, bulk = build_cooked_soundwave(layout=52, samples=4_090)
    package = parse_package(package_data)
    assert package is not None
    audio = parse_soundwave(package_data, package)
    stream = audio.inline + bulk
    frame = SimpleNamespace(
        sample_rate=48_000,
        layout=SimpleNamespace(nb_channels=1),
        samples=5_000,
    )
    monkeypatch.setattr(binka, "create_decoder", lambda *_args: object())
    monkeypatch.setattr(
        binka,
        "decode_packet",
        lambda _decoder, packet: (frame,) if packet is not None else (),
    )
    monkeypatch.setattr(binka, "interleaved", lambda _frame: bytes(5_000 * 4))
    reader = BinkaReader(io.BytesIO(stream), len(stream))
    assert sum(len(block) for block in reader.blocks()) == 4_090 * 4
    assert sum(len(block) for block in reader.blocks()) == 4_090 * 4
