# Context-model evaluation lessons
Status: active
Last verified: 2026-12-04
Related: [Issue #93](https://github.com/heaje/muteinous/issues/93)
Retire/promote when: a separate adoption decision or materially broader real-dialogue evaluation supersedes these findings.

## Finding and limitations

Across 434 synthetic TEST items, accuracy differences among the small models
were within noise. Prefix caching improved CPU throughput; batching did not
help. For Phi-4-mini, plain ONNX Runtime and GenAI produced identical logits
and decisions on all 590 items, while GenAI was about 1.36x faster on CPU
(p95 about 1.24 s vs. 1.68 s). Latency comparisons must use the same route for
every model.

The aggregate real-dialogue spot check found Phi-4-mini significantly better
than Aion on the sampled profane novel, while always-censor beat both there.
This is one book and one labeller, not general accuracy qualification. A
single-word marker does not reliably identify phrases, and occurrence markers
do not reliably separate complementary occurrences. These are design limits,
not resolved by a model choice.

See the [results](../../docs/context-model-evaluation-results.md), the
[evaluation protocol](../../docs/context-model-evaluation.md), and the
[reusable harness](../../benchmarks/context_model/README.md). Nothing is
adopted.

## Reproduction / evidence

Use the pinned external workspace and the commands in
[`benchmarks/context_model/README.md`](../../benchmarks/context_model/README.md).
Preserve the frozen `issue-93-v3` prompt, corpus hash, route and thresholds for
comparisons; TEST reruns require the documented freeze gate.

## Recommendation

Treat Phi-4-mini plain ORT with prefix reuse as a candidate starting point for
a separate adoption decision only. Rerun with representative data and compare
against always-censor and the intended judge use; do not generalize the
single-book spot check.
