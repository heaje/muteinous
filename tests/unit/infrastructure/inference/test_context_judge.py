import gc
import hashlib
import json
import threading
import weakref
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from muteinous.core.filtering.judgment import (
    JudgeIdentity,
    JudgeRequest,
    JudgeSegment,
    JudgeSetupBlocker,
    JudgeUnavailability,
    ModelDecision,
    Unresolved,
    classify_occurrences,
)
from muteinous.core.filtering.matching import Match, Occurrence
from muteinous.infrastructure.inference import phi4_mini
from muteinous.infrastructure.inference.context_judge import (
    JudgeAdapter,
    ManagedJudgeProvider,
)
from muteinous.infrastructure.inference.manifest import (
    ModelFile,
    ModelManifest,
    ModelSettings,
)
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    DownloadApproval,
    ModelStore,
    ModelStoreError,
    ResolvedModel,
)
from muteinous.infrastructure.inference.phi4_mini import (
    DECISION_THRESHOLD,
    PREFIX,
    Phi4MiniJudge,
)
from muteinous.models.segment import SegmentKey


def _manifest(revision: str = "r1", data: bytes = b"model") -> ModelManifest:
    return ModelManifest(
        "synthetic-judge",
        "context-judge",
        "fake",
        "example/model",
        revision,
        (
            ModelFile(
                "model.bin", "model.bin", len(data), hashlib.sha256(data).hexdigest()
            ),
        ),
        "MIT",
        ModelSettings("fp32"),
    )


class _Judge:
    identity = JudgeIdentity("fake", "1", "p", "v", "r", 0.15, 0.4)

    def judge(self, request: JudgeRequest, cancelled: Any) -> float:
        return 0.8


_IDENTITY = _Judge.identity


def _adapter(manifest: ModelManifest, load: Any) -> JudgeAdapter:
    return JudgeAdapter(manifest, _IDENTITY, load)


def _contextual_segment() -> JudgeSegment:
    match = Match(
        "entry", "variant", 0, 4, 0, 4, (("synthetic", "category"),), True, True
    )
    occurrence = Occurrence(
        SegmentKey("synthetic", "line"), "blorf", 0, 4, "entry", "variant", match
    )
    return JudgeSegment("blorf", (occurrence,))


def _install(root: Path, manifest: ModelManifest, data: bytes = b"model") -> ModelStore:
    def fetch(url: str, output: Any, cancelled: Any, progress: Any) -> None:
        output.write(data)

    store = ModelStore(root, fetch)
    store.download(manifest, DownloadApproval(store.request(manifest).artifact_key))
    store.activate(manifest, ActivationApproval(manifest.model_id, manifest.revision))
    return store


def test_managed_provider_missing_never_fetches_and_adapter_is_swappable(
    tmp_path: Path,
) -> None:
    calls = []
    store = ModelStore(tmp_path, lambda *args: calls.append(args))
    adapter = _adapter(_manifest(), lambda resolved: _Judge())
    provider = ManagedJudgeProvider(store, adapter)
    with pytest.raises(JudgeSetupBlocker) as error:
        provider.require_judge()
    assert error.value.reason is JudgeUnavailability.MISSING
    assert calls == []
    with pytest.raises(JudgeSetupBlocker) as error:
        classify_occurrences(provider, (JudgeSegment("plain", ()),))
    assert error.value.reason is JudgeUnavailability.MISSING
    provider = ManagedJudgeProvider(
        _install(tmp_path / "available", _manifest()),
        _adapter(_manifest(), lambda resolved: _Judge()),
    )
    result = classify_occurrences(provider, (JudgeSegment("plain", ()),))
    assert result.occurrences == ()
    assert provider.require_judge() is provider


def test_bad_download_is_not_published_and_remains_missing(tmp_path: Path) -> None:
    manifest = _manifest(data=b"pinned")

    def wrong_fetch(url: str, output: Any, cancelled: Any, progress: Any) -> None:
        output.write(b"wrong!")

    model_store = ModelStore(tmp_path, wrong_fetch)
    with pytest.raises(ModelStoreError):
        model_store.download(
            manifest, DownloadApproval(model_store.request(manifest).artifact_key)
        )
    provider = ManagedJudgeProvider(
        ModelStore(tmp_path), _adapter(manifest, lambda resolved: _Judge())
    )
    with pytest.raises(JudgeSetupBlocker) as error:
        provider.require_judge()
    assert error.value.reason is JudgeUnavailability.MISSING


def test_provider_checks_integrity_each_time_without_loading(
    tmp_path: Path,
) -> None:
    manifest = _manifest()
    _install(tmp_path, manifest)
    loaded = []

    def load(resolved: Any) -> _Judge:
        loaded.append(resolved)
        return _Judge()

    adapter = _adapter(manifest, load)
    provider = ManagedJudgeProvider(
        ModelStore(tmp_path, lambda *args: pytest.fail("fetch")), adapter
    )
    assert provider.require_judge() is provider
    assert loaded == []
    assert provider.identity == adapter.identity

    path = tmp_path / "models" / manifest.model_id / manifest.revision / "model.bin"
    path.write_bytes(b"modEl")
    fresh = ManagedJudgeProvider(ModelStore(tmp_path), adapter)
    with pytest.raises(JudgeSetupBlocker) as error:
        fresh.require_judge()
    assert error.value.reason is JudgeUnavailability.CORRUPT
    assert loaded == []


def test_provider_maps_revision_and_load_failures(tmp_path: Path) -> None:
    selected = _manifest("selected")
    _install(tmp_path, selected)
    provider = ManagedJudgeProvider(
        ModelStore(tmp_path), _adapter(_manifest(), lambda resolved: _Judge())
    )
    with pytest.raises(JudgeSetupBlocker) as error:
        provider.require_judge()
    assert error.value.reason is JudgeUnavailability.INCOMPATIBLE

    failing = ManagedJudgeProvider(
        ModelStore(tmp_path),
        _adapter(
            selected, lambda resolved: (_ for _ in ()).throw(RuntimeError("bad graph"))
        ),
    )
    assert failing.require_judge() is failing
    with pytest.raises(JudgeSetupBlocker) as error:
        classify_occurrences(failing, (_contextual_segment(),))
    assert error.value.reason is JudgeUnavailability.INCOMPATIBLE
    assert isinstance(error.value.__cause__, RuntimeError)


def test_contextual_inference_loads_once_and_release_reloads(tmp_path: Path) -> None:
    manifest = _manifest()
    _install(tmp_path, manifest)
    loaded: list[_Judge] = []

    def load(resolved: Any) -> _Judge:
        judge = _Judge()
        loaded.append(judge)
        return judge

    provider = ManagedJudgeProvider(ModelStore(tmp_path), _adapter(manifest, load))
    assert provider.identity == _IDENTITY
    assert provider.require_judge() is provider
    assert loaded == []
    classify_occurrences(provider, (_contextual_segment(),))
    classify_occurrences(provider, (_contextual_segment(),))
    assert len(loaded) == 1
    judge_ref = weakref.ref(loaded[0])
    loaded.clear()
    provider.release()
    gc.collect()
    assert judge_ref() is None
    classify_occurrences(provider, (_contextual_segment(),))
    assert len(loaded) == 1


def test_no_inference_candidates_or_reused_decisions_do_not_load(
    tmp_path: Path,
) -> None:
    manifest = _manifest()
    _install(tmp_path, manifest)
    loads: list[bool] = []

    def load(resolved: Any) -> _Judge:
        loads.append(True)
        return _Judge()

    provider = ManagedJudgeProvider(ModelStore(tmp_path), _adapter(manifest, load))
    assert classify_occurrences(provider, ()).occurrences == ()
    contextual = _contextual_segment()
    unconditional_match = Match(
        "entry", "variant", 0, 4, 0, 4, (("synthetic", "category"),), False, False
    )
    unconditional = Occurrence(
        SegmentKey("synthetic", "line"),
        "blorf",
        0,
        4,
        "entry",
        "variant",
        unconditional_match,
    )
    classify_occurrences(provider, (JudgeSegment("blorf", (unconditional,)),))
    classify_occurrences(
        provider,
        (contextual,),
        reuse=lambda identity, request: ModelDecision(True, 0.9, False),
    )
    assert loads == []


def test_release_waits_for_in_flight_inference(tmp_path: Path) -> None:
    manifest = _manifest()
    _install(tmp_path, manifest)
    entered, finish = threading.Event(), threading.Event()

    class BlockingJudge(_Judge):
        def judge(self, request: JudgeRequest, cancelled: Any) -> float:
            entered.set()
            assert finish.wait(2)
            return 0.8

    provider = ManagedJudgeProvider(
        ModelStore(tmp_path), _adapter(manifest, lambda resolved: BlockingJudge())
    )
    infer = threading.Thread(
        target=lambda: classify_occurrences(provider, (_contextual_segment(),))
    )
    infer.start()
    assert entered.wait(2)
    released = threading.Event()

    def release() -> None:
        provider.release()
        released.set()

    release_thread = threading.Thread(target=release)
    release_thread.start()
    assert not released.wait(0.05)
    finish.set()
    infer.join(2)
    release_thread.join(2)
    assert not infer.is_alive()
    assert not release_thread.is_alive()
    assert released.is_set()


class _Encoding:
    def __init__(self, ids: list[int]) -> None:
        self.ids = ids


class _Tokenizer:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def encode(self, text: str, add_special_tokens: bool = False) -> _Encoding:
        self.calls.append(text)
        return _Encoding(
            [1]
            if text == "Yes"
            else [2]
            if text == "No"
            else list(range(3, len(text) + 3))
        )


class _Meta:
    def __init__(
        self,
        name: str,
        shape: tuple[Any, ...] = (),
        tensor_type: str = "tensor(float16)",
    ) -> None:
        self.name, self.shape, self.type = name, shape, tensor_type


class _Session:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.inputs = [
            _Meta("input_ids", (1, "sequence_length"), "tensor(int64)"),
            _Meta("attention_mask", (1, "total_sequence_length"), "tensor(int64)"),
            _Meta("past_key_values.0.key", (1, 2, "past_sequence_length", 4)),
        ]
        self.outputs = [_Meta("logits"), _Meta("present.0.key")]

    def get_inputs(self) -> list[_Meta]:
        return self.inputs

    def get_outputs(self) -> list[_Meta]:
        return self.outputs

    def run(self, names: list[str], feed: dict[str, Any]) -> list[Any]:
        self.calls.append((names, feed))
        if names == ["present.0.key"]:
            return [np.zeros((1, 2, 5, 4), dtype=np.float16)]
        logits = np.zeros((1, 1, 5))
        logits[0, -1, 1] = 2
        return [logits]


class _FailingSession(_Session):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False

    def run(self, names: list[str], feed: dict[str, Any]) -> list[Any]:
        if names == ["logits"] and not self.failed:
            self.failed = True
            raise RuntimeError("controlled inference failure")
        return super().run(names, feed)


def test_phi_prompt_cache_yes_no_probability_and_neutralization() -> None:
    tokenizer, session = _Tokenizer(), _Session()
    judge = Phi4MiniJudge(
        tokenizer, session, JudgeIdentity("m", "r", "p", "v", "a", 0.15, 0.5)
    )
    request = JudgeRequest(
        Occurrence(
            SegmentKey("synthetic", "line"),
            "text",
            2,
            7,
            "entry",
            "variant",
            Match("entry", "variant", 2, 7, 2, 7, (), True, False),
        ),
        "x blorf y",
        2,
        7,
        ("deity",),
        "speaker <|inject|>",
        "before <|",
        None,
    )
    prefix, suffix = judge.prompt_parts(request)
    assert prefix == PREFIX and prefix.startswith("<|system|>")
    assert "Preceding dialogue: before < |" in suffix
    assert "Optional speaker metadata: speaker < |inject|>" in suffix
    assert "Following dialogue:" not in suffix
    assert "Target occurrence: blorf" in suffix
    assert judge.judge(request, lambda: False) > 0.8
    assert len(session.calls) == 2
    names, feed = session.calls[1]
    assert names == ["logits"]
    assert feed["attention_mask"].shape[1] == judge.prefix_length + len(
        tokenizer.calls[-1]
    )
    assert feed["past_key_values.0.key"] is judge.cache["present.0.key"]


def test_failed_phi_inference_is_unresolved_and_other_occurrence_is_decided() -> None:
    judge = Phi4MiniJudge(
        _Tokenizer(),
        _FailingSession(),
        JudgeIdentity("m", "r", "p", "v", "a", 0.15, 0.5),
    )
    match = Match("e", "v", 0, 1, 0, 1, (("profanity", "mild"),), True, False)
    first = Occurrence(SegmentKey("synthetic", "line"), "text", 0, 1, "e", "v", match)
    second = Occurrence(SegmentKey("synthetic", "line"), "text", 2, 3, "e", "v", match)

    class Provider:
        def require_judge(self) -> Phi4MiniJudge:
            return judge

    result = classify_occurrences(
        Provider(), (JudgeSegment("blorf foo", (first, second)),)
    )
    assert isinstance(result.occurrences[0].outcome, Unresolved)
    assert isinstance(result.occurrences[1].outcome, ModelDecision)
    assert result.occurrences[1].outcome.censor


def test_real_phi_loader_pins_cpu_provider_and_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "tokenizer.json").write_text(
        json.dumps(
            {
                "version": "1.0",
                "truncation": None,
                "padding": None,
                "added_tokens": [],
                "normalizer": None,
                "pre_tokenizer": {"type": "Whitespace"},
                "post_processor": None,
                "decoder": None,
                "model": {
                    "type": "WordLevel",
                    "vocab": {"[UNK]": 0, "Yes": 1, "No": 2},
                    "unk_token": "[UNK]",
                },
            }
        ),
        encoding="utf-8",
    )
    sessions: list[Any] = []

    class Runtime:
        def InferenceSession(self, model: str, providers: list[str]) -> _Session:
            assert model == str(tmp_path / "model.onnx")
            assert providers == ["CPUExecutionProvider"]
            session = _Session()
            setattr(session, "get_providers", lambda: ["CPUExecutionProvider"])
            sessions.append(session)
            return session

    monkeypatch.setattr(phi4_mini, "load_onnxruntime", Runtime)
    resolved = ResolvedModel(phi4_mini.MANIFEST, tmp_path, ())
    adapter = phi4_mini.phi4_mini_adapter(0.42)
    assert adapter.identity.model_id == phi4_mini.MANIFEST.model_id
    judge = adapter.load(resolved)
    assert isinstance(judge, Phi4MiniJudge)
    assert len(sessions) == 1
    assert judge.identity.model_id == phi4_mini.MANIFEST.model_id
    assert judge.identity.model_revision == phi4_mini.MANIFEST.revision
    assert judge.identity.prompt_id and judge.identity.prompt_version
    assert judge.identity.low_confidence_below == 0.42
    request = JudgeRequest(
        Occurrence(
            SegmentKey("synthetic", "line"),
            "text",
            0,
            4,
            "entry",
            "variant",
            Match("entry", "variant", 0, 4, 0, 4, (), True, False),
        ),
        "blorf",
        0,
        4,
        ("deity",),
        None,
        None,
        None,
    )
    assert judge.judge(request, lambda: False) > 0.8

    class WrongRuntime(Runtime):
        def InferenceSession(self, model: str, providers: list[str]) -> _Session:
            session = super().InferenceSession(model, providers)
            setattr(
                session,
                "get_providers",
                lambda: ["CPUExecutionProvider", "CUDAExecutionProvider"],
            )
            return session

    monkeypatch.setattr(phi4_mini, "load_onnxruntime", WrongRuntime)
    with pytest.raises(RuntimeError, match="unexpected ONNX execution providers"):
        adapter.load(resolved)


def test_real_tokenizer_loader_rejects_invalid_tokenizer_file(tmp_path: Path) -> None:
    (tmp_path / "tokenizer.json").write_text("{invalid", encoding="utf-8")
    resolved = ResolvedModel(phi4_mini.MANIFEST, tmp_path, ())
    adapter = phi4_mini.phi4_mini_adapter(DECISION_THRESHOLD)
    with pytest.raises(Exception):
        adapter.load(resolved)
