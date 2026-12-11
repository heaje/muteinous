# Context-model evaluation results

> **2026-12-08:** context judgment is planned for CPU execution only ([decision](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)). GPU material here is historical.

Status: completed research measurement for Issue #93, including the Wave 2 addendum and an aggregate-only real-dialogue spot check. Phi-4-mini plain ORT with prefix reuse is the recommended starting point for a separate adoption decision; this report does not adopt a model or approve production integration.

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

The scoring method followed the amended `issue-93-v3` protocol in [context-model-evaluation.md](context-model-evaluation.md): each model received one marked occurrence and bounded context in prompt formats hand-written to follow each model's published chat template; the rendered prompts were not mechanically compared with the pinned `chat_template` files. Classification used the first-answer-token Yes/No logit comparison. Thresholds were selected on DEV using the protocol's category-macro accuracy objective and tie rule, then frozen before TEST scoring. A prediction with full-vocabulary Yes+No mass below 0.5 or a failed pass is unresolved and counted as an error; the supplied TEST results record no unresolved items.

The retained research code and compact artifacts are in the [context-model evaluation harness](../benchmarks/context_model/README.md).

- Corpus SHA-256: `ff1d8203e0c07ea5791069b22433a075c6d74ac672008ca4db97f17f7f0b028f`. DEV has 160 items, with the four prescribed few-shot items excluded, leaving 156 scored per model. TEST has 434 items; 22 (5.1%) are underdetermined. All model reports show 156 scored DEV items with zero errors, and 434 TEST items with zero errors.
- Wave 1 consisted of Phi-4-mini plus Aion 2.3B, Qwen3.5-0.8B, Qwen3.5-2B, Gemma 4 E2B, and Ministral 3 3B. The later Wave 2 addendum adds Qwen3.5-4B, Gemma 4 E4B, and SmolLM3-3B. The combined TEST JSON contains nine arms evaluated on the same 434 items.
- The original threshold freeze and Wave 1 measurements predate Wave 2. Wave 2 is transparently reported as a later addendum; it is not represented as part of the original pre-registered comparison.
- Route disclosure: the original Phi-4-mini DEV/TEST scoring and main performance baseline rows used ONNX Runtime GenAI 0.20.0, while the other CPU candidate arms used plain ONNX Runtime 1.32.0. A plain-ORT Phi-4-mini arm was added after the fact at the same DEV-selected threshold; its accuracy and gate results match the GenAI route, while its CPU latency differs. The records do not state why the original baseline runs used GenAI despite the protocol's primary plain-ORT route and specified additional GenAI measurement. The original baseline rows were not rescored.
- The coordinator later ran post hoc robustness variants on DEV for the three GPU arms only. The variants were not frozen in advance and were not specified by the protocol; the reported checks do not extend the original pre-registered evidence.
- Run metadata records evaluation-repository HEAD `05f95d7cc6eb56f02ebfd584b89a99f63960ebe5` for Wave 1 and `471dc7456996ba193b919db9bca2bc33c523199b` for Wave 2. The results document's repository worktree is based on commit `471dc7456996ba193b919db9bca2bc33c523199b`.
- A post-TEST review corrected the gate calculation to match the frozen **macro-accuracy** estimand. This changes the Qwen3.5-2B accuracy-margin outcome from Pass to Fail. The correction changes gate interpretation, not prompts, thresholds, item classifications, or the reported micro-accuracy.
- Reported ordinary accuracy intervals are two-sided 95% Wilson score confidence intervals. Paired gate comparisons use category-stratified item bootstrap, 10,000 resamples and seed `20261203`; the relevant gate quantities are explicitly one-sided 95% bounds. Exact paired McNemar tests are two-sided. These interval types are not interchangeable.
- The separate false-keep gate is not the overall false-keep rate in the score tables: its scope is censor items in deity, mild profanity, and strong profanity, excluding ambiguous slurs. The paired-comparison JSON gives 211 in-scope censor items. The headline all-censor false-keep rates use 242 items, including the slur category.
- Run records specify ONNX Runtime 1.32.0 and ONNX Runtime GenAI 0.20.0 for Phi-4-mini; NumPy 2.5.5, tokenizers 0.23.3 and Python 3.14.10. CPU-only Windows 11 (`10.0.26300`), AMD64 Family 26 Model 68, 24 logical CPUs and 32.0 GB RAM were recorded. OMP/ORT thread environment variables were unset for ordinary runs; runtime default intra-op threading was used, but its actual thread count was not recorded.
- The retained manifest lists 89 artifact files (21,335,045,940 bytes), all marked verified and none failed. Per-file sizes/hashes remain in the external evaluation manifest rather than being repeated here. Wheel hashes and a contemporaneous command log are unavailable in the inspected run records; exact measurement commands are documented in the [context-model benchmark README](../benchmarks/context_model/README.md).

Initial maintainer agreement was 47/62 (75.8%); round-two agreement on 47 changed items was 32/47 (68.1%). These are review-agreement statistics, not independent ground-truth accuracy. The synthetic corpus remains author-drafted with maintainer review.

### Deviations from the protocol

- **Phi runtime route:** the original baseline accuracy and performance runs used GenAI while candidate CPU arms used plain ORT. The plain-ORT Phi-4-mini arm was added after the fact; the retained records do not state why the original baseline was run on GenAI, and the original baseline rows were not rescored.
- **Wave 2 timing:** Qwen3.5-4B, Gemma 4 E4B, and SmolLM3-3B were added after the Wave 1 threshold freeze and are a later addendum, not part of the original pre-registered arm set.
- **Post-TEST gate correction:** the comparison was corrected to use the frozen macro-accuracy estimand; this changes Qwen3.5-2B's accuracy-gate verdict to Fail, without changing its scores or thresholds.
- **Post hoc robustness checks:** the four protocol checks were originally not run. Coordinator-defined variants were later scored on DEV only for three GPU arms; the variants were not frozen in advance, the protocol did not define the paraphrases/truncation levels/metadata variants, and no other models were covered. The post hoc results and the absence of eligible DEV repeated-occurrence pairs are detailed below.
- **No prefilter arm:** only model-alone arms were measured; the protocol's separate deterministic-prefilter-plus-model arm was not run.
- **Prompt-template verification:** prompt formats were hand-written to follow each model's published chat template; rendered prompts were not mechanically compared with the pinned `chat_template` files, although the protocol requires reading `chat_template.jinja`.
- **Unmeasured protocol metrics:** fixed input-length distribution, throughput at one and N threads, private bytes, and runtime/package disk footprint were not measured/reported; pinned model-file acquisition size is reported in the candidate provenance section. Exact measurement commands are documented in the [context-model benchmark README](../benchmarks/context_model/README.md); wheel hashes are unavailable. ROC/PR curves were not retained; only their AUC summaries are available. Min/median/max across repeats are available only for p95 latency (other latency/resource measures are not reported with repeat-wise min/median/max). No Pareto analysis was performed.
- **SmolLM3 rendering:** the non-thinking prompt format was hand-written to follow its published chat template; the rendered prompt was not mechanically compared with the pinned `chat_template` file. Equivalent behavior across arms was not verified.
- **Threshold-grid edge:** Gemma 4 E2B and Gemma 4 E4B selected the lower grid edge 0.05; those thresholds may reflect a boundary optimum rather than an interior optimum.

## Candidate provenance and screening

The revisions and research-screen statuses below follow the frozen protocol and retained artifact manifest. “CLEAN” means only the protocol's research screen; it is not legal clearance or redistribution permission.

| Arm | Pinned repository revision | Export / screen position |
| --- | --- | --- |
| Phi-4-mini (baseline) | `microsoft/Phi-4-mini-instruct-onnx` @ `fc04c8f93df696602fd9f300a30d1bf2e3081347` | Official Microsoft conversion; MIT conversion and base; ONNX Runtime GenAI format. |
| Aion 2.3B | `microsoft/Aion-1.0-Instruct-2.3B-ONNX-WebGPU` @ `1677687f0a7ff7d635dbaf2d00e82f5fa5d42c7b` | Microsoft MIT screen; CPU forward pass succeeded. |
| Qwen3.5-0.8B | `onnx-community/Qwen3.5-0.8B-ONNX` @ `8fe9dbe3fb39fe902e18df9be84b6a0ac77ae0f6` | Community export; Apache-2.0 declared for base, but conversion repository has no LICENSE file; nevertheless the protocol screened it CLEAN. This differs from the 2B/4B conversion status and is an inconsistency to resolve before adoption. |
| Qwen3.5-2B | `onnx-community/Qwen3.5-2B-ONNX` @ `315216e893038beefcc6eba41ac168913dd0d879` | Base Apache-2.0; conversion repository has no licence declaration; conversion remains unconfirmed. |
| Gemma 4 E2B | `onnx-community/gemma-4-E2B-it-qat-mobile-ONNX` @ `a7f19b0ab28252b77cea830f52b8290b2479c87d` | Community Q2F16 conversion; research screen CLEAN based on linked Google Apache-2.0 terms. Quantization may affect quality. |
| Ministral 3 3B | `mistralai/Ministral-3-3B-Instruct-2512-ONNX` @ `70cdb6cc25c5aef29d01975fdc85a72f3f19b6a4` | Community conversion; model card warns testing is incomplete; base licence text had not been read and must be verified before adoption. |
| Qwen3.5-4B | `onnx-community/Qwen3.5-4B-ONNX` @ `23ac3352f288351eddcdf141b32f4f66587f7e2d` | Export repository declares no licence; base is Apache-2.0; conversion remains unconfirmed. The pre-download screen noted a duplicate size/hash anomaly; file verification does not resolve terms or provenance. |
| Gemma 4 E4B | `onnx-community/gemma-4-E4B-it-qat-mobile-ONNX` @ `8bd93f348b091ba6976d502da00350b4ce133f36` | Community Q2F16 conversion; protocol screen CLEAN under linked Google Apache-2.0 terms. |
| SmolLM3-3B | `HuggingFaceTB/SmolLM3-3B-ONNX` @ `583cadea149c60c0a737786f61ace5775e165d99` | HuggingFaceTB is the model's vendor organisation; the protocol listed this as a community ONNX export. Apache-2.0 is declared, but the repository has no LICENSE file; screen CLEAN. |

Wave 2 repository pins were resolved from the vendor/export repositories at download time. The manifest records each downloaded file's size, SHA-256 and hub Git-blob digest where available; all 89 entries are marked verified against hub metadata. The manifest also contains Aion's resolved file list and hashes, which were still TBD in the protocol's earlier screening table.

### Model acquisition size (on-disk, pinned files as downloaded)

| Model | On-disk acquisition size (GiB) |
| --- | ---: |
| Aion 2.3B | 1.22 |
| Gemma 4 E2B | 2.16 |
| Gemma 4 E4B | 3.13 |
| Ministral 3 3B | 2.28 |
| Phi-4-mini | 4.59 |
| Qwen3.5-0.8B | 0.56 |
| Qwen3.5-2B | 1.31 |
| Qwen3.5-4B | 2.62 |
| SmolLM3-3B | 1.99 |

GiB uses 2^30 bytes. The Qwen3.5-4B manifest paths for its tokenizer files differ from the on-disk `base/` paths; both files' byte sizes match.

For SmolLM3-3B, the non-thinking prompt format was hand-written to follow its published chat template; the rendered prompt was not mechanically compared with the pinned `chat_template` file. The reports do not establish equivalent non-thinking behavior across models.

## DEV and TEST results

The table generators and checkers are not part of this repository. The committed `benchmarks/context_model/results/` files are the evidence; the commands documented in that harness README reproduce the underlying retained measurements where applicable. Micro accuracy is pooled item accuracy; macro accuracy is the mean of category accuracies and is the accuracy gate estimand.

## DEV scores at selected thresholds


| Arm | DEV threshold | n | Micro accuracy | Macro accuracy |
| --- | --- | --- | --- | --- |
| Phi-4-mini | 0.15 | 156 | 107/156 (68.6%) | 69.7% |
| Aion 2.3B | 0.40 | 156 | 103/156 (66.0%) | 66.9% |
| Qwen3.5-0.8B | 0.45 | 156 | 113/156 (72.4%) | 73.5% |
| Qwen3.5-2B | 0.10 | 156 | 107/156 (68.6%) | 68.7% |
| Gemma 4 E2B | 0.05 | 156 | 101/156 (64.7%) | 64.3% |
| Ministral 3 3B | 0.50 | 156 | 104/156 (66.7%) | 67.5% |
| Qwen3.5-4B | 0.35 | 156 | 110/156 (70.5%) | 69.5% |
| Gemma 4 E4B | 0.05 | 156 | 100/156 (64.1%) | 64.3% |
| SmolLM3-3B | 0.75 | 156 | 117/156 (75.0%) | 75.3% |



## DEV scores at fixed threshold 0.5


| Arm | Micro accuracy | Macro accuracy |
| --- | --- | --- |
| Phi-4-mini | 102/156 (65.4%) | 66.2% |
| Aion 2.3B | 99/156 (63.5%) | 64.0% |
| Qwen3.5-0.8B | 102/156 (65.4%) | 66.8% |
| Qwen3.5-2B | 86/156 (55.1%) | 55.8% |
| Gemma 4 E2B | 91/156 (58.3%) | 58.5% |
| Ministral 3 3B | 104/156 (66.7%) | 67.5% |
| Qwen3.5-4B | 105/156 (67.3%) | 66.3% |
| Gemma 4 E4B | 85/156 (54.5%) | 54.6% |
| SmolLM3-3B | 115/156 (73.7%) | 74.6% |



## TEST results at each DEV-selected threshold


| Arm | t | Micro accuracy (two-sided 95% Wilson CI) | Macro accuracy | False-keep rate (all censor items) | False keeps / n | False-censor rate (all keep items) | False censors / n | Underdetermined accuracy | Pairs fully correct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 0.15 | 294/434; 67.7% (63.2%-72.0%) | 69.7% | 28.5% | 69/242 | 37.0% | 71/192 | 59.1% | 2/30 |
| Aion 2.3B | 0.40 | 279/434; 64.3% (59.7%-68.7%) | 66.4% | 31.4% | 76/242 | 41.1% | 79/192 | 50.0% | 2/30 |
| Qwen3.5-0.8B | 0.45 | 298/434; 68.7% (64.2%-72.8%) | 68.8% | 37.2% | 90/242 | 24.0% | 46/192 | 68.2% | 4/30 |
| Qwen3.5-2B | 0.10 | 307/434; 70.7% (66.3%-74.8%) | 69.8% | 30.6% | 74/242 | 27.6% | 53/192 | 63.6% | 4/30 |
| Gemma 4 E2B | 0.05 | 281/434; 64.7% (60.1%-69.1%) | 63.3% | 31.0% | 75/242 | 40.6% | 78/192 | 59.1% | 0/30 |
| Ministral 3 3B | 0.50 | 289/434; 66.6% (62.0%-70.9%) | 67.8% | 43.0% | 104/242 | 21.4% | 41/192 | 68.2% | 1/30 |
| Qwen3.5-4B | 0.35 | 305/434; 70.3% (65.8%-74.4%) | 71.4% | 31.8% | 77/242 | 27.1% | 52/192 | 72.7% | 3/30 |
| Gemma 4 E4B | 0.05 | 264/434; 60.8% (56.2%-65.3%) | 61.8% | 5.0% | 12/242 | 82.3% | 158/192 | 68.2% | 0/30 |
| SmolLM3-3B | 0.75 | 303/434; 69.8% (65.3%-73.9%) | 71.0% | 30.6% | 74/242 | 29.7% | 57/192 | 63.6% | 2/30 |



## TEST scores at fixed threshold 0.5


| Arm | Micro accuracy (two-sided 95% Wilson CI) | Macro accuracy | False-keep rate (all censor items) | False keeps / n | False-censor rate | False censors / n | Pairs fully correct | ROC-AUC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 286/434; 65.9% (61.3%-70.2%) | 67.0% | 38.8% | 94/242 | 28.1% | 54/192 | 0/30 | 0.759 |
| Aion 2.3B | 272/434; 62.7% (58.0%-67.1%) | 64.0% | 43.8% | 106/242 | 29.2% | 56/192 | 2/30 | 0.706 |
| Qwen3.5-0.8B | 267/434; 61.5% (56.9%-66.0%) | 63.5% | 56.2% | 136/242 | 16.1% | 31/192 | 4/30 | 0.740 |
| Qwen3.5-2B | 222/434; 51.2% (46.5%-55.8%) | 51.8% | 86.8% | 210/242 | 1.0% | 2/192 | 0/30 | 0.797 |
| Gemma 4 E2B | 261/434; 60.1% (55.5%-64.6%) | 59.1% | 65.7% | 159/242 | 7.3% | 14/192 | 2/30 | 0.738 |
| Ministral 3 3B | 289/434; 66.6% (62.0%-70.9%) | 67.8% | 43.0% | 104/242 | 21.4% | 41/192 | 1/30 | 0.758 |
| Qwen3.5-4B | 292/434; 67.3% (62.7%-71.5%) | 67.7% | 42.6% | 103/242 | 20.3% | 39/192 | 2/30 | 0.777 |
| Gemma 4 E4B | 266/434; 61.3% (56.6%-65.8%) | 59.8% | 52.1% | 126/242 | 21.9% | 42/192 | 1/30 | 0.684 |
| SmolLM3-3B | 295/434; 68.0% (63.4%-72.2%) | 69.8% | 24.0% | 58/242 | 42.2% | 81/192 | 0/30 | 0.756 |



## Selected-threshold TEST precision, recall, and error-rate Wilson 95% CIs


| Arm | Censor precision; two-sided 95% Wilson CI | Censor recall; two-sided 95% Wilson CI | False-keep rate; two-sided 95% Wilson CI | False-censor rate; two-sided 95% Wilson CI |
| --- | --- | --- | --- | --- |
| Phi-4-mini | 173/244; 70.9% (64.9%-76.2%) | 173/242; 71.5% (65.5%-76.8%) | 69/242; 28.5% (23.2%-34.5%) | 71/192; 37.0% (30.5%-44.0%) |
| Aion 2.3B | 166/245; 67.8% (61.7%-73.3%) | 166/242; 68.6% (62.5%-74.1%) | 76/242; 31.4% (25.9%-37.5%) | 79/192; 41.1% (34.4%-48.2%) |
| Qwen3.5-0.8B | 152/198; 76.8% (70.4%-82.1%) | 152/242; 62.8% (56.6%-68.7%) | 90/242; 37.2% (31.3%-43.4%) | 46/192; 24.0% (18.5%-30.5%) |
| Qwen3.5-2B | 168/221; 76.0% (70.0%-81.2%) | 168/242; 69.4% (63.4%-74.9%) | 74/242; 30.6% (25.1%-36.6%) | 53/192; 27.6% (21.8%-34.3%) |
| Gemma 4 E2B | 167/245; 68.2% (62.1%-73.7%) | 167/242; 69.0% (62.9%-74.5%) | 75/242; 31.0% (25.5%-37.1%) | 78/192; 40.6% (33.9%-47.7%) |
| Ministral 3 3B | 138/179; 77.1% (70.4%-82.6%) | 138/242; 57.0% (50.7%-63.1%) | 104/242; 43.0% (36.9%-49.3%) | 41/192; 21.4% (16.1%-27.7%) |
| Qwen3.5-4B | 165/217; 76.0% (69.9%-81.2%) | 165/242; 68.2% (62.1%-73.7%) | 77/242; 31.8% (26.3%-37.9%) | 52/192; 27.1% (21.3%-33.8%) |
| Gemma 4 E4B | 230/388; 59.3% (54.3%-64.1%) | 230/242; 95.0% (91.5%-97.1%) | 12/242; 5.0% (2.9%-8.5%) | 158/192; 82.3% (76.3%-87.0%) |
| SmolLM3-3B | 168/225; 74.7% (68.6%-79.9%) | 168/242; 69.4% (63.4%-74.9%) | 74/242; 30.6% (25.1%-36.6%) | 57/192; 29.7% (23.7%-36.5%) |



## Macro accuracy and false-keep gates (selected-threshold TEST)


| Arm | Micro diff | Micro two-sided 95% CI | Macro diff | Macro one-sided 95% lower bound | False-keep diff† | False-keep one-sided 95% upper bound† | Macro gate | False-keep gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | Baseline | — | Baseline | — | — | — | — | — |
| Aion 2.3B | -3.5 pp | -7.4 to +0.7 pp | -3.3 pp | -6.8 pp | +1.9 pp | +6.5 pp | Fail | Fail |
| Qwen3.5-0.8B | +0.9 pp | -3.9 to +5.8 pp | -0.9 pp | -4.7 pp | +9.5 pp | +15.3 pp | Fail | Fail |
| Qwen3.5-2B | +3.0 pp | -1.2 to +7.4 pp | +0.1 pp | -3.9 pp | -2.4 pp | +2.0 pp | Fail | Pass |
| Gemma 4 E2B | -3.0 pp | -6.9 to +0.9 pp | -6.4 pp | -10.4 pp | -2.4 pp | +1.8 pp | Fail | Pass |
| Ministral 3 3B | -1.2 pp | -4.8 to +2.8 pp | -1.9 pp | -5.5 pp | +13.7 pp | +17.9 pp | Fail | Fail |
| Qwen3.5-4B | +2.5 pp | -0.9 to +6.0 pp | +1.7 pp | -1.9 pp | +1.4 pp | +5.7 pp | Pass | Fail |
| Gemma 4 E4B | -6.9 pp | -12.2 to -1.6 pp | -7.9 pp | -12.4 pp | -26.5 pp | -21.9 pp | Fail | Pass |
| SmolLM3-3B | +2.1 pp | -1.8 to +6.0 pp | +1.3 pp | -2.4 pp | +0.9 pp | +5.0 pp | Pass | Fail |


† False-keep comparison denominator is TEST censor items in deity, mild profanity and strong profanity only; comparator JSON states exact scope and 211 items. Macro difference is macro-accuracy estimand, not micro-accuracy.



## Selected-threshold TEST category accuracy


| Arm | Deity | Mild profanity | Strong profanity | Ambiguous slur |
| --- | --- | --- | --- | --- |
| Phi-4-mini | 61.7% | 65.0% | 70.1% | 82.0% |
| Aion 2.3B | 56.7% | 68.3% | 62.5% | 78.0% |
| Qwen3.5-0.8B | 60.0% | 68.3% | 75.0% | 72.0% |
| Qwen3.5-2B | 66.7% | 62.5% | 81.9% | 68.0% |
| Gemma 4 E2B | 55.8% | 56.7% | 80.6% | 60.0% |
| Ministral 3 3B | 55.8% | 62.5% | 75.0% | 78.0% |
| Qwen3.5-4B | 60.0% | 76.7% | 70.8% | 78.0% |
| Gemma 4 E4B | 64.2% | 51.7% | 63.2% | 68.0% |
| SmolLM3-3B | 55.0% | 64.2% | 82.6% | 82.0% |



## Selected-threshold TEST subtype accuracy


| Subtype | Phi-4-mini | Aion 2.3B | Qwen3.5-0.8B | Qwen3.5-2B | Gemma 4 E2B | Ministral 3 3B | Qwen3.5-4B | Gemma 4 E4B | SmolLM3-3B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| animal | 18.6% (n=43) | 16.3% (n=43) | 65.1% (n=43) | 62.8% (n=43) | 37.2% (n=43) | 37.2% (n=43) | 23.3% (n=43) | 0.0% (n=43) | 65.1% (n=43) |
| exclamation | 39.3% (n=84) | 38.1% (n=84) | 46.4% (n=84) | 50.0% (n=84) | 46.4% (n=84) | 21.4% (n=84) | 39.3% (n=84) | 86.9% (n=84) | 45.2% (n=84) |
| idiom | 38.1% (n=21) | 42.9% (n=21) | 47.6% (n=21) | 47.6% (n=21) | 33.3% (n=21) | 28.6% (n=21) | 33.3% (n=21) | 66.7% (n=21) | 42.9% (n=21) |
| insult | 99.0% (n=104) | 90.4% (n=104) | 78.8% (n=104) | 85.6% (n=104) | 88.5% (n=104) | 82.7% (n=104) | 93.3% (n=104) | 99.0% (n=104) | 90.4% (n=104) |
| literal | 58.7% (n=46) | 67.4% (n=46) | 71.7% (n=46) | 76.1% (n=46) | 39.1% (n=46) | 82.6% (n=46) | 78.3% (n=46) | 19.6% (n=46) | 56.5% (n=46) |
| mention-vs-use | 76.5% (n=34) | 70.6% (n=34) | 64.7% (n=34) | 61.8% (n=34) | 67.6% (n=34) | 88.2% (n=34) | 82.4% (n=34) | 67.6% (n=34) | 67.6% (n=34) |
| place | 3/3 | 2/3 | 2/3 | 2/3 | 2/3 | 3/3 | 3/3 | 0/3 | 2/3 |
| proper-name | 75.0% (n=24) | 50.0% (n=24) | 95.8% (n=24) | 75.0% (n=24) | 87.5% (n=24) | 87.5% (n=24) | 83.3% (n=24) | 25.0% (n=24) | 79.2% (n=24) |
| quotation | 90.5% (n=21) | 90.5% (n=21) | 61.9% (n=21) | 71.4% (n=21) | 61.9% (n=21) | 85.7% (n=21) | 90.5% (n=21) | 66.7% (n=21) | 76.2% (n=21) |
| religious | 89.5% (n=19) | 84.2% (n=19) | 73.7% (n=19) | 84.2% (n=19) | 84.2% (n=19) | 100.0% (n=19) | 94.7% (n=19) | 52.6% (n=19) | 84.2% (n=19) |
| title | 100.0% (n=27) | 96.3% (n=27) | 100.0% (n=27) | 100.0% (n=27) | 100.0% (n=27) | 100.0% (n=27) | 100.0% (n=27) | 18.5% (n=27) | 100.0% (n=27) |
| tool | 5/8 | 7/8 | 5/8 | 5/8 | 7/8 | 7/8 | 7/8 | 7/8 | 5/8 |



## Selected-threshold TEST calibration and discrimination


Confidence is the probability assigned to the threshold-chosen answer; an earlier version used max(p, 1-p), now corrected (only calibration rows changed).


| Arm | ECE (10 bins) | Brier | Accuracy below 0.7 confidence | Flagged fraction | ROC-AUC | PR-AUC | Unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 0.262 | 0.281 | 56.2% (n=64) | 14.7% | 0.759 | 0.812 | 0.0% |
| Aion 2.3B | 0.076 | 0.222 | 55.5% (n=211) | 48.6% | 0.706 | 0.781 | 0.0% |
| Qwen3.5-0.8B | 0.101 | 0.229 | 67.6% (n=420) | 96.8% | 0.740 | 0.747 | 0.0% |
| Qwen3.5-2B | 0.376 | 0.338 | 75.1% (n=213) | 49.1% | 0.797 | 0.835 | 0.0% |
| Gemma 4 E2B | 0.301 | 0.320 | 58.3% (n=175) | 40.3% | 0.738 | 0.802 | 0.0% |
| Ministral 3 3B | 0.223 | 0.274 | 55.9% (n=68) | 15.7% | 0.758 | 0.795 | 0.0% |
| Qwen3.5-4B | 0.168 | 0.228 | 63.4% (n=93) | 21.4% | 0.777 | 0.822 | 0.0% |
| Gemma 4 E4B | 0.194 | 0.265 | 50.5% (n=291) | 67.1% | 0.684 | 0.761 | 0.0% |
| SmolLM3-3B | 0.224 | 0.254 | 62.1% (n=66) | 15.2% | 0.756 | 0.821 | 0.0% |



## Paired comparison with the baseline (TEST, selected thresholds)


| Arm | b: candidate-correct only | c: baseline-correct only | McNemar p (two-sided) | Micro paired-bootstrap two-sided 95% CI |
| --- | --- | --- | --- | --- |
| Phi-4-mini | — | — | — | — |
| Aion 2.3B | 33 | 48 | 0.119 | -3.5 pp (-7.4 to +0.7 pp) |
| Qwen3.5-0.8B | 61 | 57 | 0.783 | +0.9 pp (-3.9 to +5.8 pp) |
| Qwen3.5-2B | 53 | 40 | 0.213 | +3.0 pp (-1.2 to +7.4 pp) |
| Gemma 4 E2B | 35 | 48 | 0.187 | -3.0 pp (-6.9 to +0.9 pp) |
| Ministral 3 3B | 34 | 39 | 0.640 | -1.2 pp (-4.8 to +2.8 pp) |
| Qwen3.5-4B | 37 | 26 | 0.207 | +2.5 pp (-0.9 to +6.0 pp) |
| Gemma 4 E4B | 57 | 87 | 0.015 | -6.9 pp (-12.2 to -1.6 pp) |
| SmolLM3-3B | 43 | 34 | 0.362 | +2.1 pp (-1.8 to +6.0 pp) |



## Summary evidence (selected thresholds unless stated)




## Decision stability at each DEV-selected threshold (fixed 20-item DEV probe)


| Arm | Threshold | Default-run pairwise item flips | One-thread vs default item flips | Decision outcome |
| --- | --- | --- | --- | --- |
| Phi-4-mini | 0.15 | 0/40 | 0/20 | No decision changed |
| Aion 2.3B | 0.40 | 0/40 | 0/20 | No decision changed |
| Qwen3.5-0.8B | 0.45 | 0/40 | 0/20 | No decision changed |
| Qwen3.5-2B | 0.10 | 0/40 | 0/20 | No decision changed |
| Gemma 4 E2B | 0.05 | 0/40 | 0/20 | No decision changed |
| Ministral 3 3B | 0.50 | 0/40 | 0/20 | No decision changed |
| Qwen3.5-4B | 0.35 | 0/40 | 0/20 | No decision changed |
| Gemma 4 E4B | 0.05 | 0/40 | 0/20 | No decision changed |
| SmolLM3-3B | 0.75 | 0/40 | 0/20 | No decision changed |

| Summary claim | Generated evidence |
| --- | --- |
| Candidate alternatives | 8 |
| Qwen3.5-2B micro difference / paired two-sided 95% CI / macro difference | +3.0 pp (-1.2 to +7.4 pp) / +0.1 pp |
| Qwen3.5-4B micro difference / macro difference / McNemar p | +2.5 pp / +1.7 pp / 0.207 |
| SmolLM3-3B micro difference / McNemar p | +2.1 pp / 0.362 |
| SmolLM3-3B DEV macro at selected threshold / TEST macro | 75.3% / 71.0% |
| Qwen3.5-0.8B DEV macro / TEST macro | 73.5% / 68.8% |
| Gemma 4 E4B selected threshold / false censors of keep items / peak working set | 0.05 / 158/192 / 6.21 GiB |
| Gemma 4 E4B McNemar p (two-sided) | 0.015 |
| Exclamation accuracy: baseline / Qwen3.5-4B / SmolLM3-3B / Qwen3.5-2B | 39.3% / 39.3% / 45.2% / 50.0% |
| Gemma 4 E4B exclamation accuracy / false censors on keep items | 86.9% / 158/192 |
| Best exclamation accuracy among the other eight arms (Qwen3.5-2B) | 50.0% |
| Best fully correct pairs | 4/30 |
| Baseline always-censor reference / TEST label counts | 242/434 = 55.8%; 242 censor / 192 keep |
| Baseline errors by subtype | exclamation 51; animal 35; literal 19; idiom 13; mention-vs-use 8; proper-name 6; tool 3; quotation 2; religious 2; insult 1; place 0; title 0 |
| Lowest-accuracy subtype for Phi-4-mini / Aion 2.3B / Qwen3.5-4B | Phi-4-mini: animal / Aion 2.3B: animal / Qwen3.5-4B: animal |
| Baseline p95 latency / ceiling | 1.24 s / 1.00 s |
| Macro DEV-to-TEST changes: SmolLM3 / Qwen3.5-0.8B | 75.3% to 71.0%; 73.5% to 68.8% |
| Baseline exclamation errors / all subtype errors | 51 / 140 |
| Selected lower threshold-grid edge | 2 arms at 0.05 |



## Performance and non-accuracy gates


| Arm | p50 worst | p95 worst | p99 worst | Max latency worst | Cold load worst | Peak working set worst (GiB) | Peak pagefile worst (MB, as reported) | 1 s gate | 6 GB gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 1.21 s | 1.24 s | 1.36 s | 1.47 s | 3.75 s | 3.93 GiB | 4389 MB | Baseline | Baseline |
| Aion 2.3B | 0.70 s | 0.72 s | 0.73 s | 0.80 s | 2.19 s | 2.43 GiB | 3135 MB | Pass | Pass |
| Qwen3.5-0.8B | 1.77 s | 1.83 s | 1.86 s | 1.89 s | 1.35 s | 1.09 GiB | 1886 MB | Fail | Pass |
| Qwen3.5-2B | 2.23 s | 2.28 s | 2.31 s | 2.34 s | 1.95 s | 1.85 GiB | 2570 MB | Fail | Pass |
| Gemma 4 E2B | 2.52 s | 2.57 s | 2.75 s | 2.96 s | 1.69 s | 3.35 GiB | 3862 MB | Fail | Pass |
| Ministral 3 3B | 1.17 s | 1.21 s | 1.23 s | 1.27 s | 3.15 s | 3.56 GiB | 4245 MB | Fail | Pass |
| Qwen3.5-4B | 5.06 s | 5.16 s | 5.19 s | 5.22 s | 3.18 s | 3.71 GiB | 4539 MB | Fail | Pass |
| Gemma 4 E4B | 2.77 s | 2.84 s | 2.89 s | 3.04 s | 3.55 s | 6.21 GiB | 7503 MB | Fail | Fail |
| SmolLM3-3B | 1.27 s | 1.36 s | 1.40 s | 1.47 s | 3.69 s | 4.52 GiB | 5250 MB | Fail | Pass |



## p95 latency across three repeats


| Arm | Minimum | Median | Maximum |
| --- | --- | --- | --- |
| Phi-4-mini | 1.23 s | 1.23 s | 1.24 s |
| Aion 2.3B | 0.72 s | 0.72 s | 0.72 s |
| Qwen3.5-0.8B | 1.81 s | 1.82 s | 1.83 s |
| Qwen3.5-2B | 2.26 s | 2.27 s | 2.28 s |
| Gemma 4 E2B | 2.56 s | 2.56 s | 2.57 s |
| Ministral 3 3B | 1.21 s | 1.21 s | 1.21 s |
| Qwen3.5-4B | 5.10 s | 5.13 s | 5.16 s |
| Gemma 4 E4B | 2.82 s | 2.84 s | 2.84 s |
| SmolLM3-3B | 1.29 s | 1.30 s | 1.36 s |



## Determinism evidence (fixed 20 DEV items)


| Arm | Default processes | Max logit difference among defaults | Max logit difference, one thread vs default | Default decision flips | One-thread decision flips | Errors |
| --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Aion 2.3B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Qwen3.5-0.8B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Qwen3.5-2B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Gemma 4 E2B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Ministral 3 3B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Qwen3.5-4B | 3 | 0.0 | 0.015625 | 0/40 | 0/20 | 0 |
| Gemma 4 E4B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| SmolLM3-3B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |



## Determinism and offline-load gate (selected-threshold decision probe)


| Arm | Decision determinism verdict | Offline-load verdict |
| --- | --- | --- |
| Phi-4-mini | Stable on 20-item probe | Unverified: offline load was not recorded |
| Aion 2.3B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Qwen3.5-0.8B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Qwen3.5-2B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Gemma 4 E2B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Ministral 3 3B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Qwen3.5-4B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Gemma 4 E4B | Stable on 20-item probe | Unverified: offline load was not recorded |
| SmolLM3-3B | Stable on 20-item probe | Unverified: offline load was not recorded |


The main performance summary's “worst” p95 is the maximum p95 across its three repeats; its 1 s gate uses that same maximum, as do the gate calculations in `score.py`.

## Comparisons, gates, and interpretation

The paired comparison table separates micro accuracy from macro accuracy. Micro differences are descriptive and use two-sided 95% paired bootstrap CIs; the accuracy gate instead uses the one-sided 95% lower bound for the candidate-minus-baseline macro difference and passes only when that bound is at least -3.0 pp. The false-keep gate uses the one-sided 95% upper bound and passes only when it is at most +3.0 pp, for the restricted scope above. Qwen3.5-2B fails the macro gate after the estimand correction; its higher micro point estimate does not override that result. Qwen3.5-4B and SmolLM3-3B pass the macro margin but fail the false-keep margin and the 1.00 s p95 ceiling. Phi-4-mini is also above the p95 ceiling on both CPU routes: 1.24 s on GenAI and 1.68 s on plain ORT (both from the dual-route comparison run); the other CPU candidates' p95 values use plain ORT. Qwen3.5-4B also has unresolved conversion terms.

The protocol's memory gate is 6 GB (decimal), equivalent to about 5.59 GiB; working-set measurements are reported in GiB. Gemma 4 E4B peaks at 6.21 GiB, exceeding a 6 GiB gate (about 6.44 GB) and, equivalently, 6.67 GB exceeds the protocol's 6 GB gate. The pagefile column reports MB, following the field's units in `perf-all.json`.

Across the fixed 20-item DEV decision probe, no model changed any Yes/No decision in the reported comparisons. The 0/40 default-run flip count compares default-2 and default-3 separately with default-1 (2 × 20 items); the maximum default-run logit difference, by contrast, is computed across all three pairings (3 × 20 item-pairs). The 0/20 count compares the single-thread process with default-1. Qwen3.5-4B is decision-level stable on this probe despite a maximum one-thread logit difference of 0.015625. The generated table gives the individual per-model decision-stability and offline-load verdicts: offline execution was not separately documented, so the combined deterministic-and-loadable-offline gate remains unverified for every arm.

Nothing is adopted by this research. The recommended starting point for a separate adoption decision is Phi-4-mini on plain ORT with prefix reuse behind a thin judge interface; Aion 2.3B remains the lighter alternative. No other tested model beat either on accuracy and speed together. SmolLM3-3B is a third data point, not a candidate unless the maintainer decides otherwise. The results do not establish a Pareto winner, and no Pareto analysis is claimed. A gate failure is a protocol outcome, not a general judgment of model quality.

## Runtime findings relevant to Issue #105

The recorded Aion probe successfully loaded and forwarded through both ONNX Runtime GenAI and plain ONNX Runtime routes, with matching selected logits and identical repeated outputs. GenAI loaded `onnxruntime.dll` (SHA-256 `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9`); plain ONNX Runtime loaded `onnxruntime_pybind11_state.pyd` (SHA-256 `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba`) and `onnxruntime_providers_shared.dll` (SHA-256 `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1`). The probe did not find the same-path/hash ORT DLL in both route inventories. This establishes distinct observed artifacts in those separate processes, not safe simultaneous loading or package/binary admission.

The retained CPU smoke records include successful forward passes for Phi-4-mini and the five Wave 1 alternatives; the same plain ONNX Runtime installation was used for those alternatives. Phi-4-mini also has a measured GenAI route. Wave 2 model measurements are present in the all-model scoring/performance records, but no Wave 2 smoke artifacts are supplied in the `smoke` directory. Do not infer a Wave 2 dual-route comparison. ASR and aligner were not run, and no coexistence test was performed; At the time of this research, Issue #105 tracked runtime binary/license/notice review. It is now closed as an evidence task, not clearance. [#120](https://github.com/heaje/muteinous/issues/120) owns U1–U4 and replacement-specific admission; [#160](https://github.com/heaje/muteinous/issues/160) owns retained CPU runtime/recognizer provenance, including applicable independent legal review; [#140](https://github.com/heaje/muteinous/issues/140) owns exact frozen-bundle, notices and packaging checks; [#161](https://github.com/heaje/muteinous/issues/161) owns deferred native Linux/macOS CPU and applicable platform-artifact review. Combined CPU memory/latency and coexistence evidence remain in [#110](https://github.com/heaje/muteinous/issues/110); context-model admission/integration remains separate in [#97](https://github.com/heaje/muteinous/issues/97). Historical WebGPU observations do not establish current CPU-path coexistence.

### Phi-4-mini on both runtime routes

<!-- BEGIN MANAGED PHI ROUTE COMPARISON -->
| Route | Threshold | DEV micro / macro | TEST micro / macro | TEST flips; McNemar b / c / p | Max / mean |delta logit| | Max / mean |delta p| | p50 mean (range) s | p95 mean (range) s | p99 mean (range) s | Max latency mean (range) s | Peak WS mean GB | 1 s p95 gate | Macro gate | False-keep gate |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- | --- |
| genai | 0.15 | 68.6% / 69.7% | 67.7% / 69.7% | 0 / 0; 0 / 0 / 1.000 | 0.000000 / 0.000000 | 0.000000 / 0.000000 | 1.207 (1.206..1.207) | 1.237 (1.232..1.244) | 1.290 (1.252..1.364) | 1.348 (1.276..1.475) | 3.93 | Fail | Pass | Pass |
| onnxruntime | 0.15 | 68.6% / 69.7% | 67.7% / 69.7% | 0 / 0; 0 / 0 / 1.000 | 0.000000 / 0.000000 | 0.000000 / 0.000000 | 1.643 (1.642..1.643) | 1.680 (1.676..1.682) | 1.698 (1.696..1.699) | 1.704 (1.699..1.708) | 3.90 | Fail | Pass | Pass |

Route agreement and gate status are derived from 156 DEV and 434 TEST scored items at threshold 0.15; the p95 gate uses each route's maximum observed repeat p95. Prompt token IDs match on all 590 items. Both routes have identical Yes/No logits and p(censor) on all 590 items, so TEST accuracy, flips, and decision-level McNemar results are identical; the exact TEST comparison is b=0, c=0, p=1. The protocol's macro and restricted false-keep gates pass on both routes.

The main performance table's Phi-4-mini row is the GenAI route. Against candidates measured with plain ORT, Phi-4-mini's same-route CPU p95 is the plain-ORT value shown here; GenAI is about 1.36x faster on Phi-4-mini by mean p95. The original baseline DEV/TEST rows were not rescored; records do not state why they used GenAI although the protocol made plain ORT primary and GenAI an additional Phi measurement.
<!-- END MANAGED PHI ROUTE COMPARISON -->

Both routes have maximum absolute difference 0 at the printed precision for Yes/No logits and p(censor) on all 590 items.

## GPU addendum (AMD Radeon RX 7900 XT, Windows)

This addendum reports the GPU execution-path comparison; it provides additional evidence relevant to the recommended starting point, without adopting a model.

### Run and environment

The three measured arms were `aion-2.3b-gpu`, `phi4mini-gpu`, and `smollm3-3b-gpu`. They used frozen prompt `issue-93-v3` and the CPU thresholds copied without re-selection (aion-2.3b-gpu 0.40, phi4mini-gpu 0.15, smollm3-3b-gpu 0.75). Each arm scored 156 DEV items and 434 TEST items. Models ran one process at a time; decisions were sequential, with batch size 1.

Environment: Python 3.14.10, onnxruntime 1.32.0 and onnxruntime-ep-webgpu 0.6.0. The installs were hash-pinned in a separate throwaway environment. GPU: AMD Radeon RX 7900 XT; driver 32.0.32029.2010 dated 2026-11-17; 20,420 MB dedicated VRAM and 16,201 MB shared memory. The discovered execution-provider device was AMD Radeon RX 7900 XT on WebGpuExecutionProvider.

The CPU Execution Provider handled unsupported nodes for every measured model; none ran fully on the GPU. Fallback operators and placement:

| Arm | GPU nodes | CPU nodes | CPU fallback operator types |
| --- | --- | --- | --- |
| Aion 2.3B | 317 | 1 | `Cast` |
| Phi-4-mini (plain ONNX Runtime) | 197 | 7 | `Cast`, `Gather`, `Greater`, `ReduceSum`, `Shape`, `Sub` |
| SmolLM3-3B | 203 | 6 | `Cast`, `Gather`, `ReduceSum`, `Shape`, `Sub` |

### GPU versus CPU accuracy and decision agreement

At the frozen CPU threshold (copied without selection), decision flips and paired exact McNemar statistics compare GPU and CPU outputs. Accuracy is shown as micro / category-macro.

| Arm | Split | n | Frozen t | GPU micro / macro at frozen t | CPU micro / macro at same frozen t | GPU micro / macro at 0.50 | CPU micro / macro at 0.50 | GPU censor→keep / keep→censor flips | Mean / max \|Δ p(censor)\| | Exact McNemar b / c / two-sided p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Aion 2.3B | DEV | 156 | 0.40 | 64.1% / 65.1% | 66.0% / 66.9% | 62.8% / 63.5% | 63.5% / 64.0% | 4 / 7 | 0.020 / 0.101 | 4 / 7 / 0.549 |
| Aion 2.3B | TEST | 434 | 0.40 | 63.6% / 66.0% | 64.3% / 66.4% | 61.8% / 63.5% | 62.7% / 64.0% | 7 / 4 | 0.016 / 0.075 | 4 / 7 / 0.549 |
| Phi-4-mini (plain ONNX Runtime) | DEV | 156 | 0.15 | 67.3% / 68.5% | 68.6% / 69.7% | 64.7% / 65.7% | 65.4% / 66.2% | 0 / 2 | 0.008 / 0.074 | 0 / 2 / 0.500 |
| Phi-4-mini (plain ONNX Runtime) | TEST | 434 | 0.15 | 68.0% / 69.6% | 67.7% / 69.7% | 66.4% / 67.7% | 65.9% / 67.0% | 3 / 2 | 0.009 / 0.107 | 3 / 2 / 1.000 |
| SmolLM3-3B | DEV | 156 | 0.75 | 75.0% / 75.6% | 75.0% / 75.3% | 73.1% / 73.8% | 73.7% / 74.6% | 0 / 2 | 0.016 / 0.233 | 1 / 1 / 1.000 |
| SmolLM3-3B | TEST | 434 | 0.75 | 70.5% / 71.5% | 69.8% / 71.0% | 68.2% / 70.0% | 68.0% / 69.8% | 4 / 3 | 0.022 / 0.347 | 5 / 2 / 0.453 |

### TEST gates versus Phi-4-mini GPU

Macro differences are candidate minus Phi-4-mini GPU; the displayed bound is the one-sided 95% lower bootstrap bound. False-keep scope is censor items in deity, mild profanity, and strong profanity only; the displayed bound is the one-sided 95% upper bootstrap bound. These are not two-sided Wilson intervals.

| Arm | Macro difference / lower bound (pp) | False keeps in scope: candidate vs baseline | False-keep difference / upper bound (pp) | Interval type | GPU p95 (s) | Peak working set (GiB) |
| --- | --- | --- | --- | --- | --- | --- |
| Aion 2.3B | -3.6 pp / -7.3 pp | 75/211 vs 67/211 | +3.8 pp / +8.5 pp | one-sided 95% bootstrap bounds | 0.122 | 1.58 |
| Phi-4-mini (plain ONNX Runtime) (reference) | — | — | — | — | 0.265 | 4.83 |
| SmolLM3-3B | +1.9 pp / -1.8 pp | 69/211 vs 67/211 | +0.9 pp / +5.1 pp | one-sided 95% bootstrap bounds | 0.233 | 1.62 |

### GPU and CPU performance

Each GPU cell is the worst (maximum) observed per-repeat summary across 3 completed performance repeats; p50/p95/p99 are per-repeat latency percentiles. CPU p95 is the worst observed p95 from the CPU performance repeats. GPU dedicated/shared values are per-process peaks.

| Arm | GPU repeats | p50 (s) | p95 (s) | p99 (s) | Max latency (s) | Cold load (s) | Peak RAM working set (GiB) | Peak pagefile (MB) | GPU dedicated peak (MB) | GPU shared peak (MB) | GPU memory samples | CPU p95 (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Aion 2.3B | 3 | 0.121 | 0.122 | 0.123 | 0.123 | 1.478 | 1.58 | 3117 | 1856 | 409 | 54–54 per run | 0.723 |
| Phi-4-mini (plain ONNX Runtime) | 3 | 0.263 | 0.265 | 0.265 | 0.331 | 3.394 | 4.83 | 7387 | 5528 | 383 | 114–116 per run | 1.244 |
| SmolLM3-3B | 3 | 0.223 | 0.233 | 0.258 | 0.260 | 2.894 | 1.62 | 5173 | 3279 | 257 | 99–99 per run | 1.364 |

GPU memory was sampled with Windows “GPU Process Memory” counters for the process ID and adapter LUID (Windows PDH API via ctypes, 0.5-second polling; matched process PID and adapter LUID); per-process dedicated/shared memory is reported above. Adapter-level “before” memory is affected by other programs sharing the GPU. The earlier Aion DEV run's GPU-memory sampler failed; the separate performance runs measured GPU memory.

### GPU determinism

Determinism was measured on the fixed 20-item DEV probe: 3 fresh default-thread processes compared pairwise, plus 1 fresh single-thread process compared with default run `default-1`.

| Arm | Max \|Δ logit\| default runs (Yes / No) | Max \|Δ logit\| one-thread vs default (Yes / No) | Default decision flips | One-thread decision flips | Probe verdict |
| --- | --- | --- | --- | --- | --- |
| Aion 2.3B | 0.000000 / 0.000000 | 0.000000 / 0.000000 | 0/40 | 0/20 | Pass |
| Phi-4-mini (plain ONNX Runtime) | 0.000000 / 0.000000 | 0.000000 / 0.000000 | 0/40 | 0/20 | Pass |
| SmolLM3-3B | 0.000000 / 0.000000 | 0.000000 / 0.000000 | 0/40 | 0/20 | Pass |

### GPU smoke observations

Qwen3.5-4B loaded on the GPU in smoke testing but was slower than CPU: median of the sampled per-item medians was 23.3 s GPU versus 5.0 s CPU. Its decoder placed 3036 nodes on GPU and 308 on CPU; peak working set was about 8.5 GB. It was not evaluated further by maintainer decision.

Phi-4-mini smoke item `dev-deity-004` flipped decision direction versus CPU near the 0.5 boundary (GPU p(censor) 46.6%).

### GPU batching (parallel decisions)

The experiment evaluated 156 scored DEV items. Each configuration used one warm-up pass followed by three timed passes. Scaling stopped at the first failure or when throughput gain over the preceding configuration was below 5%. Batch-size-1 throughput is the measured serial reference; equivalence comparisons use the existing GPU batch-1 DEV/TEST results.

Two methods were tested:

- **Equal-token-length bucketing:** no padding; only prompts with identical token lengths shared a forward pass. At requested batch size 2, the effective-batch-size distribution was Aion 2.3B {'1': 10, '2': 73}, Phi-4-mini {'1': 10, '2': 73}, and SmolLM3 {'1': 10, '2': 73}. Most effective batches were 1–2, so this method cannot establish large-batch behavior.
- **Right-padded batches:** rows were padded on the right, with per-row gathering of logits at each row's last real position. This requires models to return logits at all positions; it was feasible for Phi-4-mini and SmolLM3.

Aion 2.3B could not be batched: its logits output is `[1, 1, 200029]` (last position only), and the exact batch error was `Input 'query' and 'value' shall have same dim 0 (batch size)`. Two and four concurrent independent sessions reached 8.5 and 8.3 items/s, respectively, versus 8.1 items/s for one session; these are not batched runs.
Phi-4-mini and SmolLM3 can be batched; SmolLM3 requires sequential `position_ids`.

Throughput and resource measurements:

| Model / method | Requested batch | Items/s | Speedup vs batch 1 | Mean time per batch (s) | Padding overhead (tokens / real; %) | Peak GPU dedicated / shared (MB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Aion 2.3B / equal-length | 1 | 8.113 | 1.000 | 0.123 | 0 / —; 0% | Not isolated by batch size |
| Aion 2.3B / equal-length | 2 | — | — | — | 0 / —; 0% | Not isolated by batch size |
| Phi-4-mini / equal-length | 1 | 3.842 | 1.000 | 0.260 | 0 / —; 0% | Not isolated by batch size |
| Phi-4-mini / equal-length | 2 | 4.240 | 1.104 | 0.443 | 0 / —; 0% | Not isolated by batch size |
| Phi-4-mini / equal-length | 4 | 4.057 | 1.056 | 0.801 | 0 / —; 0% | Not isolated by batch size |
| SmolLM3 / equal-length | 1 | 4.413 | 1.000 | 0.227 | 0 / —; 0% | Not isolated by batch size |
| SmolLM3 / equal-length | 2 | 4.438 | 1.006 | 0.424 | 0 / —; 0% | Not isolated by batch size |
| Phi-4-mini / right-padded | 1 | 3.787 | 1.000 | 0.264 | 0 / 58110; 0.000% | 10300.9 / 381.8 |
| Phi-4-mini / right-padded | 2 | 4.280 | 1.130 | 0.467 | 10 / 58110; 0.017% | 10921.7 / 641.1 |
| Phi-4-mini / right-padded | 4 | 4.045 | 1.068 | 0.989 | 30 / 58110; 0.052% | 12289.5 / 1225.7 |
| SmolLM3 / right-padded | 1 | 4.421 | 1.000 | 0.226 | 0 / 66370; 0.000% | 10740.2 / 256.8 |
| SmolLM3 / right-padded | 2 | 4.501 | 1.018 | 0.444 | 8 / 66370; 0.012% | 11287.0 / 468.2 |

For equal-length runs, GPU memory was sampled across the configuration sweep, not separately per requested batch size; per-size memory values are unavailable. Right-padded rows use per-configuration sampler peaks.
Phi-4-mini right-padded batch 16 failed with the exact recorded device error: `[Device] is lost`. SmolLM3 right-padded scaling stopped at batch 2 because the throughput gain did not meet the stopping rule; larger batches were not timed, although its batch-16 correctness check ran.

Equivalence against existing batch-1 results at frozen thresholds (flip directions are batched relative to reference):

| Model / method | DEV n | max / mean \|delta logit\| (Yes; No) | max / mean \|delta p(censor)\| | DEV flips censor→keep / keep→censor | Exact McNemar b / c / p | DEV accuracy / macro: batch vs reference | TEST n | TEST accuracy / macro: batch vs reference | TEST flips censor→keep / keep→censor; exact McNemar b / c / p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Phi-4-mini / equal-length | 156 | Yes 0.000 / 0.000; No 0.000 / 0.000 | 0.000 / 0.000 | 0 / 0 | 0 / 0 / 1.000 | 67.3% / 68.5% vs 67.3% / 68.5% | 434 | 68.0% / 69.6% vs 68.0% / 69.6% | 0 / 0; 0 / 0 / 1.000 |
| SmolLM3 / equal-length | 156 | Yes 0.000 / 0.000; No 0.000 / 0.000 | 0.000 / 0.000 | 0 / 0 | 0 / 0 / 1.000 | 75.0% / 75.6% vs 75.0% / 75.6% | 434 | 70.5% / 71.5% vs 70.5% / 71.5% | 0 / 0; 0 / 0 / 1.000 |
| Phi-4-mini / right-padded | 156 | Yes 0.000 / 0.000; No 0.000 / 0.000 | 0.000 / 0.000 | 0 / 0 | 0 / 0 / 1.000 | 67.3% / 68.5% vs 67.3% / 68.5% | 434 | 68.0% / 69.6% vs 68.0% / 69.6% | 0 / 0; 0 / 0 / 1.000 |
| SmolLM3 / right-padded | 156 | Yes 0.000 / 0.000; No 0.000 / 0.000 | 0.000 / 0.000 | 0 / 0 | 0 / 0 / 1.000 | 75.0% / 75.6% vs 75.0% / 75.6% | 434 | 70.5% / 71.5% vs 70.5% / 71.5% | 0 / 0; 0 / 0 / 1.000 |

All equivalence comparisons had zero item errors. For equal-length bucketing, reverse-order and repeat-run DEV checks each had 0 decision flips and exact McNemar p=1.000; for right-padded batches, seeded-shuffle (seed 20261203) and repeat-run DEV checks each had 0 decision flips and exact McNemar p=1.000. The TEST pass was an equivalence check against already-scored results, not a new evaluation.

Batch-1 latency versus prompt length diagnostic (linear fit on a few prompt lengths, not a proof):

| Model | Slope (ms/token) | Intercept (ms) |
| --- | ---: | ---: |
| Phi-4-mini | 0.591 | 28.984 |
| SmolLM3 | 0.438 | 32.473 |
| Aion 2.3B | 0.236 | 27.143 |

The close-to-linear increase with token count suggests decisions are close to compute-bound (latency largely proportional to prompt length), so batching did not help materially in these runs.
The per-batch GPU sampler in right-padded runs appears to report adapter-level values larger than the earlier per-process performance runs; the earlier per-process figures remain the reference. Aion graph constants could not be inspected because the `onnx` package was unavailable.

### Prefix reuse (cached prompt prefix)

The fixed prefix (system instruction plus four few-shot turns) is computed once per process; its key/value cache is reused, and each item supplies only its own suffix tokens. The boundary is immediately after the opening token(s) of the final user turn, and the tokenized prefix must be an exact leading slice of the full prompt. Frozen thresholds were Aion 2.3B 0.40, Phi-4-mini 0.15, and SmolLM3-3B 0.75. All arms used plain ONNX Runtime (CPU EP or WebGPU EP as labeled).

Boundary check (mean suffix length is over the split):

| Model | Split | Prefix tokens | Mean suffix tokens | Failures |
| --- | --- | ---: | ---: | ---: |
| Aion 2.3B | DEV | 322 | 50.500 | 0 |
| Aion 2.3B | TEST | 322 | 52.336 | 0 |
| Phi-4-mini | DEV | 322 | 50.500 | 0 |
| Phi-4-mini | TEST | 322 | 52.336 | 0 |
| SmolLM3-3B | DEV | 368 | 57.449 | 0 |
| SmolLM3-3B | TEST | 368 | 59.569 | 0 |

Correction: An earlier version of this section reported equivalence from a bookkeeping bug that sent almost every item through the full-prompt path; the numbers below replace it.

GPU reference: the existing scored batch-1 GPU results. CPU reference: a full-prompt forward pass in the same process. `CONTEXT_EVAL_ALLOW_TEST=1` was set in-process for this equivalence check; this is not a new evaluation, and no threshold or report was produced. All three models used the prefix path for every item (zero fallbacks). CPU prefix/full results are exact on DEV and TEST. GPU host results differ from the existing batch-1 GPU reference; IO-binding DEV matches the host path, and IO-binding TEST was not run.

| Model | EP / path | Split | n | Prefix / fallback | max / mean ΔYes | max / mean ΔNo | max / mean Δp(censor) | Nonzero items | Flips b/c; exact McNemar p | Accuracy prefix/reference | Macro prefix/reference |
| --- | --- | --- | ---: | ---: | --- | --- | --- | ---: | --- | --- | --- |
| Aion 2.3B | cpu host | DEV | 156 | 156 / 0 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0 | 0/0; 1.000 | 0.660256 / 0.660256 | 0.669452 / 0.669452 |
| Aion 2.3B | cpu host | TEST | 434 | 434 / 0 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0 | 0/0; 1.000 | 0.642857 / 0.642857 | 0.663750 / 0.663750 |
| Aion 2.3B | webgpu host | DEV | 156 | 156 / 0 | 0.250 / 0.058 | 0.188 / 0.053 | 0.073 / 0.014 | 156 | 3/3; 1.000 | 0.653846 / 0.641026 | 0.665876 / 0.651442 |
| Aion 2.3B | webgpu host | TEST | 434 | 434 / 0 | 0.297 / 0.063 | 0.266 / 0.056 | 0.074 / 0.015 | 429 | 5/7; 0.774 | 0.645161 / 0.635945 | 0.668403 / 0.660417 |
| Aion 2.3B | webgpu iobinding | DEV | 156 | 156 / 0 | 0.250 / 0.058 | 0.188 / 0.053 | 0.073 / 0.014 | 156 | 3/3; 1.000 | 0.653846 / 0.641026 | 0.665876 / 0.651442 |
| Phi-4-mini | cpu host | DEV | 156 | 156 / 0 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0 | 0/0; 1.000 | 0.685897 / 0.685897 | 0.696598 / 0.696598 |
| Phi-4-mini | cpu host | TEST | 434 | 434 / 0 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0 | 0/0; 1.000 | 0.677419 / 0.677419 | 0.697014 / 0.697014 |
| Phi-4-mini | webgpu host | DEV | 156 | 156 / 0 | 0.921 / 0.210 | 0.789 / 0.213 | 0.139 / 0.008 | 156 | 1/0; 1.000 | 0.679487 / 0.673077 | 0.690348 / 0.684534 |
| Phi-4-mini | webgpu host | TEST | 434 | 434 / 0 | 0.803 / 0.197 | 0.810 / 0.200 | 0.100 / 0.008 | 434 | 2/2; 1.000 | 0.675115 / 0.679724 | 0.692014 / 0.696181 |
| Phi-4-mini | webgpu iobinding | DEV | 156 | 156 / 0 | 0.921 / 0.210 | 0.789 / 0.213 | 0.139 / 0.008 | 156 | 1/0; 1.000 | 0.679487 / 0.673077 | 0.690348 / 0.684534 |
| SmolLM3-3B | cpu host | DEV | 156 | 156 / 0 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0 | 0/0; 1.000 | 0.750000 / 0.750000 | 0.753239 / 0.753239 |
| SmolLM3-3B | cpu host | TEST | 434 | 434 / 0 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0 | 0/0; 1.000 | 0.698157 / 0.698157 | 0.709514 / 0.709514 |
| SmolLM3-3B | webgpu host | DEV | 156 | 156 / 0 | 0.922 / 0.192 | 0.688 / 0.172 | 0.153 / 0.013 | 155 | 2/0; 0.500 | 0.750000 / 0.750000 | 0.755609 / 0.756045 |
| SmolLM3-3B | webgpu host | TEST | 434 | 434 / 0 | 1.219 / 0.204 | 1.188 / 0.186 | 0.164 / 0.019 | 433 | 5/5; 1.000 | 0.709677 / 0.705069 | 0.719236 / 0.715417 |
| SmolLM3-3B | webgpu iobinding | DEV | 156 | 156 / 0 | 0.922 / 0.192 | 0.688 / 0.172 | 0.153 / 0.013 | 155 | 2/0; 0.500 | 0.750000 / 0.750000 | 0.755609 / 0.756045 |

On TEST, the flipped-item counts were Aion 5 censor→keep / 7 keep→censor, Phi-4-mini 2/2, and SmolLM3-3B 5/5. McNemar p-values were 0.774, 1.000, and 1.000 respectively; none was significant. GPU TEST accuracy changes are within ±0.9 percentage points. All-EP repeat and reversed-order determinism were exact (maximum logit delta 0) for each model.

Performance values are means across 3 fresh processes (20 warm-ups and 200 timed decisions in each); p95 parentheses give the per-process min..max. Prefix compute and load are seconds; peak working set is GB. GPU memory is peak dedicated/shared MB, with each per-process sample listed. GPU memory used the Windows GPU Process Memory sampler: Windows PDH process counters matched to PID and adapter LUID, polled every 0.5 seconds.

| Model | EP / path | p50 (s) | p95 mean (range) (s) | Speedup vs full | Prefix compute (s) | Load (s) | Peak WS (GB) | GPU dedicated/shared MB, 3 processes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Aion 2.3B | cpu / full | 0.976618 | 0.996972 (0.991368..1.000149) | 1.000 | 0.000000 | 2.145860 | 2.433 | n/a |
| Aion 2.3B | cpu / prefix | 0.150732 | 0.167474 (0.166864..0.168347) | 5.953 | 0.640450 | 2.153917 | 2.429 | n/a |
| Aion 2.3B | webgpu / full | 0.121666 | 0.124360 (0.123759..0.124918) | 1.000 | 0.000000 | 1.484974 | 1.579 | 1855.9/409.0; 1855.9/409.0; 1855.9/409.0 |
| Aion 2.3B | webgpu / prefix | 0.066435 | 0.068299 (0.067886..0.068609) | 1.821 | 0.332842 | 1.437965 | 0.946 | 1907.9/409.0; 1907.9/409.0; 1907.9/409.0 |
| Aion 2.3B | webgpu / iobinding | 0.052723 | 0.053842 (0.053799..0.053903) | 2.310 | 0.322270 | 1.479383 | 1.579 | 1903.9/409.0; 1903.9/409.0; 1903.9/409.0 |
| Phi-4-mini | cpu / full | 1.631129 | 1.665352 (1.664622..1.665985) | 1.000 | 0.000000 | 3.288120 | 3.902 | n/a |
| Phi-4-mini | cpu / prefix | 0.230220 | 0.258413 (0.257711..0.259273) | 6.445 | 1.430522 | 3.278264 | 3.852 | n/a |
| Phi-4-mini | webgpu / full | 0.263102 | 0.265848 (0.264516..0.267349) | 1.000 | 0.000000 | 3.028858 | 4.828 | 5528.5/381.8; 5528.5/381.8; 5528.5/381.8 |
| Phi-4-mini | webgpu / prefix | 0.090923 | 0.092807 (0.092590..0.093045) | 2.865 | 0.430294 | 3.018610 | 4.829 | 5549.0/381.8; 5549.0/381.8; 5549.0/381.8 |
| Phi-4-mini | webgpu / iobinding | 0.061005 | 0.062175 (0.062070..0.062250) | 4.276 | 0.401177 | 3.007992 | 4.829 | 5481.0/381.8; 5481.0/381.8; 5481.0/381.8 |
| SmolLM3-3B | cpu / full | 1.766898 | 1.796788 (1.795591..1.797574) | 1.000 | 0.000000 | 3.634997 | 4.522 | n/a |
| SmolLM3-3B | cpu / prefix | 0.257322 | 0.283589 (0.282509..0.285658) | 6.336 | 1.532032 | 3.642595 | 4.522 | n/a |
| SmolLM3-3B | webgpu / full | 0.224742 | 0.233505 (0.231087..0.235049) | 1.000 | 0.000000 | 2.439651 | 1.624 | 3278.7/256.8; 3278.7/256.8; 3278.7/256.8 |
| SmolLM3-3B | webgpu / prefix | 0.094993 | 0.097103 (0.097046..0.097184) | 2.405 | 0.313170 | 2.455181 | 1.623 | 3229.4/80.3; 3229.4/79.8; 3229.4/80.3 |
| SmolLM3-3B | webgpu / iobinding | 0.083332 | 0.085596 (0.085468..0.085848) | 2.728 | 0.296183 | 2.447287 | 1.623 | 3216.9/76.3; 3216.9/76.3; 3216.9/76.3 |

Host-path vs IO-binding GPU p95 means (seconds):

| Model | Host prefix | IO-binding |
| --- | ---: | ---: |
| Aion 2.3B | 0.068299 | 0.053842 |
| Phi-4-mini | 0.092807 | 0.062175 |
| SmolLM3-3B | 0.097103 | 0.085596 |

For every CPU 1 s p95 gate, use the maximum p95 among the three repeats, matching the conservative aggregation in `perf.py` and `score.py`; report the mean alongside the maximum when the result is marginal. PASS requires max ≤1.000 s.

| Model | Full p95 mean / max (s) | Full | Prefix p95 mean / max (s) | Prefix |
| --- | ---: | --- | ---: | --- |
| Aion 2.3B | 0.996972 / 1.000149 | FAIL (marginal) | 0.167474 / 0.168347 | PASS |
| Phi-4-mini | 1.665352 / 1.665985 | FAIL | 0.258413 / 0.259273 | PASS |
| SmolLM3-3B | 1.796788 / 1.797574 | FAIL | 0.283589 / 0.285658 | PASS |

Across different-day runs, the main performance run's CPU p95 was 0.72 s for Aion 2.3B and 1.30 s for SmolLM3-3B, lower than their full-prompt p95 in this prefix experiment (1.00 s and 1.80 s, respectively). Both runs used plain ONNX Runtime with default threads. The cause is unexplained; because the runs were made on different days, the two sets should not be compared directly. No rerun was performed.

Aion's full-prompt verdict is marginal FAIL under the maximum-repeat rule: mean p95 is 0.997 s and maximum p95 is 1.000 s when rounded (raw 1.000149 s, just above the 1 s ceiling). The three full-prompt p95 values were 0.991368, 1.000149, 0.999398 s. Phi-4-mini and SmolLM3 fail with full prompts and pass with prefix reuse.

Implementation notes:

- **Aion 2.3B:** Single decoder; GroupQueryAttention KV tensors use declared float16 cache shapes; fused RoPE uses implicit cached positions; attention mask spans prefix plus suffix.
- **Phi-4-mini:** Single decoder; declared float16 KV cache and prefix-plus-suffix attention mask; no position_ids input.
- **SmolLM3-3B:** Single graph; float16 past/present KV cache and position_ids begin at prefix length; attention mask spans prefix plus suffix.
- **GPU IO-binding:** Present KV outputs bind to WebGPU device 0; cache OrtValues are rebound directly as past inputs; logits alone bind/copy to CPU.

Caveats: one AMD GPU on Windows was tested; cache is per process and per prompt version, so any prompt change invalidates it. ASR/aligner coexistence was not tested, and there was no prefilter arm. Prefix-cache memory is included in measured working sets above. Prefix-reuse equivalence on TEST is not new scoring.

These CPU full-prompt latencies are not comparable to the main results' CPU table, where the Phi-4-mini baseline used the GenAI route. The OMP/ORT thread environment variables were unset and the runtime default intra-op setting was used; the actual runtime thread count was not recorded. The cause of the higher plain-ORT latencies is unexplained.

For Phi-4-mini specifically, full-prompt CPU p95 is plain ORT at 1.665 s in the prefix experiment and 1.680 s in the separate dual-route comparison run; the original GenAI-route p95 is 1.244 s in that route-comparison run. The original CPU result rows were not rescored. GPU full-prompt p95 values are 0.266 s (prefix experiment) and 0.265 s (GPU performance addendum); Aion GPU full-prompt p95 is 0.124 s (prefix experiment) and 0.122 s (GPU performance addendum). These are separately named runs, not contradictory same-run values.

### Post hoc robustness checks

The protocol listed four robustness checks, but they were originally not run. The variants below were defined by the coordinator after the main results: the protocol did not specify paraphrases, truncation levels, or metadata variants, and these variants were not frozen in advance. This post hoc analysis used DEV only (156 scored items; the four prescribed few-shot items were excluded), on the GPU arms of Aion 2.3B, Phi-4-mini, and SmolLM3-3B only. Each used the full prompt, frozen prompt version, and frozen thresholds (0.40, 0.15, and 0.75, respectively); no other models are covered. The variants file SHA-256 is `c384354b557097fef4eb7284c8d4da173597fb59254e08ac81b36a6c639e1481` and the paraphrases file SHA-256 is `fbec40afb8d8b29cf8451cdddb75fdb34e24c6d8048add76bf60da0e583052d7`.

Agreement is the fraction of decisions matching the unperturbed decision; flip directions are keep→censor / censor→keep. Accuracy is variant / original; macro accuracy is the variant's category-macro accuracy. Mean and maximum values are absolute changes in p(censor).

| Check | Model | n | Agreement | Flips keep→censor / censor→keep | Mean / max \|Δ p(censor)\| | Accuracy variant / original | Macro accuracy variant |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| Instruction paraphrase 1 | Aion 2.3B | 156 | 148/156 (94.9%) | 4 / 4 | 0.0311 / 0.1063 | 0.6538 / 0.6410 | 0.6600 |
| Instruction paraphrase 1 | Phi-4-mini | 156 | 150/156 (96.2%) | 0 / 6 | 0.0529 / 0.4200 | 0.6731 / 0.6731 | 0.6826 |
| Instruction paraphrase 1 | SmolLM3-3B | 156 | 144/156 (92.3%) | 4 / 8 | 0.0671 / 0.5264 | 0.7372 / 0.7500 | 0.7409 |
| Instruction paraphrase 2 | Aion 2.3B | 156 | 146/156 (93.6%) | 0 / 10 | 0.0413 / 0.1590 | 0.6538 / 0.6410 | 0.6604 |
| Instruction paraphrase 2 | Phi-4-mini | 156 | 151/156 (96.8%) | 2 / 3 | 0.0355 / 0.3145 | 0.6795 / 0.6731 | 0.6908 |
| Instruction paraphrase 2 | SmolLM3-3B | 156 | 141/156 (90.4%) | 6 / 9 | 0.0746 / 0.7296 | 0.7179 / 0.7500 | 0.7249 |
| Instruction paraphrase 3 | Aion 2.3B | 156 | 148/156 (94.9%) | 1 / 7 | 0.0271 / 0.0867 | 0.6410 / 0.6410 | 0.6514 |
| Instruction paraphrase 3 | Phi-4-mini | 156 | 150/156 (96.2%) | 1 / 5 | 0.0338 / 0.3935 | 0.6859 / 0.6731 | 0.6969 |
| Instruction paraphrase 3 | SmolLM3-3B | 156 | 143/156 (91.7%) | 3 / 10 | 0.0851 / 0.5807 | 0.7051 / 0.7500 | 0.7094 |
| Truncate to 12 words each side; 4 items changed | Aion 2.3B | 156 | 156/156 (100.0%) | 0 / 0 | 0.0019 / 0.1721 | 0.6410 / 0.6410 | 0.6514 |
| Truncate to 12 words each side; 4 items changed | Phi-4-mini | 156 | 156/156 (100.0%) | 0 / 0 | 0.0004 / 0.0605 | 0.6731 / 0.6731 | 0.6845 |
| Truncate to 12 words each side; 4 items changed | SmolLM3-3B | 156 | 156/156 (100.0%) | 0 / 0 | 0.0007 / 0.0487 | 0.7500 / 0.7500 | 0.7560 |
| Truncate to 6 words each side; 119 items changed | Aion 2.3B | 156 | 139/156 (89.1%) | 14 / 3 | 0.0571 / 0.3449 | 0.5833 / 0.6410 | 0.5901 |
| Truncate to 6 words each side; 119 items changed | Phi-4-mini | 156 | 149/156 (95.5%) | 7 / 0 | 0.0572 / 0.7049 | 0.6667 / 0.6731 | 0.6755 |
| Truncate to 6 words each side; 119 items changed | SmolLM3-3B | 156 | 146/156 (93.6%) | 7 / 3 | 0.0629 / 0.6715 | 0.7244 / 0.7500 | 0.7316 |
| Truncate to 3 words each side; 156 items changed | Aion 2.3B | 156 | 128/156 (82.1%) | 16 / 12 | 0.0843 / 0.4721 | 0.6410 / 0.6410 | 0.6418 |
| Truncate to 3 words each side; 156 items changed | Phi-4-mini | 156 | 142/156 (91.0%) | 12 / 2 | 0.1110 / 0.9194 | 0.6731 / 0.6731 | 0.6810 |
| Truncate to 3 words each side; 156 items changed | SmolLM3-3B | 156 | 137/156 (87.8%) | 13 / 6 | 0.1203 / 0.8429 | 0.6410 / 0.7500 | 0.6400 |
| Neutral speaker metadata | Aion 2.3B | 156 | 147/156 (94.2%) | 1 / 8 | 0.0360 / 0.1068 | 0.6603 / 0.6410 | 0.6748 |
| Neutral speaker metadata | Phi-4-mini | 156 | 152/156 (97.4%) | 4 / 0 | 0.0272 / 0.3023 | 0.6603 / 0.6731 | 0.6728 |
| Neutral speaker metadata | SmolLM3-3B | 156 | 144/156 (92.3%) | 0 / 12 | 0.0554 / 0.3403 | 0.7372 / 0.7500 | 0.7430 |
| Corpus-own boolean (literal true) | Aion 2.3B | 18 | 18/18 (100.0%) | 0 / 0 | 0.0459 / 0.0924 | 0.7778 / 0.7778 | 0.7922 |
| Corpus-own boolean (literal true) | Phi-4-mini | 18 | 17/18 (94.4%) | 1 / 0 | 0.0339 / 0.2257 | 0.8889 / 0.8333 | 0.9091 |
| Corpus-own boolean (literal true) | SmolLM3-3B | 18 | 15/18 (83.3%) | 1 / 2 | 0.0316 / 0.1526 | 0.7778 / 0.8333 | 0.8182 |
| Duplicate complete line | Aion 2.3B | 156 | 137/156 (87.8%) | 6 / 13 | 0.0767 / 0.2909 | 0.7115 / 0.6410 | 0.7178 |
| Duplicate complete line | Phi-4-mini | 156 | 146/156 (93.6%) | 9 / 1 | 0.0799 / 0.7730 | 0.6987 / 0.6731 | 0.7077 |
| Duplicate complete line | SmolLM3-3B | 156 | 133/156 (85.3%) | 12 / 11 | 0.1519 / 0.8072 | 0.6923 / 0.7500 | 0.6961 |

Across the three instruction paraphrases, 3.2–9.6% of decisions changed; SmolLM3-3B had the lowest agreement in each paraphrase (90.4–92.3%), while Phi-4-mini had the highest (96.2–96.8%). Truncation changed 119 items at six words and all 156 at three words; agreement at three words ranged from 82.1% to 91.0%. Duplicating the line changed 6.4–14.7% of decisions. These are observed comparisons, not evidence of a cause or generalization beyond the measured cases.

The corpus `speaker_meta` field is a boolean flag, not a speaker identity. The speaker-own variant therefore rendered the literal word `true` for the 18 DEV items where the flag was true; it is not a meaningful test of speaker identity and is shown only for completeness. The neutral-speaker replacement is the meaningful metadata check.

No identical-text, different-span complementary pairs exist in DEV, so a new DEV repeated-occurrence scoring was impossible. The 30 complementary pairs are TEST-only. The following CPU table covers all nine evaluated arms; the separate GPU table covers the three GPU arms. These are read-only recomputations from already-scored TEST results at the same frozen thresholds, not new evaluations:

#### CPU arms (all nine)

| Arm | Frozen threshold | Pairs | Both correct | Same decision: both censor | Same decision: both keep | Same decision total | Swapped decisions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Phi-4-mini | 0.15 | 30/30 | 2/30 | 17/30 | 11/30 | 28/30 | 0/30 |
| Aion 2.3B | 0.40 | 30/30 | 2/30 | 18/30 | 9/30 | 27/30 | 1/30 |
| Qwen3.5-0.8B | 0.45 | 30/30 | 4/30 | 10/30 | 16/30 | 26/30 | 0/30 |
| Qwen3.5-2B | 0.10 | 30/30 | 4/30 | 14/30 | 10/30 | 24/30 | 2/30 |
| Gemma 4 E2B | 0.05 | 30/30 | 0/30 | 18/30 | 11/30 | 29/30 | 1/30 |
| Ministral 3 3B | 0.50 | 30/30 | 1/30 | 8/30 | 20/30 | 28/30 | 1/30 |
| Qwen3.5-4B | 0.35 | 30/30 | 3/30 | 13/30 | 13/30 | 26/30 | 1/30 |
| Gemma 4 E4B | 0.05 | 30/30 | 0/30 | 26/30 | 4/30 | 30/30 | 0/30 |
| SmolLM3-3B | 0.75 | 30/30 | 2/30 | 16/30 | 11/30 | 27/30 | 1/30 |

#### GPU arms (separate comparison)

| Arm | Frozen threshold | Pairs | Both correct | Same decision: both censor | Same decision: both keep | Same decision total | Swapped decisions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Aion 2.3B | 0.40 | 30/30 | 2/30 | 17/30 | 9/30 | 26/30 | 2/30 |
| Phi-4-mini | 0.15 | 30/30 | 2/30 | 16/30 | 11/30 | 27/30 | 1/30 |
| SmolLM3-3B | 0.75 | 30/30 | 2/30 | 15/30 | 11/30 | 26/30 | 2/30 |

Both-correct means both decisions match their distinct gold labels. Same-decision counts are occurrence-identity failures split by decision; swapped means each occurrence received the other occurrence's correct decision. Counts are pair-level, mutually exclusive. Pair IDs are matched directly to corresponding scored result IDs, and their gold labels are verified.

Best nine-arm CPU result = 4/30; existing Summary statement = 4/30; match = **true**.

The best nine-arm CPU result is 4/30 fully correct pairs, matching the existing Summary. Across the nine CPU arms, 24–30 of 30 pairs had the same decision for both differently labelled occurrences; the separate GPU comparisons had 26–27. This is an observation that the tested models did not reliably separate the occurrences by marker, not a causal claim.

These results are limited to a synthetic corpus, small sample sizes, and three hand-written instruction paraphrases; the checks are not exhaustive.

### Real-dialogue spot check

The source was a private real-audiobook ASR transcript (one profane novel, ASR word-level transcript), kept outside the repository. This aggregate-only spot check covered all 468 distinct word-list hit occurrences from the POC: 408 had been censored and 60 flagged for review; categories were strong profanity (183), mild profanity (201), deity (81), and slur-ambiguous (3). Contexts were reconstructed from the word-level ASR transcript using punctuation for sentence boundaries, or 25 words on each side otherwise. The `aion-2.3b-gpu` and `phi4mini-gpu` arms used the full prompt and their frozen thresholds, 0.40 and 0.15 respectively. Category assignments were resolved for 39 items using a corpus-majority/stronger-category tie rule; 109 non-exact word matches were mapped to the closest corpus word and flagged.

One maintainer labelled 136 items using an offline page, with model decisions hidden: all 96 model-disagreement items plus a seeded (`20261203`), category-stratified sample of 40 agreement items. There were 372 agreement and 96 disagreement items in the 468-hit population; each sampled agreement label has weight 372/40 = 9.3 and each disagreement label weight 96/96 = 1. The two unsampled slur-agreement items do not enter the label numerator individually; they are only within the 372-item agreement stratum represented by the common 9.3 expansion weight. Their actual labels are unknown, so the retained records cannot support a label-specific sensitivity calculation. Weighted estimates use those stratum expansion weights. The confidence intervals use a Wilson score interval with weighted event/total counts and the Kish effective sample size, n_eff = (Σw)^2/Σ(w²), calculated over the relevant denominator's labelled observations, rather than plain Wilson intervals on raw counts. These intervals are approximate: a Wilson interval on weighted counts with Kish effective n, not a design-based interval; treat them as indicative, particularly for the 27-keep estimate. For Phi-4-mini's keep-items false-censor rate, the 27 labelled keeps yield an effective sample size of about 9.8, explaining the wide 22.5%–75.5% interval. The reported always-censor estimate is a stratified estimate, not an exact population count or an item-level sensitivity range. The labelled unit was sometimes a whole phrase (13 items, all labelled censor: 9 deity and 4 mild-profanity).

| Category | POC hits | Aion censor | Aion rate | Phi-4-mini censor | Phi-4-mini rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Strong profanity | 183 | 181 | 98.9% | 182 | 99.5% |
| Mild profanity | 201 | 110 | 54.7% | 173 | 86.1% |
| Deity | 81 | 18 | 22.2% | 23 | 28.4% |
| Slur-ambiguous | 3 | 0 | 0.0% | 1 | 33.3% |

| Category | Both agree | Disagree |
| --- | ---: | ---: |
| Strong profanity | 180 | 3 |
| Mild profanity | 128 | 73 |
| Deity | 62 | 19 |
| Slur-ambiguous | 2 | 1 |

| Category | Disagree censor / keep | Agree-sample censor / keep |
| --- | ---: | ---: |
| Strong profanity | 3 / 0 | 19 / 0 |
| Mild profanity | 53 / 20 | 11 / 3 |
| Deity | 16 / 3 | 6 / 1 |
| Slur-ambiguous | 1 / 0 | 0 / 0 |

| Evaluation | Model | Accuracy | False-keep | False-censor |
| --- | --- | ---: | ---: | ---: |
| Reweighted, all labels | Aion 2.3B | 74.0% (61.8%–83.3%) | 26.9% (16.7%–40.2%) | 20.4% (5.8%–51.7%) |
| Reweighted, all labels | Phi-4-mini | 81.7% (70.3%–89.4%) | 13.9% (7.0%–25.7%) | 48.7% (22.5%–75.5%) |
| Excluding 13 phrase labels | Aion 2.3B | 78.3% (65.7%–87.1%) | 21.9% (12.4%–35.8%) | 20.6% (5.7%–52.6%) |
| Excluding 13 phrase labels | Phi-4-mini | 85.3% (73.7%–92.3%) | 9.4% (3.9%–21.2%) | 47.7% (21.4%–75.2%) |

| Label stratum | Censor | Keep | Total |
| --- | ---: | ---: | ---: |
| Disagree | 73 | 23 | 96 |
| Agree | 36 | 4 | 40 |

| Model | Correct on all 96 disagreements | Strong | Mild | Deity | Slur-ambiguous |
| --- | ---: | ---: | ---: | ---: | ---: |
| Aion 2.3B | 30/96 | 1/3 | 25/73 | 4/19 | 0/1 |
| Phi-4-mini | 66/96 | 2/3 | 48/73 | 15/19 | 1/1 |

Exact two-sided McNemar p on the 96 labelled discordant items: 0.000306.

| Baseline | Reweighted accuracy (95% Wilson interval) |
| --- | ---: |
| Always censor | 87.1% (76.6%–93.4%) |
| Always keep | 12.9% (6.6%–23.4%) |
| Category rule | 51.5% (39.3%–63.5%) |

| Labelled keep rate | Keeps / labelled |
| --- | ---: |
| Strong profanity | 0/22 (0.0%) |
| Mild profanity | 23/87 (26.4%) |
| Deity | 4/26 (15.4%) |
| Slur-ambiguous | 0/1 (0.0%) |

On this one labeller's labels, Phi-4-mini was significantly better than Aion on the all-discordance paired test.

Because all 96 discordant items were labelled, this paired test covers every discordant item among the 468 hits. The only real-data result is always-censor 87.1% > Phi-4-mini 81.7% > Aion 74.0%; these estimates come from one labeller's labels, and the models' Wilson intervals overlap. Phi-4-mini was significantly better than Aion on one labeller's labels on the all-discordance paired test. Aion's additional errors were mostly mild-profanity and deity items it kept that the maintainer labelled censor. The table shows deity censor rates of 22.2% (Aion) and 28.4% (Phi-4-mini), compared with a labelled deity keep rate of 15.4%; it does not establish how many exclamation-style uses were kept. The reported always-censor estimate is a stratified estimate; two slur-agreement labels were not present in the sample, so an exact item-level sensitivity range cannot be recovered from retained labels. The hypothesis that a judge adds value where real keeps occur, and whether its role includes rescuing keeps, is deferred to Issue #109. Phi-4-mini falsely censored 48.7% of keeps after reweighting (95% approximate interval 22.5%–75.5%), estimated from only 27 labelled keeps.

This is a limited spot check, not a general real-world accuracy estimate: one labeller, one profane novel, ASR text, and 27 labelled keeps. The estimates depend on reweighting from a 40-item agreement sample; labels were not double-annotated, and no label-guide calibration beyond the protocol was performed. Two slur-agreement labels were omitted; their labels and exact effect on the baseline cannot be determined from retained labels. Small category cells are uncertain, including slur-ambiguous (n=1). No source text, title, chapter names, timestamps, occurrence identifiers, or verbatim snippets are reproduced here. Phrase-level censoring units and their effect are follow-ups for Issue #108; judge value versus the strong always-censor baseline is a hypothesis for Issue #109.

### Scope and limitations

Evidence is from one AMD GPU on Windows only: AMD Radeon RX 7900 XT. No NVIDIA, Intel, Linux, or macOS GPU was tested. The onnxruntime-ep-webgpu 0.6.0 distribution publishes Windows x64/ARM64, Linux x64/ARM64, and macOS 14+ universal2 wheels (PyPI metadata verified 2026-12-03); wheel availability does not establish runtime behavior on those platforms.

The post hoc robustness checks above are DEV-only and limited to the three measured GPU arms; they do not establish robustness for other models. Variants were coordinator-defined after the main results and were not frozen in advance. GPU utilization was not measured; these timings are not an upper bound on achievable GPU throughput. Batching was tested and was not materially helpful in these runs. Prefix reuse was tested on CPU and WebGPU as detailed above; avoiding CPU fallbacks remains untested. The cache is per process and per prompt version, and any prompt change invalidates it. For Issue #105, standard ONNX Runtime plus the WebGPU plugin ran these three models; the ONNX Runtime GenAI route was not used for GPU runs. No ASR/aligner coexistence test was performed.

## Limits, omissions, and approvals

- The main evaluation is a synthetic, generic word-in-context corpus. Beyond the limited one-transcript spot check above, no broader real-line accuracy, multilingual, cross-machine/platform, or ASR/aligner coexistence evaluation was performed. One Windows PC does not establish general performance. “God” appears in 40 of 120 deity TEST items with exact casing, and in 41 items case-insensitively (about 34%). TEST is imbalanced: 242 censor and 192 keep labels. Follow-ups: phrase-level censoring unit (#108); judge role when always-censor is a strong baseline (#109); memory and latency alongside ASR and aligner (#110).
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
