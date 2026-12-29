# Context-model evaluation lessons
Status: active
Last verified: 2026-12-28
Related: [Issue #93](https://github.com/heaje/muteinous/issues/93)
Retire/promote when: a separate adoption decision or materially broader real-dialogue evaluation supersedes these findings.

## Finding and limitations

Across 434 synthetic TEST items, accuracy differences among the small models
were within noise. Prefix caching improved CPU throughput about 6x with exact
CPU decisions; on GPU, small half-precision differences flipped about 1–3% of
near-threshold decisions. Batching did not help. Independent review found an
earlier prefix-equivalence bookkeeping bug, which was corrected. For
Phi-4-mini, plain ONNX Runtime and GenAI produced identical logits and decisions
on all 590 items, while GenAI was about 1.36x faster on CPU (dual-route
comparison run: p95 about 1.24 s on GenAI vs. 1.68 s on plain ORT). Latency
comparisons must use the same route for every model.

No arm meets the frozen protocol's qualified-for-recommendation gates as
measured: Phi-4-mini misses the full-prompt CPU p95 ceiling on both routes, and
offline loading is unverified for every arm. Prefix reuse makes the
recommended plain-ORT configuration a conditional, post hoc starting point,
not a protocol qualification. CPU p95 gates use the maximum across three
repeats, consistent with the scoring aggregation.

The aggregate real-dialogue spot check estimated always-censor at 87.1%,
Phi-4-mini at 81.7%, and Aion at 74.0%. The two slur-agreement items were not
included in the agreement sample, so their exact effect on the baseline is
unavailable. Phi-4-mini was significantly better
than Aion on one labeller's labels in the 96-item disagreement-set test. This
is one transcript and one labeller, not general accuracy qualification. The
phrase-level censoring unit was decided on 2026-12-23 without new evaluation
([amendment](../../docs/architecture/decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108)); judge value and role when
always-censor is a strong baseline are hypotheses for #109. Combined memory
and latency alongside ASR and aligner are tracked in #110. These limitations
are not resolved by a model choice.

See the [results](../../docs/context-model-evaluation-results.md), the
[evaluation protocol](../../docs/context-model-evaluation.md), and the
[reusable harness](../../benchmarks/context_model/README.md). Phi-4-mini was
provisionally adopted on 2026-12-28
([decision record](../../docs/context-model-decision.md)); adoption is not
qualification, and the limitations above still apply.

## Reproduction / evidence

Use the pinned external workspace and the commands in
[`benchmarks/context_model/README.md`](../../benchmarks/context_model/README.md).
Preserve the frozen `issue-93-v3` prompt, corpus hash, route and thresholds for
comparisons; TEST reruns require the documented freeze gate.

## Recommendation

The [2026-12-08 CPU-only decision](../../docs/architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) governs further qualification and adoption; earlier GPU measurements above are historical only. #93 research is complete, while #97/#109–#110 remain separate adoption/qualification work.

Treat Phi-4-mini plain ORT with prefix reuse as the recommended starting point
for a separate adoption decision only. Rerun with representative data and
compare against always-censor and the intended judge use; do not generalize
the single-transcript spot check.
