import sys
import time
from pathlib import Path

import pytest

from muteinous.infrastructure.tools import ToolCancelled, ToolFailure, ToolUnavailable
from muteinous.infrastructure.tools.vgmstream import DecodeLimits, VgmstreamDecoder

pytestmark = pytest.mark.portable

_STAND_IN = """
import json, struct, sys, time
args = sys.argv
mode = args[1]
output = args[args.index("-o") + 1]
if mode == "nonzero":
    sys.exit(4)
if mode in ("hang", "cancel"):
    time.sleep(5)
payload = b"\\0" * 8
header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(payload), b"WAVE", b"fmt ", 16, 1, 1, 8000, 16000, 2, 16, b"data", len(payload))
with open(output, "wb") as f:
    f.write(header + payload)
if mode == "truncated":
    open(output, "wb").write(header[:12])
report = {"sampleRate": 8000, "channels": 1, "numberOfSamples": 5 if mode == "mismatch" else 4, "playSamples": 4, "metadataSource": "Audiokinetic Wwise RIFF header", "loopingInfo": {"start": 1, "end": 3}}
print(json.dumps(report))
"""


def _decoder(
    tmp_path: Path, mode: str, limits: DecodeLimits = DecodeLimits()
) -> VgmstreamDecoder:
    script = tmp_path / "stand_in.py"
    script.write_text(_STAND_IN, encoding="utf-8")
    return VgmstreamDecoder((sys.executable, "-I", str(script), mode), limits=limits)


def test_decode_validates_and_returns_wave(tmp_path: Path) -> None:
    result = _decoder(tmp_path, "success").decode(tmp_path / "source", tmp_path)
    assert result.path == tmp_path / "decoded.wav"
    assert result.data_offset == 44
    assert result.pcm.representation == "s16"
    assert result.pcm.frames == 4
    assert result.loop == (1, 3)
    assert result.source_format == "Audiokinetic Wwise RIFF header"


def test_decode_accepts_non_wwise_metadata(tmp_path: Path) -> None:
    script = tmp_path / "generic.py"
    script.write_text(
        "import json, struct, sys\n"
        "p = sys.argv[sys.argv.index('-o') + 1]\n"
        "data = b'\\0' * 8\n"
        "h = struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 44, b'WAVE', "
        "b'fmt ', 16, 1, 1, 8000, 16000, 2, 16, b'data', 8)\n"
        "open(p, 'wb').write(h + data)\n"
        "print(json.dumps({'sampleRate': 8000, 'channels': 1, "
        "'numberOfSamples': 4, 'playSamples': 4, "
        "'metadataSource': 'Generic synthetic format', 'loopingInfo': None}))\n",
        encoding="utf-8",
    )
    result = VgmstreamDecoder((sys.executable, "-I", str(script))).decode(
        tmp_path / "source", tmp_path
    )
    assert result.source_format == "Generic synthetic format"


@pytest.mark.parametrize("mode", ["nonzero", "truncated", "mismatch"])
def test_rejects_failed_or_incomplete_decode(tmp_path: Path, mode: str) -> None:
    with pytest.raises(ToolFailure):
        _decoder(tmp_path, mode).decode(tmp_path / "source", tmp_path)


def test_rejects_oversized_output(tmp_path: Path) -> None:
    script = tmp_path / "oversize.py"
    script.write_text(
        "import sys, time\n"
        "open(sys.argv[sys.argv.index('-o') + 1], 'wb').write(b'x' * 100)\n"
        "time.sleep(2)\n",
        encoding="utf-8",
    )
    decoder = VgmstreamDecoder(
        (sys.executable, "-I", str(script)), limits=DecodeLimits(max_output_bytes=50)
    )
    with pytest.raises(ToolFailure):
        decoder.decode(tmp_path / "source", tmp_path)


def test_timeout_and_cancellation_stop_child(tmp_path: Path) -> None:
    with pytest.raises(ToolFailure):
        _decoder(tmp_path, "hang", DecodeLimits(timeout_seconds=0.05)).decode(
            tmp_path / "source", tmp_path
        )
    started = time.monotonic()
    with pytest.raises(ToolCancelled):
        _decoder(tmp_path, "cancel").decode(
            tmp_path / "source",
            tmp_path,
            cancelled=lambda: time.monotonic() - started > 0.05,
        )


def test_missing_executable_is_unavailable(tmp_path: Path) -> None:
    with pytest.raises(ToolUnavailable):
        VgmstreamDecoder((str(tmp_path / "missing.exe"),)).decode(
            tmp_path / "source", tmp_path
        )
