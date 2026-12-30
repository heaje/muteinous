import numpy as np
import pytest

from muteinous.core.audio.resample import PREPARATION_IDENTITY
from muteinous.core.speech.limits import bound_recognition
from muteinous.core.speech.signature import analysis_signature
from muteinous.core.speech.stages import (
    Cancelled,
    Identity,
    NoOpGate,
    Recognition,
    Samples,
)
from muteinous.models.speech import WordTiming


@pytest.mark.portable
def test_limits_preserve_normal_transcript_and_cut_repeat_and_cap() -> None:
    normal = Recognition("  Original  spacing ", ("one", "two"))
    assert bound_recognition(normal, 1) == (normal, False)
    repeated = Recognition(" ".join(["go"] * 12), tuple(["go"] * 12))
    assert bound_recognition(repeated, 100) == (Recognition("go", ("go",)), True)
    capped = Recognition(
        " ".join(str(i) for i in range(20)), tuple(str(i) for i in range(20))
    )
    result, bounded = bound_recognition(capped, 1)
    assert bounded and result.words == tuple(str(i) for i in range(8))
    assert result.transcript == " ".join(result.words)


@pytest.mark.portable
def test_signature_deterministic_and_identity_sensitive() -> None:
    class FakeRecognizer:
        identity: Identity = {"engine": "fake", "language": "en"}
        max_clip_seconds = 120.0

        def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
            return Recognition("", ())

    class FakeAligner:
        identity: Identity = {"engine": "fake-align"}
        max_clip_seconds = 120.0

        def align(
            self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
        ) -> tuple[WordTiming, ...]:
            return tuple(WordTiming(word) for word in words)

    rec, align = FakeRecognizer(), FakeAligner()
    gate = NoOpGate()
    first = analysis_signature(
        rec, align, gate, limits={"v": 1}, audio_preparation={"id": "r"}
    )
    assert first == analysis_signature(
        rec, align, gate, limits={"v": 1}, audio_preparation={"id": "r"}
    )
    assert PREPARATION_IDENTITY == {
        "method": "numpy-kaiser-polyphase",
        "version": 2,
        "source_decode": 2,
    }
    current_preparation_signature = analysis_signature(
        rec, align, gate, limits={"v": 1}, audio_preparation=PREPARATION_IDENTITY
    )
    version_1_preparation_signature = analysis_signature(
        rec,
        align,
        gate,
        limits={"v": 1},
        audio_preparation={"method": "numpy-kaiser-polyphase", "version": 1},
    )
    assert (
        current_preparation_signature.sha256 != version_1_preparation_signature.sha256
    )
    rec.identity = {"engine": "other", "language": "en"}
    assert (
        first.sha256
        != analysis_signature(
            rec, align, gate, limits={"v": 1}, audio_preparation={"id": "r"}
        ).sha256
    )


@pytest.mark.portable
def test_noop_gate_and_recognition_value() -> None:
    assert NoOpGate().has_speech(np.zeros(20, dtype=np.float32))
    assert Recognition("hi", ("hi",)).words == ("hi",)
