from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from muteinous.core.speech.stages import AnalysisCancelled, ClipAnalysisError, Samples
from muteinous.infrastructure.inference import mfa
from muteinous.infrastructure.inference.manifest import ModelManifest, ModelSettings
from muteinous.infrastructure.inference.models import ResolvedModel
from muteinous.models.speech import WordTiming

pytestmark = pytest.mark.portable


class FakeProvider:
    def __init__(self, result: SimpleNamespace) -> None:
        self.result = result
        self.stream = SimpleNamespace(accept_waveform=self.accept_waveform)
        self.text = ""
        self.rate = 0

    def accept_waveform(self, rate: int, samples: Samples) -> None:
        self.rate = rate

    def create_stream(self) -> SimpleNamespace:
        return self.stream

    def compute(self, stream: SimpleNamespace, text: str) -> SimpleNamespace:
        self.text = text
        return self.result


def _interval(text: str, start: float, end: float) -> SimpleNamespace:
    return SimpleNamespace(text=text, start=start, end=end)


def _result(
    words: list[SimpleNamespace], phones: list[SimpleNamespace]
) -> SimpleNamespace:
    return SimpleNamespace(
        tiers=[
            SimpleNamespace(name="phones", intervals=phones),
            SimpleNamespace(name="words", intervals=words),
        ]
    )


def _aligner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: FakeProvider
) -> mfa.MfaAligner:
    (tmp_path / "meta.json").write_text('{"oov_phone": "spn"}', encoding="utf-8")
    manifest = ModelManifest(
        "fake-mfa",
        "aligner",
        "fake",
        "fake/repo",
        "revision",
        (),
        "MIT",
        ModelSettings("int8"),
    )
    monkeypatch.setattr(mfa, "mfa_identity", lambda manifest: {"model": "fake-mfa"})
    return mfa.MfaAligner(
        ResolvedModel(manifest, tmp_path, ()), aligner_factory=lambda path: provider
    )


def test_mfa_preserves_words_and_withholds_unknown_phone_timings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider(
        _result(
            [
                _interval("", 0.0, 0.1),
                _interval("hello", 0.1, 0.3),
                _interval("zargoth", 0.3, 0.5),
                _interval("my", 0.5, 0.6),
                _interval("friend", 0.6, 0.8),
            ],
            [
                _interval("h", 0.1, 0.2),
                _interval("spn", 0.3, 0.5),
                _interval("m", 0.5, 0.6),
                _interval("f", 0.6, 0.8),
            ],
        )
    )
    aligner = _aligner(tmp_path, monkeypatch, provider)
    output = aligner.align(
        np.zeros(16000, dtype=np.float32),
        ("Hello!", "Zargoth", "my friend", "!"),
        lambda: False,
    )
    assert provider.text == "hello zargoth my friend"
    assert provider.rate == 16000
    assert output == (
        WordTiming("Hello!", 0.1, 0.3),
        WordTiming("Zargoth"),
        WordTiming("my friend", 0.5, 0.8),
        WordTiming("!"),
    )


def test_mfa_empty_result_preserves_untimed_recognition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    aligner = _aligner(tmp_path, monkeypatch, FakeProvider(SimpleNamespace(tiers=[])))
    assert aligner.align(
        np.zeros(16000, dtype=np.float32), ("Zargoth",), lambda: False
    ) == (WordTiming("Zargoth"),)


@pytest.mark.parametrize(
    "word_interval", [_interval("different", 0.1, 0.3), _interval("hello", 0.1, 1.1)]
)
def test_mfa_rejects_invalid_provider_word_intervals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    word_interval: SimpleNamespace,
) -> None:
    provider = FakeProvider(_result([word_interval], [_interval("h", 0.1, 0.3)]))
    aligner = _aligner(tmp_path, monkeypatch, provider)
    with pytest.raises(ClipAnalysisError):
        aligner.align(np.zeros(16000, dtype=np.float32), ("hello",), lambda: False)


def test_mfa_cancellation_after_native_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider(SimpleNamespace(tiers=[]))
    aligner = _aligner(tmp_path, monkeypatch, provider)
    checks = iter((False, True))
    with pytest.raises(AnalysisCancelled):
        aligner.align(
            np.zeros(16000, dtype=np.float32), ("hello",), lambda: next(checks)
        )


def test_mfa_does_not_time_word_with_stripped_spoken_symbols(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider(
        _result(
            [_interval("c", 0.1, 0.2), _interval("hello", 0.5, 0.7)],
            [_interval("s", 0.1, 0.2), _interval("h", 0.5, 0.7)],
        )
    )
    aligner = _aligner(tmp_path, monkeypatch, provider)
    assert aligner.align(
        np.zeros(16000, dtype=np.float32), ("C++", "Hello!"), lambda: False
    ) == (WordTiming("C++"), WordTiming("Hello!", 0.5, 0.7))
