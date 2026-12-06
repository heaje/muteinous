import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import numpy as np
import pytest

from muteinous.core.speech.stages import AnalysisCancelled, ClipAnalysisError
from muteinous.infrastructure.inference.manifest import ModelManifest
from muteinous.infrastructure.inference.models import ResolvedModel
from muteinous.infrastructure.inference.parakeet import ParakeetRecognizer
from muteinous.infrastructure.inference.wav2vec2 import (
    PlacementError,
    Wav2Vec2Aligner,
    forced_align,
    normalize_word,
)
from muteinous.infrastructure.inference.whisper_cpp import (
    ValidatedWhisperTool,
    WhisperCppRecognizer,
    WhisperToolError,
    probe_whisper_tool,
)


@pytest.mark.portable
def test_normalize_words_and_numbers() -> None:
    assert normalize_word("“DON’T!”") == "don't"
    assert normalize_word("1,234") == "one thousand two hundred thirty four"
    assert normalize_word("well-known") == "well known"
    assert normalize_word("1,000,000") is None


@pytest.mark.portable
def test_forced_alignment_known_path_and_impossible_fit() -> None:
    emissions = np.full((5, 3), -10.0)
    emissions[:, 0] = -2
    emissions[1, 1] = 0
    emissions[3, 2] = 0
    aligned = forced_align(emissions, ((1,), (2,)), 0)
    assert aligned[0] is not None and aligned[0][0:2] == (1, 2)
    assert aligned[1] is not None and aligned[1][0:2] == (3, 4)
    assert np.isfinite([item[2] for item in aligned if item is not None]).all()
    assert forced_align(emissions[:2], ((1, 2, 1),), 0) == (None,)


@pytest.mark.portable
def test_oov_word_keeps_other_word_unaligned() -> None:
    emissions = np.array([[0, -1], [-1, 0], [0, -1]], dtype=float)
    aligned = forced_align(emissions, ((1,), None), 0)
    assert aligned[0] is not None
    assert aligned[1] is None


def _resolved(tmp_path: Path, vocab: dict[str, int]) -> ResolvedModel:
    files = []
    for name, content in (
        ("model.onnx", b"model"),
        ("vocab.json", json.dumps(vocab).encode()),
        ("encoder.int8.onnx", b"encoder"),
        ("decoder.int8.onnx", b"decoder"),
        ("joiner.int8.onnx", b"joiner"),
        ("tokens.txt", b"tokens"),
        ("whisper.gguf", b"whisper"),
    ):
        path = tmp_path / name
        path.write_bytes(content)
        files.append(path)
    manifest = SimpleNamespace(
        model_id="fake-model",
        revision="fake-revision",
        settings=SimpleNamespace(precision="int8"),
    )
    return ResolvedModel(cast(ModelManifest, manifest), tmp_path, tuple(files))


class FakeSession:
    def __init__(self, logits: np.ndarray, providers: list[str] | None = None) -> None:
        self.logits = logits
        self.providers = providers or ["CPUExecutionProvider"]
        self.calls: list[int] = []
        self.fallback_disabled = False

    def disable_fallback(self) -> None:
        self.fallback_disabled = True

    def get_providers(self) -> list[str]:
        return self.providers

    def get_inputs(self) -> list[SimpleNamespace]:
        return [SimpleNamespace(name="input_values")]

    def run(self, _outputs: object, inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.calls.append(inputs["input_values"].shape[1])
        count = (inputs["input_values"].shape[1] - 400) // 320 + 1
        return [self.logits[:count][None, :, :]]


@pytest.mark.portable
def test_wav2vec2_inference_error_is_clip_scoped(tmp_path: Path) -> None:
    class FailedSession(FakeSession):
        def run(
            self, _outputs: object, _inputs: dict[str, np.ndarray]
        ) -> list[np.ndarray]:
            raise LookupError("provider failure")

    session = FailedSession(np.zeros((1, 2)))
    aligner = Wav2Vec2Aligner(
        _resolved(tmp_path, {"<pad>": 0, "h": 1}),
        threads=1,
        session_factory=lambda *_a, **_k: session,
    )
    assert session.fallback_disabled
    with pytest.raises(ClipAnalysisError):
        aligner.align(np.zeros(400, dtype=np.float32), ("h",), lambda: False)


@pytest.mark.portable
def test_wav2vec2_frame_stride_mismatch_fails_only_that_clip(tmp_path: Path) -> None:
    from muteinous.core.speech.analysis import (
        SpeechAssessmentKind,
        SpeechPipeline,
        analyze_clip,
    )
    from muteinous.core.speech.stages import Identity, Recognition
    from muteinous.models.segment import SegmentKey

    class Recognizer:
        identity: Identity = {"recognizer": "test"}
        max_clip_seconds = 2.0

        def recognize(self, samples: object, cancelled: object) -> Recognition:
            return Recognition("h", ("h",))

    class Gate:
        identity: Identity = {"gate": "test"}

        def has_speech(self, samples: object) -> bool:
            return True

    vocab = {"<pad>": 0, "h": 1}
    # One second of audio expects 49 frames; 40 is off by more than one.
    bad = Wav2Vec2Aligner(
        _resolved(tmp_path, vocab),
        threads=1,
        session_factory=lambda *_a, **_k: FakeSession(np.zeros((40, 2))),
    )
    good = Wav2Vec2Aligner(
        _resolved(tmp_path, vocab),
        threads=1,
        session_factory=lambda *_a, **_k: FakeSession(np.zeros((49, 2))),
    )
    samples = np.ones(16000, dtype=np.float32)
    with pytest.raises(ClipAnalysisError):
        bad.align(samples, ("h",), lambda: False)

    outcomes = []
    for aligner in (bad, good):
        pipeline = SpeechPipeline.create(Recognizer(), aligner, Gate())
        outcomes.append(
            analyze_clip(
                SegmentKey("content", "ast:x"), samples, 1.0, pipeline, lambda: False
            )
        )
    (failed, no_result), (completed, result) = outcomes
    assert failed.kind == SpeechAssessmentKind.FAILED
    assert failed.detail and "frame stride" in failed.detail
    assert no_result is None
    assert completed.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert result is not None


@pytest.mark.portable
def test_wav2vec2_too_short_input_leaves_words_unaligned(tmp_path: Path) -> None:
    session = FakeSession(np.zeros((1, 2)))
    aligner = Wav2Vec2Aligner(
        _resolved(tmp_path, {"<pad>": 0, "h": 1}),
        threads=1,
        session_factory=lambda *_a, **_k: session,
    )
    result = aligner.align(
        np.zeros(399, dtype=np.float32), ("hello", "world"), lambda: False
    )
    assert tuple(word.text for word in result) == ("hello", "world")
    assert all(word.start is None and word.end is None for word in result)
    assert session.calls == []


@pytest.mark.portable
def test_wav2vec2_cpu_factory_alignment_keeps_oov_word(tmp_path: Path) -> None:
    vocab = {"<pad>": 0, "h": 1, "i": 2}
    logits = np.full((49, 3), -10.0)
    logits[:, 0] = 0
    logits[4, 1] = 10
    logits[8, 2] = 10
    session = FakeSession(logits)
    aligner = Wav2Vec2Aligner(
        _resolved(tmp_path, vocab), threads=1, session_factory=lambda *_a, **_k: session
    )
    result = aligner.align(
        np.zeros(16000, dtype=np.float32), ("hi", "☀"), lambda: False
    )
    assert result[0].text == "hi" and result[0].start is not None
    assert result[0].start == pytest.approx(4 * 320 / 16000)
    assert result[0].end == pytest.approx(9 * 320 / 16000)
    assert result[1].text == "☀" and result[1].start is None


@pytest.mark.portable
def test_uppercase_model_vocab_maps_casefolded_text_and_word_separator(
    tmp_path: Path,
) -> None:
    vocab = {
        "<pad>": 0,
        "<s>": 1,
        "</s>": 2,
        "<unk>": 3,
        "|": 4,
        "E": 5,
        "T": 6,
        "A": 7,
        "O": 8,
        "N": 9,
        "I": 10,
        "H": 11,
        "S": 12,
        "R": 13,
        "D": 14,
        "L": 15,
        "U": 16,
        "M": 17,
        "W": 18,
        "C": 19,
        "F": 20,
        "G": 21,
        "Y": 22,
        "P": 23,
        "B": 24,
        "V": 25,
        "K": 26,
        "'": 27,
        "X": 28,
        "J": 29,
        "Q": 30,
        "Z": 31,
    }
    logits = np.full((49, 32), -10.0)
    logits[:, 0] = 0
    tokens = (
        (3, "H"),
        (5, "E"),
        (7, "L"),
        (9, "L"),
        (11, "O"),
        (15, "|"),
        (19, "W"),
        (21, "O"),
        (23, "R"),
        (25, "L"),
        (27, "D"),
        (29, "'"),
        (31, "S"),
    )
    for frame, character in tokens:
        logits[frame, vocab[character]] = 10
    session = FakeSession(logits)
    aligner = Wav2Vec2Aligner(
        _resolved(tmp_path, vocab), threads=1, session_factory=lambda *_a, **_k: session
    )
    result = aligner.align(
        np.zeros(16000, dtype=np.float32),
        ("Hello,", "world's"),
        lambda: False,
    )
    assert tuple(item.text for item in result) == ("Hello,", "world's")
    assert result[0].start == pytest.approx(3 * 320 / 16000)
    assert result[0].end == pytest.approx(12 * 320 / 16000)
    assert result[1].start == pytest.approx(19 * 320 / 16000)
    assert result[1].end == pytest.approx(32 * 320 / 16000)
    assert result[0].end is not None and result[1].start is not None
    assert result[0].end < result[1].start


@pytest.mark.portable
def test_wav2vec2_rejects_non_cpu_provider(tmp_path: Path) -> None:
    session = FakeSession(np.zeros((49, 2)), ["CUDAExecutionProvider"])
    with pytest.raises(PlacementError):
        Wav2Vec2Aligner(
            _resolved(tmp_path, {"<pad>": 0, "h": 1}),
            threads=1,
            session_factory=lambda *_a, **_k: session,
        )


@pytest.mark.portable
@pytest.mark.parametrize("seconds", [0.5, 1.0])
def test_wav2vec2_short_clip_uses_fixed_hop(tmp_path: Path, seconds: float) -> None:
    samples = np.zeros(round(16000 * seconds), dtype=np.float32)
    frames = (len(samples) - 400) // 320 + 1
    logits = np.full((frames, 2), -1.0)
    session = FakeSession(logits)
    aligner = Wav2Vec2Aligner(
        _resolved(tmp_path, {"<pad>": 0, "h": 1}),
        threads=1,
        session_factory=lambda *_a, **_k: session,
    )
    result = aligner.align(samples, ("h",), lambda: False)
    assert result[0].text == "h"


@pytest.mark.portable
def test_long_clip_emissions_stitch_without_boundary_frame_loss(tmp_path: Path) -> None:
    class IndexedSession:
        def __init__(self) -> None:
            self.window_starts: list[int] = []

        def disable_fallback(self) -> None:
            pass

        def get_providers(self) -> list[str]:
            return ["CPUExecutionProvider"]

        def get_inputs(self) -> list[SimpleNamespace]:
            return [SimpleNamespace(name="input_values")]

        def run(
            self, _outputs: object, inputs: dict[str, np.ndarray]
        ) -> list[np.ndarray]:
            start = 0 if not self.window_starts else 18 * 16000
            count = (inputs["input_values"].shape[1] - 400) // 320 + 1
            indices = (start // 320 + np.arange(count)) % 64
            logits = np.full((count, 64), -10.0)
            logits[np.arange(count), indices] = 10.0
            self.window_starts.append(start)
            return [logits[None, :, :]]

    session = IndexedSession()
    aligner = Wav2Vec2Aligner(
        _resolved(tmp_path, {"<pad>": 0, "a": 1}),
        threads=1,
        session_factory=lambda *_a, **_k: session,
    )
    length = 25 * 16000
    emissions = aligner._emissions(np.zeros(length, dtype=np.float32))
    expected = (length - 400) // 320 + 1
    assert len(emissions) == expected
    np.testing.assert_array_equal(emissions.argmax(axis=1), np.arange(expected) % 64)


@pytest.mark.portable
def test_unalignable_words_do_not_shift_other_word_alignment(tmp_path: Path) -> None:
    assert normalize_word("well-known") == "well known"
    assert normalize_word("1,000,000") is None
    vocab = {
        "<pad>": 0,
        "h": 1,
        "i": 2,
        "t": 3,
        "e": 4,
        "r": 5,
        "o": 6,
        "|": 7,
        "w": 8,
        "l": 9,
        "k": 10,
        "n": 11,
    }
    frames = 99
    logits = np.full((frames, len(vocab)), -10.0)
    logits[:, 0] = 0
    for frame, token in (
        (2, 1),
        (4, 2),
        (10, 8),
        (12, 4),
        (14, 9),
        (18, 9),
        (20, 7),
        (22, 10),
        (24, 11),
        (26, 6),
        (28, 8),
        (30, 11),
        (40, 3),
        (42, 4),
        (44, 5),
        (46, 6),
        (48, 5),
        (50, 4),
    ):
        logits[frame, token] = 10
    session = FakeSession(logits)
    aligner = Wav2Vec2Aligner(
        _resolved(tmp_path, vocab),
        threads=1,
        session_factory=lambda *_a, **_k: session,
    )
    result = aligner.align(
        np.zeros(32000, dtype=np.float32),
        ("hi", "well-known", "1,000,000", "☀", "there"),
        lambda: False,
    )
    assert tuple(item.text for item in result) == (
        "hi",
        "well-known",
        "1,000,000",
        "☀",
        "there",
    )
    assert result[0].start is not None and result[0].end is not None
    assert result[1].start is not None and result[1].end is not None
    assert result[2].start is None and result[3].start is None
    assert result[4].start is not None and result[4].end is not None
    assert result[0].start < result[1].start < result[4].start


@pytest.mark.portable
def test_parakeet_fake_factory_stream_per_call_and_cancellation(tmp_path: Path) -> None:
    class FakeRecognizer:
        def __init__(self) -> None:
            self.streams: list[SimpleNamespace] = []

        def create_stream(self) -> SimpleNamespace:
            stream = SimpleNamespace(
                result=SimpleNamespace(text="hello world"), accepted=[]
            )
            stream.accept_waveform = lambda rate, samples: stream.accepted.append(
                (rate, samples)
            )
            self.streams.append(stream)
            return stream

        def decode_stream(self, _stream: SimpleNamespace) -> None:
            pass

    fake = FakeRecognizer()
    recognizer = ParakeetRecognizer(
        _resolved(tmp_path, {"<pad>": 0}),
        threads=1,
        recognizer_factory=lambda **_kwargs: fake,
    )
    pcm = np.zeros(100, dtype=np.float32)
    result = recognizer.recognize(pcm, lambda: False)
    assert result.words == ("hello", "world")
    recognizer.recognize(pcm, lambda: False)
    assert len(fake.streams) == 2 and fake.streams[0] is not fake.streams[1]
    with pytest.raises(AnalysisCancelled):
        recognizer.recognize(pcm, lambda: True)


@pytest.mark.portable
def test_parakeet_decode_error_is_clip_scoped(tmp_path: Path) -> None:
    class FailedRecognizer:
        def create_stream(self) -> SimpleNamespace:
            return SimpleNamespace(accept_waveform=lambda *_args: None)

        def decode_stream(self, _stream: SimpleNamespace) -> None:
            raise LookupError("decode failed")

    recognizer = ParakeetRecognizer(
        _resolved(tmp_path, {"<pad>": 0}),
        threads=1,
        recognizer_factory=lambda **_kwargs: FailedRecognizer(),
    )
    with pytest.raises(ClipAnalysisError):
        recognizer.recognize(np.zeros(100, dtype=np.float32), lambda: False)
    with pytest.raises(AnalysisCancelled):
        recognizer.recognize(np.zeros(100, dtype=np.float32), lambda: True)


def _whisper_script(tmp_path: Path, mode: str) -> Path:
    script = tmp_path / f"whisper_{mode}.py"
    script.write_text(
        """import json, pathlib, sys, time
args = sys.argv[1:]
if "--help" in args:
    print("--model --file --language --output-json --output-file --max-context --device")
    raise SystemExit(0)
mode = """
        + repr(mode)
        + """
if mode == "cancel":
    time.sleep(3)
if mode == "nonzero":
    raise SystemExit(7)
if mode == "missing":
    print("whisper_backend_init_gpu: no GPU found", file=sys.stderr)
elif mode == "wrong":
    print("whisper_backend_init_gpu: using Vulkan1 backend", file=sys.stderr)
else:
    print("ggml_vulkan: 0 = Vulkan0", file=sys.stderr)
    device = args[args.index("--device") + 1]
    print(f"whisper_backend_init_gpu: using Vulkan{device} backend", file=sys.stderr)
if "--output-file" in args:
    output = pathlib.Path(args[args.index("--output-file") + 1] + ".json")
    output.write_text(json.dumps({"transcription": [{"text": "hello world"}]}))
""",
        encoding="utf-8",
    )
    return script


def _whisper_recognizer(tmp_path: Path, mode: str = "success") -> WhisperCppRecognizer:
    resolved = _resolved(tmp_path, {"<pad>": 0})
    whisper_file = tmp_path / "model.gguf"
    whisper_file.write_bytes(b"gguf")
    resolved = ResolvedModel(resolved.manifest, tmp_path, (whisper_file,))
    script = _whisper_script(tmp_path, mode)
    tool = ValidatedWhisperTool((sys.executable, str(script)), "fake-sha256", 1)
    return WhisperCppRecognizer(tool, resolved, 0, tmp_path, 2)


@pytest.mark.portable
def test_whisper_probe_and_recognizer_fake_script(tmp_path: Path) -> None:
    recognizer = _whisper_recognizer(tmp_path)
    script = Path(recognizer.tool.command_prefix[1])
    resolved = recognizer.model
    validated = probe_whisper_tool(
        recognizer.tool.command_prefix,
        script,
        resolved,
        tmp_path,
        lambda: False,
    )
    assert validated.device_count == 1
    result = recognizer.recognize(np.zeros(16000, dtype=np.float32), lambda: False)
    assert result.transcript == "hello world"
    assert result.words == ("hello", "world")
    assert "threads" not in recognizer.identity["decoding"]


@pytest.mark.portable
@pytest.mark.parametrize("mode", ["missing", "wrong"])
def test_whisper_rejects_missing_or_wrong_device_log(tmp_path: Path, mode: str) -> None:
    recognizer = _whisper_recognizer(tmp_path, mode)
    with pytest.raises(PlacementError):
        recognizer.recognize(np.zeros(16000, dtype=np.float32), lambda: False)


@pytest.mark.portable
def test_whisper_nonzero_and_cancellation_are_typed(tmp_path: Path) -> None:
    failed = _whisper_recognizer(tmp_path, "nonzero")
    with pytest.raises(WhisperToolError):
        failed.recognize(np.zeros(16000, dtype=np.float32), lambda: False)

    cancelled = _whisper_recognizer(tmp_path, "cancel")
    calls = 0

    def cancel_after_launch() -> bool:
        nonlocal calls
        calls += 1
        return calls > 1

    with pytest.raises(AnalysisCancelled):
        cancelled.recognize(np.zeros(16000, dtype=np.float32), cancel_after_launch)


@pytest.mark.portable
def test_wav2vec2_cancellation_is_typed(tmp_path: Path) -> None:
    session = FakeSession(np.zeros((49, 2)))
    aligner = Wav2Vec2Aligner(
        _resolved(tmp_path, {"<pad>": 0, "h": 1}),
        threads=1,
        session_factory=lambda *_a, **_k: session,
    )
    with pytest.raises(AnalysisCancelled):
        aligner.align(np.zeros(16000, dtype=np.float32), ("h",), lambda: True)
