# Context-model evaluation results

> **2026-12-08:** context judgment is planned for CPU execution only ([decision](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)). GPU material here is historical.

> **2026-12-28:** the maintainer provisionally adopted Phi-4-mini ([decision record](context-model-decision.md), #241). The text below is the research as written before that decision.

Status: completed research measurement for Issue #93, including the Wave 2 addendum and an aggregate-only real-dialogue spot check. Phi-4-mini plain ORT with prefix reuse is the recommended starting point for a separate adoption decision; this report does not adopt a model or approve production integration.

> **Navigation:** Current status, recommendations and unresolved gates remain here. Detailed methods, measurements, provenance and historical records are preserved in linked pages. Original headings are retained for compatibility; the linked sections contain the full evidence, not new approvals.

## Summary and recommendation

On TEST micro accuracy, Phi-4-mini is not significantly different from Qwen3.5-2B (+3.0 pp micro; paired two-sided 95% CI -1.2 to +7.4 pp; two-sided McNemar p=0.213), Qwen3.5-4B (+2.5 pp micro; paired two-sided 95% CI -0.9 to +6.0 pp; two-sided McNemar p=0.207), SmolLM3-3B (+2.1 pp micro; paired two-sided 95% CI -1.8 to +6.0 pp; two-sided McNemar p=0.362). The paired intervals for these positive micro differences include zero. SmolLM3's DEV macro was 75.3% at its selected threshold but 71.0% on TEST; Qwen3.5-0.8B fell from 73.5% to 68.8%. Both drops are consistent with selection optimism on a 156-item DEV set. Gemma 4 E4B has a nominal two-sided McNemar p=0.015 at alpha=0.05; this is one of eight unadjusted comparisons, and its paired micro-accuracy interval does not suggest a gain.

Every one of the eight candidate alternatives fails at least one gate. Gemma 4 E4B's DEV-selected threshold of 0.05 yields 158 false censors on TEST among 192 keep items and a 6.21 GiB peak working set, exceeding the memory gate. The largest candidate gains do not alter the conclusion; adding the larger Wave 2 models did not change the outcome. Phi-4-mini's GenAI-route CPU p95 is 1.24 s; its plain-ORT CPU p95 is higher, and both exceed the 1 s ceiling. The main baseline DEV/TEST and CPU performance rows use GenAI; the plain-ORT Phi-4-mini result was added later, and the original baseline rows were not rescored.

Under the frozen protocol's gates, no arm meets “qualified-for-recommendation” as measured: Phi-4-mini itself fails the 1 s p95 gate on the full prompt on both CPU routes, and the offline-load gate is unverified for every arm. The recommended configuration (plain ORT with prefix reuse) is post hoc, so this recommendation is a conditional starting point, not a protocol qualification.

The only real-data result is always-censor 87.1% > Phi-4-mini 81.7% > Aion 74.0% on one transcript and one labeller's labels. Phi-4-mini wrongly censors 48.7% of labelled keeps (27 labelled keeps; wide 22.5%–75.5% approximate interval). Aion's full-prompt CPU p95 is marginally over the 1 s ceiling (mean 0.997 s; maximum 1.000149 s). Exclamation/oath uses account for the largest share of Phi-4-mini's errors. Its exclamation accuracy is 39.3%; Qwen3.5-4B is 39.3%, SmolLM3-3B is 45.2%, and, excluding the near-always-censor Gemma 4 E4B (86.9% accuracy while censoring 158 of 192 keep items), the best of the other eight arms is Qwen3.5-2B at 50.0%. Always-censor would score 242/434 = 55.8% on synthetic TEST (242 censor / 192 keep). Animal is the lowest-accuracy subtype for Phi-4-mini, Aion 2.3B, and Qwen3.5-4B. Animal/idiom subtypes and paired examples are also unreliable; the best selected-threshold result is 4 of 30 fully correct pairs.

<!-- BEGIN MANAGED PHI-AION TRADEOFF -->
This research identifies Phi-4-mini on plain ONNX Runtime with prefix reuse behind a thin judge interface (one small function: marked word plus context, returning censor or keep) as the recommended starting point for a separate adoption decision. This research adopts nothing; adoption and integration remain a separate gate. On synthetic TEST, Phi-4-mini has higher macro accuracy than Aion (69.7% vs 66.4%), but this difference is not significant. In the private real-dialogue spot check, the only real-data result is always-censor 87.1% > Phi-4-mini 81.7% > Aion 74.0%; the model accuracy intervals overlap. Phi-4-mini is significantly better than Aion on one labeller's labels on the 96-item disagreement set (66 correct vs 30; exact two-sided McNemar p=0.000306, covering every discordant item among the 468 hits). With prefix reuse, both pass the 1 s CPU p95 gate (0.258 s vs 0.167 s); the recommendation relies on the CPU configuration, whose prefix/full decisions had maximum absolute difference 0 at the printed precision. GPU prefix/full comparisons show small half-precision differences that flip about 1–3% of near-threshold decisions, with accuracy changes within ±0.9 pp and no significant McNemar result. Aion remains the lighter alternative: CPU prefix peak working set is 2.429 GB vs 3.852 GB, and GPU per-process dedicated peak memory is 1855.9 MB vs 5528.5 MB. Aion fails the synthetic false-keep gate on 211 deity/profanity-mild/profanity-strong censor items (72/211 = 34.1% vs Phi-4-mini 68/211 = 32.2%; difference +1.9 pp; one-sided 95% upper bound +6.5 pp). The combined ASR/aligner footprint was not measured; retain Aion as the lighter alternative if that combined footprint makes Phi-4-mini unacceptable and its miss rate is tolerable. How much value a judge adds when always-censor is a strong baseline is an untested hypothesis, not a conclusion from this single spot check. False-keeps are safety-relevant: these are items that should be censored but were kept. These model-only results make no end-user memory-headroom claim.

### Options if the maintainer chooses

- **Recommended starting point for a separate adoption decision:** Phi-4-mini on plain ONNX Runtime with prefix reuse, behind a thin judge interface (one small function: marked word plus context, returning censor or keep). This research itself adopts nothing; adoption and integration remain a separate gate.
- Keep per-model prefix-cache code behind that interface: Phi-4-mini uses a declared float16 KV cache and no `position_ids`; Aion uses fused RoPE with implicit cached positions.
- Retain Aion 2.3B as the lighter alternative if the unmeasured combined ASR/aligner footprint makes Phi-4-mini unacceptable and Aion's miss rate is tolerable.
- **Untested idea:** try a stricter Aion threshold; it might reduce false-keeps at the cost of more false-censors. No threshold result is claimed.

Other tested models do not change the recommended starting point. SmolLM3-3B remains a useful third synthetic data point; real-dialogue evidence is limited to the one-transcript spot check below, not a general accuracy estimate. No model resolves the remaining exclamation/oath-use and paired-example weakness. Prompt/label-guide redesign, a rules-plus-model hybrid, and fine-tuning remain untested follow-up options, not recommendations; any prompt redesign requires a new untouched TEST split. Post hoc DEV checks on three GPU arms found decision changes under tested instruction paraphrases, truncations, and duplicated lines. On TEST, models gave both occurrences the same decision in 24–30 of 30 complementary pairs despite different labels; they did not reliably separate the occurrences by marker, an observation rather than a causal claim.

| Model | Pros | Cons / tradeoffs |
| --- | --- | --- |
| Phi-4-mini | Recommended starting point for a separate adoption decision; higher synthetic TEST macro accuracy (69.7% vs 66.4%, not significant); real-dialogue reweighted accuracy 81.7% versus Aion 74.0%, but below always-censor at 87.1%; significantly better than Aion on one labeller's labels in the disagreement-set test (66/96 vs 30/96; p=0.000306); CPU prefix p95 0.258 s, under the 1 s gate. | Higher CPU prefix peak working set (3.852 GB), GPU per-process dedicated peak (5528.5 MB), and pinned model-file acquisition size (4.59 GiB); reweighted false-censor rate is 48.7% (22.5–75.5% CI), based on only 27 labelled keeps. |
| Aion 2.3B | Lower CPU prefix peak working set (2.429 GB), GPU per-process dedicated peak (1855.9 MB), and pinned model-file acquisition size (1.22 GiB); CPU prefix p95 0.167 s, under the 1 s gate. | Lower synthetic TEST macro accuracy (66.4% vs 69.7%, not significant); lower real-dialogue reweighted accuracy (74.0% vs 81.7%); 26.9% reweighted false-keep rate and more misses of labelled censor items, especially mild-profanity and deity. |
<!-- END MANAGED PHI-AION TRADEOFF -->

| Candidate | TEST CPU micro / macro | TEST GPU micro / macro | False-keep gate | CPU p95 full / prefix (s) | GPU p95 full / prefix (s) | Peak working set CPU full / prefix; GPU full / prefix | Batching feasibility | Licence/source note |
| --- | --- | --- | --- | ---: | ---: | --- | --- | --- |
| Phi-4-mini | 67.7% / 69.7% | 67.5% / 69.2% | Baseline | 1.665 / 0.258 | 0.266 / 0.093 | 3.90 / 3.85; GPU 4.83 / 4.83 GiB | Feasible; right-padded and equal-length tested; max 1.130x | MIT conversion/base; official Microsoft conversion |
| Aion 2.3B | 64.3% / 66.4% | 64.5% / 66.8% | Fail (72/211 = 34.1% vs 68/211 = 32.2%; +1.9 pp diff; +6.5 pp upper bound; 211 deity/mild/strong censor items) | 0.997 / 0.167 | 0.124 / 0.068 | 2.43 / 2.43; GPU 1.58 / 0.95 GiB | Not batchable (last-position-only logits); concurrent sessions are not batching | Microsoft MIT research screen; CPU forward pass succeeded |

The compact table's CPU and GPU p95 full/prefix values are means across the three prefix-experiment repeats; the original baseline p95 is from GenAI. Other candidates use plain ORT. Gate verdicts use maximum repeat p95, not these means. The same-route latency comparison is reported below. Prefix reuse cut CPU p95 about 6x (5.953–6.445x) and GPU p95 about 2–4x (1.821–2.865x on the host path; 2.310–4.276x with IO-binding), with CPU decisions unchanged (maximum absolute difference 0 at the printed precision). GPU prefix/full comparisons show small half-precision differences that flip about 1–3% of near-threshold decisions, with accuracy changes within ±0.9 pp and no significant McNemar result; the recommendation rests on the CPU configuration. It brings Phi-4-mini and SmolLM3-3B under the 1 s CPU gate. The GPU addendum compares three WebGPU execution paths with their CPU counterparts on frozen thresholds. GPU batching was tested only and did not materially help; the CPU latency reduction came from prefix reuse. The GPU results provide separate accuracy, gate, performance, and determinism evidence; batching gave at most 1.13x (Phi-4-mini, batch 2), and Aion could not be batched. It does not establish behavior on other GPUs or platforms.

## Method, scope, and reproducibility

[Read the full retained section](context-model-evaluation-results-method-provenance.md#method-scope-and-reproducibility).

### Deviations from the protocol

[Read the full retained section](context-model-evaluation-results-method-provenance.md#deviations-from-the-protocol).

## Candidate provenance and screening

[Read the full retained section](context-model-evaluation-results-method-provenance.md#candidate-provenance-and-screening).

### Model acquisition size (on-disk, pinned files as downloaded)

[Read the full retained section](context-model-evaluation-results-method-provenance.md#model-acquisition-size-on-disk-pinned-files-as-downloaded).

## DEV and TEST results

[Read the full retained section](context-model-evaluation-results-measurements.md#dev-and-test-results).

## DEV scores at selected thresholds

[Read the full retained section](context-model-evaluation-results-measurements.md#dev-scores-at-selected-thresholds).

## DEV scores at fixed threshold 0.5

[Read the full retained section](context-model-evaluation-results-measurements.md#dev-scores-at-fixed-threshold-05).

## TEST results at each DEV-selected threshold

[Read the full retained section](context-model-evaluation-results-measurements.md#test-results-at-each-dev-selected-threshold).

## TEST scores at fixed threshold 0.5

[Read the full retained section](context-model-evaluation-results-measurements.md#test-scores-at-fixed-threshold-05).

## Selected-threshold TEST precision, recall, and error-rate Wilson 95% CIs

[Read the full retained section](context-model-evaluation-results-measurements.md#selected-threshold-test-precision-recall-and-error-rate-wilson-95-cis).

## Macro accuracy and false-keep gates (selected-threshold TEST)

[Read the full retained section](context-model-evaluation-results-measurements.md#macro-accuracy-and-false-keep-gates-selected-threshold-test).

## Selected-threshold TEST category accuracy

[Read the full retained section](context-model-evaluation-results-measurements.md#selected-threshold-test-category-accuracy).

## Selected-threshold TEST subtype accuracy

[Read the full retained section](context-model-evaluation-results-measurements.md#selected-threshold-test-subtype-accuracy).

## Selected-threshold TEST calibration and discrimination

[Read the full retained section](context-model-evaluation-results-measurements.md#selected-threshold-test-calibration-and-discrimination).

## Paired comparison with the baseline (TEST, selected thresholds)

[Read the full retained section](context-model-evaluation-results-measurements.md#paired-comparison-with-the-baseline-test-selected-thresholds).

## Summary evidence (selected thresholds unless stated)

[Read the full retained section](context-model-evaluation-results-measurements.md#summary-evidence-selected-thresholds-unless-stated).

## Decision stability at each DEV-selected threshold (fixed 20-item DEV probe)

[Read the full retained section](context-model-evaluation-results-measurements.md#decision-stability-at-each-dev-selected-threshold-fixed-20-item-dev-probe).

## Performance and non-accuracy gates

[Read the full retained section](context-model-evaluation-results-measurements.md#performance-and-non-accuracy-gates).

## p95 latency across three repeats

[Read the full retained section](context-model-evaluation-results-measurements.md#p95-latency-across-three-repeats).

## Determinism evidence (fixed 20 DEV items)

[Read the full retained section](context-model-evaluation-results-measurements.md#determinism-evidence-fixed-20-dev-items).

## Determinism and offline-load gate (selected-threshold decision probe)

[Read the full retained section](context-model-evaluation-results-measurements.md#determinism-and-offline-load-gate-selected-threshold-decision-probe).

## Comparisons, gates, and interpretation

The paired comparison table separates micro accuracy from macro accuracy. Micro differences are descriptive and use two-sided 95% paired bootstrap CIs; the accuracy gate instead uses the one-sided 95% lower bound for the candidate-minus-baseline macro difference and passes only when that bound is at least -3.0 pp. The false-keep gate uses the one-sided 95% upper bound and passes only when it is at most +3.0 pp, for the restricted scope above. Qwen3.5-2B fails the macro gate after the estimand correction; its higher micro point estimate does not override that result. Qwen3.5-4B and SmolLM3-3B pass the macro margin but fail the false-keep margin and the 1.00 s p95 ceiling. Phi-4-mini is also above the p95 ceiling on both CPU routes: 1.24 s on GenAI and 1.68 s on plain ORT (both from the dual-route comparison run); the other CPU candidates' p95 values use plain ORT. Qwen3.5-4B also has unresolved conversion terms.

The protocol's memory gate is 6 GB (decimal), equivalent to about 5.59 GiB; working-set measurements are reported in GiB. Gemma 4 E4B peaks at 6.21 GiB, exceeding a 6 GiB gate (about 6.44 GB) and, equivalently, 6.67 GB exceeds the protocol's 6 GB gate. The pagefile column reports MB, following the field's units in `perf-all.json`.

Across the fixed 20-item DEV decision probe, no model changed any Yes/No decision in the reported comparisons. The 0/40 default-run flip count compares default-2 and default-3 separately with default-1 (2 × 20 items); the maximum default-run logit difference, by contrast, is computed across all three pairings (3 × 20 item-pairs). The 0/20 count compares the single-thread process with default-1. Qwen3.5-4B is decision-level stable on this probe despite a maximum one-thread logit difference of 0.015625. The generated table gives the individual per-model decision-stability and offline-load verdicts: offline execution was not separately documented, so the combined deterministic-and-loadable-offline gate remains unverified for every arm.

Nothing is adopted by this research. The recommended starting point for a separate adoption decision is Phi-4-mini on plain ORT with prefix reuse behind a thin judge interface; Aion 2.3B remains the lighter alternative. No other tested model beat either on accuracy and speed together. SmolLM3-3B is a third data point, not a candidate unless the maintainer decides otherwise. The results do not establish a Pareto winner, and no Pareto analysis is claimed. A gate failure is a protocol outcome, not a general judgment of model quality.

## Runtime findings relevant to Issue #105

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#runtime-findings-relevant-to-issue-105).

### Phi-4-mini on both runtime routes

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#phi-4-mini-on-both-runtime-routes).

## GPU addendum (AMD Radeon RX 7900 XT, Windows)

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#gpu-addendum-amd-radeon-rx-7900-xt-windows).

### Run and environment

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#run-and-environment).

### GPU versus CPU accuracy and decision agreement

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#gpu-versus-cpu-accuracy-and-decision-agreement).

### TEST gates versus Phi-4-mini GPU

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#test-gates-versus-phi-4-mini-gpu).

### GPU and CPU performance

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#gpu-and-cpu-performance).

### GPU determinism

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#gpu-determinism).

### GPU smoke observations

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#gpu-smoke-observations).

### GPU batching (parallel decisions)

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#gpu-batching-parallel-decisions).

### Prefix reuse (cached prompt prefix)

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#prefix-reuse-cached-prompt-prefix).

### Post hoc robustness checks

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#post-hoc-robustness-checks).

#### CPU arms (all nine)

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#cpu-arms-all-nine).

#### GPU arms (separate comparison)

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#gpu-arms-separate-comparison).

### Real-dialogue spot check

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#real-dialogue-spot-check).

### Scope and limitations

[Read the full retained section](context-model-evaluation-results-extended-evidence.md#scope-and-limitations).

## Limits, omissions, and approvals

- The main evaluation is a synthetic, generic word-in-context corpus. Beyond the limited one-transcript spot check above, no broader real-line accuracy, multilingual, cross-machine/platform, or ASR/aligner coexistence evaluation was performed. One Windows PC does not establish general performance. “God” appears in 40 of 120 deity TEST items with exact casing, and in 41 items case-insensitively (about 34%). TEST is imbalanced: 242 censor and 192 keep labels. Follow-ups: phrase-level censoring unit (#108); judge role when always-censor is a strong baseline (#109); memory and latency alongside ASR and aligner (#110). **Dated note (2026-12-23):** the phrase unit has since been decided without the new-TEST evaluation; the judge's behaviour with a marked phrase is untested. See the [#108 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108).
- Three TEST items (`test-deity2-p01`, `test-deity2-026`, and `test-deity2-055`) were rewritten by their authors after review due to few-shot leakage and were not re-reviewed. Two slur items (`test-slur-010` and `test-slur-012`) replaced former coon-sense items; these changes are part of corpus history, not independent relabelling review.
- DEV is small; TEST uncertainty and sparse subtype cells limit ranking. Subtype cells have no uncertainty intervals and are descriptive; cells with fewer than 10 observations are shown as correct/total counts rather than percentages. Label agreement was below 80% in both review rounds; labels are not independently annotated ground truth. Threshold selection is DEV-specific and is not evidence of stability under distribution shift.
- The protocol's four robustness checks were originally not run. Later post hoc coordinator-defined checks covered only three GPU arms on DEV; variants were not frozen in advance and were not protocol-specified. The corpus is synthetic, small, and the three paraphrases are hand-written, so the checks are not exhaustive. DEV has no eligible repeated-occurrence pairs; the 30 TEST-only pairs were analyzed by read-only recomputation of existing TEST scores, not new scoring.
- No separate deterministic-prefilter arm or filtering-input-signature identity is recorded. The supplied results cover model-only arms, not the product's prefilter-plus-model configuration.
- Not provided: ROC/PR curves (only AUC), fixed input-length distribution, Pareto analysis, throughput at one and N threads, private bytes, runtime/package disk footprint, and min/median/max across repeats for measurements other than p95 latency. Wheel hashes remain unavailable. The table generators and checkers are not part of this repository; committed `benchmarks/context_model/results/` files are the evidence. Harness README commands reproduce the available measurements; pinned model-file acquisition sizes are reported above. Per-file hashes and raw per-item outputs remain outside the repository.
- Performance is from repeated measurement on this machine, not a broad latency or scaling qualification. The reported p95/working-set summaries are not an ASR/aligner concurrency result. Issue #110 tracks evaluating memory and latency alongside ASR and aligner.
- Research-screen licensing/provenance is not legal review. Qwen3.5-2B and Qwen3.5-4B conversion terms remain unresolved; Ministral base licence text still requires verification before adoption.

| Approval boundary | Recorded disposition |
| --- | --- |
| Candidate downloads and local timing | Protocol ledger records approval for downloads only from the pinned set after re-checking latest repositories, and approval for local timing on the Windows 11 PC; the ledger dates the instructions to the 2026-12-02/03 session. Wave 2 followed the pinned-scope condition. |
| Runtime packages and execution | Approved only after protocol commitment and in an isolated environment, as recorded in the protocol ledger; execution followed that condition. |
| GPU runs | Maintainer instruction in the 2026-12-03/04 session: run the GPU smoke test and then full GPU DEV and TEST runs for Aion 2.3B, Phi-4-mini and SmolLM3-3B on one AMD GPU with the WebGPU plugin. The plugin install in an isolated environment outside the repository fell under the protocol ledger's runtime-package approval. |
| Batching and prefix reuse | Maintainer instruction in the 2026-12-03/04 session: run the batching and prefix-reuse experiments. |
| Plain-ORT Phi-4-mini arm | Maintainer instruction in the 2026-12-03/04 session: run the plain-ORT Phi-4-mini arm. |
| Post hoc robustness checks | Maintainer instruction in the 2026-12-03/04 session: run the post hoc robustness checks. |
| Private real-audiobook spot check | Maintainer instruction in the 2026-12-03/04 session: allow local read-only use of a private real-audiobook ASR transcript (one profane novel, ASR word-level transcript), kept outside the repository, for an aggregate-only spot check; no source text, title, IDs, or timestamps in the repository. |
| Evaluation harness | Maintainer instruction in the 2026-12-03/04 session: commit the evaluation harness under `benchmarks/context_model/`. |
| Model adoption and production integration | Not approved; requires a later maintainer decision. |
| External post | Maintainer instruction in the 2026-12-03/04 session: one external post to Issue #105, with the summary note approved after the draft was shown. |
| Merge and Issue closure | Not delegated; retained by the maintainer. |

The protocol ledger's “External posts: not approved” reflects the pre-measurement state and is superseded for that one Issue #105 note only. Merge and Issue closure remain with the maintainer.
