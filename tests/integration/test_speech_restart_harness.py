import subprocess
import wave
from pathlib import Path

import pytest

from benchmarks.speech_restart import verify_restart_reuse as harness
from benchmarks.speech_restart.verify_restart_reuse import (
    LIMIT,
    _fingerprint_digest,
    _ram_class,
    _validate_fingerprint_mappings,
    _validated_speech_counts,
    _voice_wavs,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import SpeechAnalysisResult, WordTiming


def _write_wav(path: Path, seconds: int) -> None:
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        stream.writeframes(bytes(16000 * seconds))


def test_voice_wav_selector_is_bounded_and_returns_relative_names(
    tmp_path: Path,
) -> None:
    voice = tmp_path / "dialogue"
    voice.mkdir()
    for index in range(LIMIT + 3):
        _write_wav(voice / f"{index:02}.wav", seconds=index + 1)
    selected = _voice_wavs(tmp_path)
    assert len(selected) == LIMIT
    assert all(Path(name).parts[0] == "dialogue" for name in selected)
    assert all(not Path(name).is_absolute() for name in selected)
    assert selected[0] == "dialogue/00.wav"
    assert selected[-1] == "dialogue/09.wav"


def test_voice_wav_selector_ignores_non_voice_directories(tmp_path: Path) -> None:
    effects = tmp_path / "effects"
    effects.mkdir()
    _write_wav(effects / "one.wav", seconds=1)
    assert _voice_wavs(tmp_path) == []


def test_phase_timeout_is_bounded_redirected_and_names_the_phase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class StuckProcess:
        pid = 123
        killed = False

        def wait(self, timeout: float) -> int:
            if not self.killed:
                raise subprocess.TimeoutExpired("child", timeout)
            return -9

        def poll(self) -> int | None:
            return -9 if self.killed else None

        def kill(self) -> None:
            self.killed = True

    process = StuckProcess()

    def popen(*args: object, **kwargs: object) -> StuckProcess:
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["stdout"] is not None
        assert kwargs["stderr"] == subprocess.STDOUT
        return process

    def run(*args: object, **kwargs: object) -> object:
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["stdout"] == subprocess.DEVNULL
        assert kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["timeout"] == harness.TERMINATION_TIMEOUT_SECONDS
        return object()

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(
        TimeoutError, match="Phase C exceeded its 0.1-second hard timeout"
    ):
        harness._invoke("C", tmp_path, "steam", [], tmp_path / "store", tmp_path, 0.1)


def test_speech_result_acceptance_requires_valid_nonempty_words() -> None:
    result = SpeechAnalysisResult(
        SegmentKey("content", "clip"),
        "hello",
        (WordTiming("hello", 0.0, 0.5),),
        decoded_duration=1.0,
    )
    assert _validated_speech_counts("A", {"clip": result}) == (1, 1)

    with pytest.raises(RuntimeError, match="Phase B produced no recognized"):
        _validated_speech_counts("B", {})

    with pytest.raises(RuntimeError, match="Phase C contains a recognized clip"):
        _validated_speech_counts("C", {"clip": object()})


def test_complete_fingerprint_mappings_are_compared_and_digested() -> None:
    current = {"asset-a": "fingerprint-a", "asset-b": "fingerprint-b"}
    same_mapping_different_order = {
        "asset-b": "fingerprint-b",
        "asset-a": "fingerprint-a",
    }
    digest = _validate_fingerprint_mappings(
        "A", current, same_mapping_different_order, current.copy()
    )
    assert digest == _fingerprint_digest(current)

    with pytest.raises(RuntimeError, match="Phase B source fingerprints differ"):
        _validate_fingerprint_mappings(
            "B",
            current,
            {"asset-a": "fingerprint-a", "asset-c": "fingerprint-c"},
            current,
        )


def test_ram_is_reported_as_a_coarse_class() -> None:
    assert _ram_class(32 * 1024**3) == "up to 32 GiB"
    assert _ram_class(None) == "unavailable"
