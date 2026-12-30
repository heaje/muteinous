import subprocess
import sys
import time
from pathlib import Path

import pytest

from muteinous.infrastructure.tools import (
    ToolCancelled,
    ToolFailure,
    ToolLimitExceeded,
    ToolUnavailable,
)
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
report = {"sampleRate": 8000, "channels": 1, "numberOfSamples": 5 if mode == "mismatch" else 4, "playSamples": 4, "metadataSource": "Audiokinetic Wwise RIFF header", "encoding": "PCM16", "streamInfo": {"total": 1, "index": 1, "name": "test"}, "loopingInfo": {"start": 1, "end": 3}}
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
    assert result.encoding == "PCM16"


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
        "'metadataSource': 'Generic synthetic format', 'encoding': 'PCM16', "
        "'loopingInfo': None}))\n",
        encoding="utf-8",
    )
    result = VgmstreamDecoder((sys.executable, "-I", str(script))).decode(
        tmp_path / "source", tmp_path
    )
    assert result.source_format == "Generic synthetic format"


def test_decode_passes_requested_subsong(tmp_path: Path) -> None:
    script = tmp_path / "selection.py"
    script.write_text(
        "import json, struct, sys\n"
        "assert sys.argv[sys.argv.index('-s') + 1] == '2'\n"
        "p = sys.argv[sys.argv.index('-o') + 1]\n"
        "d = b'\\0' * 8\n"
        "h = struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 44, b'WAVE', "
        "b'fmt ', 16, 1, 1, 8000, 16000, 2, 16, b'data', 8)\n"
        "open(p, 'wb').write(h + d)\n"
        "print(json.dumps({'sampleRate': 8000, 'channels': 1, "
        "'numberOfSamples': 4, 'playSamples': 4, 'metadataSource': 'test', "
        "'encoding': 'PCM16', 'loopingInfo': None}))\n",
        encoding="utf-8",
    )
    result = VgmstreamDecoder((sys.executable, "-I", str(script))).decode(
        tmp_path / "source", tmp_path, subsong=2
    )
    assert result.pcm.frames == 4


def _metadata_decoder(
    tmp_path: Path, total: str, name: bytes = b"valid"
) -> VgmstreamDecoder:
    script = tmp_path / "metadata.py"
    script.write_text(
        "import sys\n"
        f'sys.stdout.buffer.write(b\'{{"streamInfo":{{"total":{total},"name":"\' + {name!r} + b\'"}}}}\')\n',
        encoding="utf-8",
    )
    return VgmstreamDecoder((sys.executable, "-I", str(script)))


@pytest.mark.parametrize(("total", "expected"), [("0", 1), ("3", 3)])
def test_subsong_count_reports_total_and_normalizes_single_sound(
    tmp_path: Path, total: str, expected: int
) -> None:
    assert (
        _metadata_decoder(tmp_path, total).subsong_count(tmp_path / "source", tmp_path)
        == expected
    )


@pytest.mark.parametrize("total", ["-1", "true", "1000001", '"3"'])
def test_subsong_count_rejects_invalid_total(tmp_path: Path, total: str) -> None:
    with pytest.raises(ToolFailure):
        _metadata_decoder(tmp_path, total).subsong_count(tmp_path / "source", tmp_path)


def test_subsong_count_tolerates_non_utf8_stream_name(tmp_path: Path) -> None:
    assert (
        _metadata_decoder(tmp_path, "2", b"bad\xffname").subsong_count(
            tmp_path / "source", tmp_path
        )
        == 2
    )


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
    with pytest.raises(ToolLimitExceeded, match="50 bytes output limit"):
        decoder.decode(tmp_path / "source", tmp_path)


def test_timeout_and_cancellation_stop_child(tmp_path: Path) -> None:
    with pytest.raises(ToolLimitExceeded, match="0.05-second time limit"):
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


@pytest.mark.parametrize("stop", ["cancel", "timeout", "output"])
def test_stop_waits_for_child_after_premature_returncode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop: str
) -> None:
    marker = tmp_path / "finished"
    script = tmp_path / "slow.py"
    script.write_text(
        "import sys, time\n"
        "out = sys.argv[sys.argv.index('-o') + 1]\n"
        + ("open(out, 'wb').write(b'x' * 100)\n" if stop == "output" else "")
        + "time.sleep(1)\n"
        + f"open({str(marker)!r}, 'w').write('done')\n",
        encoding="utf-8",
    )

    class PrematureReturnCodePopen(subprocess.Popen[bytes]):
        def kill(self) -> None:
            # Simulate TerminateProcess refusing a kill while the child is exiting.
            self.returncode = 0

    monkeypatch.setattr(subprocess, "Popen", PrematureReturnCodePopen)
    limits = DecodeLimits(
        timeout_seconds=0.05 if stop == "timeout" else 5,
        max_output_bytes=50 if stop == "output" else 1_000,
    )
    decoder = VgmstreamDecoder((sys.executable, "-I", str(script)), limits=limits)
    started = time.monotonic()
    cancelled = (
        (lambda: time.monotonic() - started >= 0.05) if stop == "cancel" else None
    )
    expected = ToolCancelled if stop == "cancel" else ToolLimitExceeded
    with pytest.raises(expected):
        decoder.decode(tmp_path / "source", tmp_path, cancelled=cancelled)
    assert marker.exists()


def test_nonzero_exit_is_not_a_limit_failure(tmp_path: Path) -> None:
    with pytest.raises(ToolFailure) as caught:
        _decoder(tmp_path, "nonzero").decode(tmp_path / "source", tmp_path)
    assert not isinstance(caught.value, ToolLimitExceeded)


def test_range_nonzero_exit_is_a_tool_failure(tmp_path: Path) -> None:
    with pytest.raises(ToolFailure, match="exited unsuccessfully"):
        _decoder(tmp_path, "nonzero").decode_range(tmp_path / "source", tmp_path, 1, 3)


def test_range_timeout_is_a_tool_limit(tmp_path: Path) -> None:
    decoder = _decoder(tmp_path, "hang", DecodeLimits(timeout_seconds=0.05))
    with pytest.raises(ToolLimitExceeded, match="0.05-second time limit"):
        decoder.decode_range(tmp_path / "source", tmp_path, 1, 3)


def test_decode_report_read_errors_become_tool_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_read_text = Path.read_text

    def fail_report_read(
        path: Path,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> str:
        if path.name == "vgmstream.stdout":
            raise OSError("synthetic report read failure")
        return real_read_text(path, encoding, errors, newline)

    monkeypatch.setattr(Path, "read_text", fail_report_read)
    with pytest.raises(ToolFailure, match="invalid decode result"):
        _decoder(tmp_path, "success").decode(tmp_path / "source", tmp_path)


def test_missing_executable_is_unavailable(tmp_path: Path) -> None:
    with pytest.raises(ToolUnavailable):
        VgmstreamDecoder((str(tmp_path / "missing.exe"),)).decode(
            tmp_path / "source", tmp_path
        )
