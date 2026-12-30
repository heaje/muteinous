from pathlib import Path

import pytest

from muteinous.cli.diagnose import main
from tests.support.bif import build_bif
from tests.support.key import build_key
from tests.support.scanning import write_wav

pytestmark = pytest.mark.portable


def test_diagnose_prints_key_resource_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    wav = write_wav(tmp_path / "sound.wav", data=b"\0\0" * 3000)
    (folder / "voices.bif").write_bytes(build_bif([(23, wav, 99)]))
    (folder / "library.key").write_bytes(
        build_key([b"voices.bif"], [(0, 23, 99, b"VOICE")])
    )
    code = main(
        [
            str(folder),
            "--app-root",
            str(tmp_path / "app"),
            "--models-root",
            str(tmp_path / "models"),
            "--tools-root",
            str(tmp_path / "tools"),
        ]
    )
    output = capsys.readouterr().out
    assert code == 1
    assert "Sound bif:voices.bif::23: name=VOICE" in output
    assert "speech analysis not run" in output
