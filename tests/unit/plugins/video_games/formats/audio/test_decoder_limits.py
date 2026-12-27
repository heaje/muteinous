import io
import sys
from pathlib import Path

import pytest

from muteinous.infrastructure.tools.vgmstream import DecodeLimits, VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.staged import bank_stage
from muteinous.plugins.video_games.formats.audio.wem import WEMReader
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.audio_banks import fsb5
from tests.support.wwise import build_wem

_DECODER = """
import json, struct, sys, time, wave
if "fail" in sys.argv:
    sys.exit(4)
if "sleep" in sys.argv:
    time.sleep(30)
if "-m" in sys.argv:
    print(json.dumps({"streamInfo": {"total": 1}}))
else:
    p = sys.argv[sys.argv.index("-o") + 1]
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\\0\\0")
    print(json.dumps({"sampleRate":8000,"channels":1,"numberOfSamples":1,
        "playSamples":1,"metadataSource":"Wwise","encoding":"PCM16","loopingInfo":None}))
"""


def _decoder(tmp_path: Path, mode: str, limits: DecodeLimits) -> VgmstreamDecoder:
    script = tmp_path / "decoder.py"
    script.write_text(_DECODER, encoding="utf-8")
    # Fakes need only the standard library; avoid Windows' venv launcher process.
    interpreter = getattr(sys, "_base_executable", sys.executable)
    return VgmstreamDecoder((interpreter, "-I", str(script), mode), limits=limits)


@pytest.mark.parametrize("kind", ["wem", "bank"])
@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("timeout", "0.05-second time limit"),
        ("output", "44 bytes output limit"),
    ],
)
def test_media_decode_limits_are_unsupported(
    tmp_path: Path, kind: str, mode: str, expected: str
) -> None:
    limits = (
        DecodeLimits(timeout_seconds=0.05)
        if mode == "timeout"
        else DecodeLimits(max_output_bytes=44)
    )
    decoder = _decoder(tmp_path, "sleep" if mode == "timeout" else "ok", limits)
    if kind == "wem":
        with pytest.raises(UnsupportedFormat, match=expected):
            WEMReader(
                io.BytesIO(build_wem()),
                len(build_wem()),
                decoder=lambda: decoder,
            )
        return
    bank = bank_stage(".fsb", "fsb", lambda: decoder)(io.BytesIO(fsb5()), len(fsb5()))
    try:
        with pytest.raises(UnsupportedFormat, match=expected):
            bank.open(1)
    finally:
        bank.close()


def test_bank_count_timeout_is_unsupported(tmp_path: Path) -> None:
    decoder = _decoder(tmp_path, "sleep", DecodeLimits(timeout_seconds=0.05))
    bank_bytes = fsb5()
    bank = bank_stage(".fsb", "fsb", lambda: decoder)(
        io.BytesIO(bank_bytes), len(bank_bytes)
    )
    try:
        with pytest.raises(UnsupportedFormat, match="0.05-second time limit"):
            bank.count()
    finally:
        bank.close()


def test_real_wem_decoder_failure_remains_malformed(tmp_path: Path) -> None:
    decoder = _decoder(tmp_path, "fail", DecodeLimits())
    data = build_wem()
    with pytest.raises(MalformedFormat, match="exited unsuccessfully"):
        WEMReader(io.BytesIO(data), len(data), decoder=lambda: decoder)


@pytest.mark.parametrize("operation", ["count", "open"])
def test_real_bank_decoder_failure_remains_malformed(
    tmp_path: Path, operation: str
) -> None:
    decoder = _decoder(tmp_path, "fail", DecodeLimits())
    data = fsb5()
    bank = bank_stage(".fsb", "fsb", lambda: decoder)(io.BytesIO(data), len(data))
    try:
        with pytest.raises(MalformedFormat, match="exited unsuccessfully"):
            bank.count() if operation == "count" else bank.open(1)
    finally:
        bank.close()
