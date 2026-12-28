import io
import logging
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pytest

from muteinous.infrastructure.tools.vgmstream import DecodeLimits, VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import Sound
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedEntryCopy,
    copied_entry,
)
from muteinous.plugins.video_games.formats.audio.staged import bank_stage
from muteinous.plugins.video_games.formats.audio.wem import WEMReader
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.audio_banks import fsb5
from tests.support.wwise import build_wem

_CLEANUP_ERROR = "directory is busy"

_DECODER = """
import json, sys, wave
mode = sys.argv[1]
if mode == "fail":
    sys.exit(4)
if "-m" in sys.argv:
    print(json.dumps({"streamInfo": {"total": 1}}))
else:
    path = sys.argv[sys.argv.index("-o") + 1]
    if mode == "limit":
        open(path, "wb").write(b"x" * 100)
    else:
        with wave.open(path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\\0\\0")
    print(json.dumps({"sampleRate":8000,"channels":1,"numberOfSamples":1,
        "playSamples":1,"metadataSource":"Wwise","encoding":"PCM16","loopingInfo":None}))
"""


@pytest.fixture
def cleanup_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> Path:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def fail_remove(_path: str | bytes | Path, *args: object, **kwargs: object) -> None:
        raise PermissionError(_CLEANUP_ERROR)

    monkeypatch.setattr(shutil, "rmtree", fail_remove)
    caplog.set_level(logging.WARNING)
    return tmp_path


def _decoder(
    directory: Path, mode: str = "ok", *, limited: bool = False
) -> VgmstreamDecoder:
    script = directory / "decoder.py"
    script.write_text(_DECODER, encoding="utf-8")
    return VgmstreamDecoder(
        (getattr(sys, "_base_executable", sys.executable), "-I", str(script), mode),
        limits=DecodeLimits(max_output_bytes=50 if limited else 1_000),
    )


def _assert_warned_directories(
    root: Path, caplog: pytest.LogCaptureFixture, expected: int
) -> None:
    records = caplog.records
    directories = {
        path
        for path in root.iterdir()
        if path.is_dir() and path.name.startswith("muteinous-decoder-")
    }
    assert len(directories) == len(records) == expected
    assert all(
        sum(str(directory) in record.getMessage() for record in records) == 1
        for directory in directories
    )
    assert all(_CLEANUP_ERROR in record.getMessage() for record in records)


def test_wem_results_survive_cleanup_failure(
    cleanup_failure: Path, caplog: pytest.LogCaptureFixture
) -> None:
    data = build_wem()
    reader = WEMReader(
        io.BytesIO(data), len(data), decoder=lambda: _decoder(cleanup_failure)
    )
    assert list(reader.blocks())
    _assert_warned_directories(cleanup_failure, caplog, 1)

    with pytest.raises(UnsupportedFormat):
        WEMReader(
            io.BytesIO(data),
            len(data),
            decoder=lambda: _decoder(cleanup_failure, "limit", limited=True),
        )
    _assert_warned_directories(cleanup_failure, caplog, 2)

    with pytest.raises(MalformedFormat):
        WEMReader(
            io.BytesIO(data),
            len(data),
            decoder=lambda: _decoder(cleanup_failure, "fail"),
        )
    _assert_warned_directories(cleanup_failure, caplog, 3)


def test_bank_results_and_cancellation_survive_cleanup_failure(
    cleanup_failure: Path, caplog: pytest.LogCaptureFixture
) -> None:
    data = fsb5()
    bank = bank_stage(".fsb", "fsb", lambda: _decoder(cleanup_failure))(
        io.BytesIO(data), len(data)
    )
    try:
        assert bank.count() == 1
        assert list(bank.open(1).blocks())
        with pytest.raises(ReadCancelled):
            bank_stage(".fsb", "fsb", lambda: _decoder(cleanup_failure))(
                io.BytesIO(data), len(data), cancelled=lambda: True
            )
    finally:
        bank.close()
    _assert_warned_directories(cleanup_failure, caplog, 4)


def test_embedded_copy_cleanup_preserves_body_and_release(
    cleanup_failure: Path, caplog: pytest.LogCaptureFixture
) -> None:
    entry = Sound("bank", 0, 1)

    def copier(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        write(b"x")

    with pytest.raises(ValueError, match="body"):
        with copied_entry(copier, io.BytesIO(b"x"), entry):
            raise ValueError("body")
    with copied_entry(copier, io.BytesIO(b"x"), entry) as copied_file:
        assert copied_file.read() == b"x"

    released: list[bool] = []
    copied = EmbeddedEntryCopy(
        copier, io.BytesIO(b"x"), entry, release=lambda: released.append(True)
    )
    copied.close()
    assert released == [True]
    _assert_warned_directories(cleanup_failure, caplog, 3)
