import struct
import sys
from io import BytesIO
from pathlib import Path

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio import wem
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.wem import WEMReader, inspect_wem
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    IncompleteMedia,
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.wwise import build_wem, stand_in_provider


def riff_chunks(chunks: bytes) -> bytes:
    body = b"WAVE" + chunks
    return b"RIFF" + struct.pack("<I", len(body)) + body


def test_content_match_precedes_suffix_without_claiming_pcm_wav() -> None:
    wem = build_wem()
    matcher = audio_formats(stand_in_provider())
    assert (
        next(fmt.id for fmt in matcher if fmt.matches_head(wem[: fmt.head_size]))
        == "wem"
    )
    rifx = b"RIFX" + wem[4:]
    assert (
        next(fmt.id for fmt in matcher if fmt.matches_head(rifx[: fmt.head_size]))
        == "wem"
    )
    ordinary = (
        b"RIFF"
        + b"\x00" * 4
        + b"WAVEfmt "
        + b"\x10\x00\x00\x00"
        + b"\x01\x00"
        + b"\x01\x00"
        + b"\x40\x1f\x00\x00"
    )
    assert not matcher[1].matches_head(ordinary)


def test_missing_decoder_is_clear_and_structural_refusals_are_distinct() -> None:
    with pytest.raises(DecoderUnavailable, match="vgmstream r2168"):
        WEMReader(BytesIO(build_wem()), len(build_wem()))
    value = build_wem()
    with pytest.raises(IncompleteMedia):
        inspect_wem(BytesIO(value[:-1]), len(value) - 1)
    rifx = b"RIFX" + value[4:]
    with pytest.raises(UnsupportedFormat):
        inspect_wem(BytesIO(rifx), len(rifx))
    with pytest.raises(MalformedFormat):
        inspect_wem(BytesIO(b"garbage"), 7)
    with pytest.raises(MalformedFormat):
        WEMReader(BytesIO(b"garbage"), 7)


def test_decodes_to_shared_pcm() -> None:
    data = b"\x01\x00\x02\x00\x03\x00\x04\x00"
    source = build_wem(data, loop=(1, 3))
    reader = WEMReader(BytesIO(source), len(source), decoder=stand_in_provider())
    assert reader.info == PCMFormat(8000, 1, "s16", 4)
    assert reader.loop == (1, 3)
    assert b"".join(reader.blocks()) == data


def test_uses_decoder_rate_when_it_differs_from_wem_header() -> None:
    source = build_wem(b"\x01\x00\x02\x00", rate=8000, tag=0x3040)
    reader = WEMReader(
        BytesIO(source), len(source), decoder=stand_in_provider(decoded_rate=48000)
    )
    assert reader.info.rate == 48000


def test_rejects_decoder_result_not_identified_as_wwise() -> None:
    script = Path(__file__).parents[5] / "support" / "vgmstream_stand_in.py"

    def decoder() -> VgmstreamDecoder:
        return VgmstreamDecoder((sys.executable, "-I", str(script), "--generic"))

    with pytest.raises(UnsupportedFormat):
        WEMReader(BytesIO(build_wem()), len(build_wem()), decoder=decoder)


def test_concatenated_riff_chunk_is_refused() -> None:
    first = build_wem()
    second = build_wem()
    with pytest.raises(
        UnsupportedFormat, match="concatenated Wwise streams are not one sound"
    ):
        inspect_wem(BytesIO(first + second), len(first + second))


def test_chunk_count_limit_is_unsupported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wem, "_MAX_WWISE_CHUNKS", 1)
    source = build_wem()
    with pytest.raises(UnsupportedFormat, match="chunk count"):
        inspect_wem(BytesIO(source), len(source))


@pytest.mark.parametrize(
    ("duplicate", "max_chunks", "message"),
    [
        ("fmt", 1, "Duplicate Wwise fmt"),
        ("data", 2, "Duplicate Wwise data"),
    ],
)
def test_chunk_limit_does_not_mask_duplicate_chunk(
    monkeypatch: pytest.MonkeyPatch,
    duplicate: str,
    max_chunks: int,
    message: str,
) -> None:
    monkeypatch.setattr(wem, "_MAX_WWISE_CHUNKS", max_chunks)
    source = build_wem()
    fmt_chunk, data_chunk = source[12:36], source[36:]
    chunk_bytes = (
        fmt_chunk + fmt_chunk + data_chunk
        if duplicate == "fmt"
        else fmt_chunk + data_chunk + data_chunk
    )
    malformed = riff_chunks(chunk_bytes)
    with pytest.raises(MalformedFormat, match=message):
        inspect_wem(BytesIO(malformed), len(malformed))
