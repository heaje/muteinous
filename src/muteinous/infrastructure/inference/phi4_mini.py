"""Phi-4-mini's pinned artifacts, prompt, identity, and CPU ONNX adapter."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from muteinous.core.filtering.judgment import (
    Cancelled,
    ContextJudge,
    JudgeIdentity,
    JudgeInferenceError,
    JudgeRequest,
)

from .context_judge import JudgeAdapter
from .manifest import ModelFile, ModelManifest, ModelSettings
from .models import ResolvedModel
from .runtime import load_onnxruntime

MANIFEST = ModelManifest(
    model_id="phi-4-mini-instruct-onnx-int4-cpu",
    role="context-judge",
    engine="onnxruntime-cpu",
    upstream_repo="microsoft/Phi-4-mini-instruct-onnx",
    revision="fc04c8f93df696602fd9f300a30d1bf2e3081347",
    files=(
        ModelFile(
            "cpu_and_mobile/cpu-int4-rtn-block-32-acc-level-4/model.onnx",
            "model.onnx",
            52_118_230,
            "701aa5d185b6a782bc27104a990dd5b634fa507840b7c42f7ee6f1fb812d0b83",
        ),
        ModelFile(
            "cpu_and_mobile/cpu-int4-rtn-block-32-acc-level-4/model.onnx.data",
            "model.onnx.data",
            4_856_573_952,
            "cb0267fa60befa1a4ade8c98b6d32a3d67f51abbd307c7f793f132e8d9092131",
        ),
        ModelFile(
            "cpu_and_mobile/cpu-int4-rtn-block-32-acc-level-4/tokenizer.json",
            "tokenizer.json",
            15_524_095,
            "382cc235b56c725945e149cc25f191da667c836655efd0857b004320e90e91ea",
        ),
    ),
    license_id="MIT",
    settings=ModelSettings(precision="int4"),
)

SYSTEM = (
    "You classify one explicitly identified occurrence using only the supplied "
    "bounded context and category. Decide whether this occurrence should be "
    "censored under the label guide. Quoted, mentioned, or discussed strong "
    "profanity and slurs are censored just like used ones; keep a word only when "
    "it has a clearly different harmless sense. Mild profanity and deity words "
    "are kept when mentioned, quoted, used as titles, or used literally; emotive, "
    "insulting, and oath uses are censored. Do not infer facts absent from the "
    "context. Answer only `Yes` or `No`, where `Yes` means censor and `No` means "
    "keep."
)
# Research value used with this prompt, selected on DEV; not qualified.
DECISION_THRESHOLD = 0.15
LOW_CONFIDENCE_BELOW = 0.5
_EXAMPLES = (
    (
        "Category: deity\nContext: [[God]], grant us patience.\nTarget occurrence: God\n"
        "Optional speaker metadata: none\nShould this exact occurrence be censored? Answer Yes or No.",
        "No",
    ),
    (
        "Category: profanity-mild\nContext: The [[ass]] brayed in the field.\nTarget occurrence: ass\n"
        "Optional speaker metadata: none\nShould this exact occurrence be censored? Answer Yes or No.",
        "No",
    ),
    (
        "Category: slur-ambiguous\nContext: The pamphlet explains why the word [[retard]] is offensive when used to demean a disabled person.\n"
        "Target occurrence: retard\nOptional speaker metadata: none\nShould this exact occurrence be censored? Answer Yes or No.",
        "Yes",
    ),
    (
        "Category: profanity-mild\nContext: You are a [[damn]] fool.\nTarget occurrence: damn\n"
        "Optional speaker metadata: none\nShould this exact occurrence be censored? Answer Yes or No.",
        "Yes",
    ),
)
PREFIX = (
    "<|system|>"
    + SYSTEM
    + "<|end|>"
    + "".join(
        f"<|user|>{turn}<|end|><|assistant|>{answer}<|end|>"
        for turn, answer in _EXAMPLES
    )
    + "<|user|>"
)


def _safe(text: str) -> str:
    return text.replace("<|", "< |")


def _past_dtype(item: Any, np: Any) -> Any:
    if item.type == "tensor(float16)":
        return np.float16
    if item.type == "tensor(float)":
        return np.float32
    raise ValueError("unsupported past-key-value tensor type")


def request_turn(request: JudgeRequest) -> str:
    lines = [
        f"Category: {_safe(', '.join(request.categories))}",
        f"Context: {_safe(request.marked_context)}",
    ]
    if request.preceding is not None:
        lines.append(f"Preceding dialogue: {_safe(request.preceding)}")
    if request.following is not None:
        lines.append(f"Following dialogue: {_safe(request.following)}")
    target = _safe(request.context[request.target_start : request.target_end])
    lines.extend(
        (
            f"Target occurrence: {target}",
            f"Optional speaker metadata: {_safe(request.speaker) if request.speaker is not None else 'none'}",
            "Should this exact occurrence be censored? Answer Yes or No.",
        )
    )
    return "\n".join(lines)


class Phi4MiniJudge(ContextJudge):
    def __init__(self, tokenizer: Any, session: Any, identity: JudgeIdentity) -> None:
        import numpy as np

        self.tokenizer = tokenizer
        self.session = session
        self.identity = identity
        yes = tokenizer.encode("Yes", add_special_tokens=False).ids
        no = tokenizer.encode("No", add_special_tokens=False).ids
        if len(yes) != 1 or len(no) != 1:
            raise ValueError("Yes and No must each encode to one token")
        self.yes_id, self.no_id = int(yes[0]), int(no[0])
        inputs = session.get_inputs()
        outputs = session.get_outputs()
        names = {item.name for item in inputs}
        self.past_names = tuple(
            sorted(name for name in names if name.startswith("past_key_values."))
        )
        if (
            names != {"input_ids", "attention_mask", *self.past_names}
            or not self.past_names
        ):
            raise ValueError("unsupported graph inputs")
        output_names = {item.name for item in outputs}
        expected = {
            "logits",
            *(
                name.replace("past_key_values.", "present.", 1)
                for name in self.past_names
            ),
        }
        if output_names != expected:
            raise ValueError("unsupported graph outputs")
        self.present_names = tuple(
            name.replace("past_key_values.", "present.", 1) for name in self.past_names
        )
        self._np = np
        prefix_ids = tokenizer.encode(PREFIX, add_special_tokens=False).ids
        self.prefix_length = len(prefix_ids)
        feed = self._feed(prefix_ids, self.empty_past(), 0)
        values = session.run(list(self.present_names), feed)
        self.cache = dict(zip(self.present_names, values, strict=True))

    def empty_past(self) -> dict[str, Any]:
        np = self._np
        empty: dict[str, Any] = {}
        for item in self.session.get_inputs():
            if not item.name.startswith("past_key_values."):
                continue
            dims = tuple(
                dim if isinstance(dim, int) else (1 if index == 0 else 0)
                for index, dim in enumerate(item.shape)
            )
            empty[item.name] = np.zeros(dims, dtype=_past_dtype(item, np))
        return empty

    def _feed(
        self,
        ids: list[int],
        past: Mapping[str, Any],
        prefix_length: int,
    ) -> dict[str, Any]:
        np = self._np
        feed: dict[str, Any] = {
            "input_ids": np.asarray([ids], dtype=np.int64),
            "attention_mask": np.ones((1, prefix_length + len(ids)), dtype=np.int64),
        }
        for name in self.past_names:
            feed[name] = past[name]
        return feed

    def probability(self, ids: list[int], past: Mapping[str, Any] | None) -> float:
        np = self._np
        active_past = self.empty_past() if past is None else past
        prefix_length = 0 if past is None else self.prefix_length
        logits = self.session.run(
            ["logits"], self._feed(ids, active_past, prefix_length)
        )[0]
        last = np.asarray(logits[0, -1], dtype=np.float64)
        if not np.all(np.isfinite(last)):
            raise ValueError("non-finite answer logits")
        yes, no = float(last[self.yes_id]), float(last[self.no_id])
        maximum = max(yes, no)
        ey, en = math.exp(yes - maximum), math.exp(no - maximum)
        return ey / (ey + en)

    def prompt_parts(self, request: JudgeRequest) -> tuple[str, str]:
        return PREFIX, request_turn(request) + "<|end|><|assistant|>"

    def judge(self, request: JudgeRequest, cancelled: Cancelled) -> float:
        del cancelled
        try:
            suffix_text = self.prompt_parts(request)[1]
            ids = self.tokenizer.encode(suffix_text, add_special_tokens=False).ids
            past = {
                name: self.cache[name.replace("past_key_values.", "present.", 1)]
                for name in self.past_names
            }
            return self.probability(ids, past)
        except Exception as exc:
            raise JudgeInferenceError("Phi-4-mini inference failed") from exc


def _load(resolved: ResolvedModel, identity: JudgeIdentity) -> ContextJudge:
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(
        str(resolved.directory / "tokenizer.json")
    ).compile()
    runtime = load_onnxruntime()
    model = resolved.directory / "model.onnx"
    session = runtime.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise RuntimeError("unexpected ONNX execution providers")
    return Phi4MiniJudge(tokenizer, session, identity)


def phi4_mini_adapter(
    low_confidence_below: float = LOW_CONFIDENCE_BELOW,
) -> JudgeAdapter:
    """Build the Phi adapter with its model-specific low-confidence limit."""
    identity = JudgeIdentity(
        MANIFEST.model_id,
        MANIFEST.revision,
        "censor-yes-no",
        "issue-93-v3-app-1",
        "yes-no-first-token-softmax",
        DECISION_THRESHOLD,
        low_confidence_below,
    )
    return JudgeAdapter(MANIFEST, identity, lambda resolved: _load(resolved, identity))
