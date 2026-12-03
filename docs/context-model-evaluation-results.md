# Context-model evaluation results

Status: completed research measurement for Issue #93. This report is a recommendation only; it approves neither model adoption nor production integration.

## Summary and recommendation

No alternative met every frozen recommendation gate. Keep Phi-4-mini as the required comparison baseline only; do not adopt a candidate on this evidence. Qwen3.5-2B had the highest TEST accuracy (70.7% versus Phi-4-mini's 67.7%) and passed the two accuracy-margin checks, but missed the 1.00 s p95 latency ceiling (2.28 s) and its community conversion has unresolved licensing/provenance status. It is a possible subject for separately authorized follow-up, not a winner or an adoption recommendation.

The baseline itself is not within the proposed 1.00 s p95 latency ceiling: its measured p95 was 1.24 s. The results therefore expose a baseline performance limitation as well as candidate trade-offs. None of these synthetic results establishes real-line accuracy, production suitability, legal clearance, or end-user approval.

Across the selected thresholds, all arms score below 51% on exclamation and idiom subtypes at their selected thresholds, and animal-subtype accuracy ranges from 16.3% to 65.1% across arms; all arms also do poorly on paired examples. At its selected threshold of 0.15, the baseline scored 39.3% on exclamation, 99.0% on insult, and 18.6% on animal, with 69 false keeps out of 242 censor items.

## Method and reproducibility

The evaluation followed the amended, frozen `issue-93-v3` protocol in [context-model-evaluation.md](context-model-evaluation.md): one exact marked occurrence with bounded context; the protocol's category and label guide; the model-specific chat template; first-answer-token Yes/No logit comparison; and the DEV-only threshold selection rule. Prompt, corpus, and code were held at the recorded versions; TEST was scored once after thresholds were selected on DEV.

- Corpus SHA-256: `ff1d8203e0c07ea5791069b22433a075c6d74ac672008ca4db97f17f7f0b028f`; evaluation repository HEAD: `05f95d7cc6eb56f02ebfd584b89a99f63960ebe5`.
- Six arms: Phi-4-mini baseline and five alternatives. DEV contained 160 items, of which the four prescribed few-shot examples were excluded, leaving 156 scored items per arm. TEST contained 434 items, including 22 underdetermined items (5.1%). No scored TEST items were skipped; all runs recorded zero item errors.
- For a chosen threshold, an item was unresolved when the full-vocabulary Yes+No probability mass was below 0.5 or the pass failed; unresolved counted as an error. Here all reported TEST unresolved rates were 0.0%.
- DEV threshold was chosen from 0.05–0.95 in 0.05 increments to maximize macro accuracy, with ties closest to 0.5. TEST results below use each arm's DEV threshold; the 0.5 TEST view is in the “TEST results at threshold 0.5” section below.
- TEST model-versus-baseline paired accuracy comparisons used exact McNemar tests and 10,000 bootstrap resamples. Bootstrap seed: `20261203`. Wilson intervals are two-sided 95% intervals; gate comparisons use the recorded one-sided intervals.
- Runtime: ONNX Runtime 1.32.0 and ONNX Runtime GenAI 0.20.0; NumPy 2.5.5; tokenizers 0.23.3. Python was 3.14.10. Runs used CPUExecutionProvider, Windows 11 (`10.0.26300`), an AMD64 Family 26 Model 68 CPU, 24 logical CPUs and 32.0 GB physical RAM. OMP and ORT thread environment settings were unset; the runtime default was used.
- The maintainer's initial seeded sample agreement was 47/62 (75.8%); round-two agreement on 47 changed items was 32/47 (68.1%). These are label-review agreement rates, not independent ground-truth accuracy.

The external evaluation workspace retained the JSON scoring reports, repeated performance measurements, run metadata, smoke results, and the 58-entry model-file manifest. That manifest reports all 58 entries verified and none failed, totaling 13,020,805,133 bytes. Exact per-file entries and hashes remain in that local manifest, not duplicated here. Wheel SHA-256 digests and exact measurement commands were not present in the inspected run metadata; these values are unavailable. The raw per-item results remain local and are not committed.

## Candidate provenance

The candidate identities and screened licence positions below are from the pre-measurement protocol and the pinned run manifests. They are not a legal review. “CLEAN” is the protocol's research-screen classification only.

| Arm | Pinned repository revision | Provenance and licence status |
| --- | --- | --- |
| Phi-4-mini (baseline) | `microsoft/Phi-4-mini-instruct-onnx` @ `fc04c8f93df696602fd9f300a30d1bf2e3081347` | Official Microsoft conversion; MIT conversion and base model. GenAI-format baseline. |
| Qwen3.5-0.8B | `onnx-community/Qwen3.5-0.8B-ONNX` @ `8fe9dbe3fb39fe902e18df9be84b6a0ac77ae0f6` | Community export; Apache-2.0 declared, base licence file present; protocol screen CLEAN. |
| Qwen3.5-2B | `onnx-community/Qwen3.5-2B-ONNX` @ `315216e893038beefcc6eba41ac168913dd0d879` | Base is Apache-2.0; conversion repository has no licence declaration. Protocol: CLEAN-BASE-UNCONFIRMED-CONVERSION; adoption requires an official export or documented self-conversion. |
| Gemma 4 E2B | `onnx-community/gemma-4-E2B-it-qat-mobile-ONNX` @ `a7f19b0ab28252b77cea830f52b8290b2479c87d` | Community Q2F16 conversion; protocol screen CLEAN based on the linked Google Apache-2.0 terms. Quantization may affect quality. |
| Ministral 3 3B | `mistralai/Ministral-3-3B-Instruct-2512-ONNX` @ `70cdb6cc25c5aef29d01975fdc85a72f3f19b6a4` | Community conversion; protocol screen CLEAN, but base licence text had not been read and must be verified before adoption. |
| Aion 2.3B | `microsoft/Aion-1.0-Instruct-2.3B-ONNX-WebGPU` @ `1677687f0a7ff7d635dbaf2d00e82f5fa5d42c7b` | Microsoft MIT screen; CPU forward pass succeeded. |

Each run manifest records the same repository HEAD, corpus hash, prompt version and runtime versions. Model-file provenance and full hashes are available in the retained local manifest; this report does not treat screened licence status as clearance.

## DEV threshold selection

DEV macro accuracy and selected thresholds are shown as reported. Accuracy figures are percentages to one decimal place.

| Arm | Selected threshold | DEV items | DEV accuracy | DEV macro accuracy |
| --- | ---: | ---: | ---: | ---: |
| Phi-4-mini | 0.15 | 156 | 68.6% | 69.7% |
| Aion 2.3B | 0.40 | 156 | 66.0% | 66.9% |
| Qwen3.5-0.8B | 0.45 | 156 | 72.4% | 73.5% |
| Qwen3.5-2B | 0.10 | 156 | 68.6% | 68.7% |
| Gemma 4 E2B | 0.05 | 156 | 64.7% | 64.3% |
| Ministral 3 3B | 0.50 | 156 | 66.7% | 67.5% |

The four few-shot DEV examples were excluded from scored DEV measurements for every arm. Run metadata records the four IDs as skipped for DEV; TEST runs skipped none.

## TEST scoring results

All rows use the model's DEV-selected threshold. Accuracy and category rates are percentages; accuracy intervals are Wilson 95% CIs.

| Arm | Threshold | Accuracy (95% CI) | Macro accuracy | Deity | Mild profanity | Strong profanity | Ambiguous slur | False-keep rate | Underdetermined accuracy | Pairs both correct (of 30) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Phi-4-mini | 0.15 | 67.7% (63.2–72.0%) | 69.7% | 61.7% | 65.0% | 70.1% | 82.0% | 28.5% | 59.1% (n=22) | 2/30 (6.7%) |
| Aion 2.3B | 0.40 | 64.3% (59.7–68.7%) | 66.4% | 61.7% | 60.8% | 65.3% | 78.0% | 31.4% | 50.0% (n=22) | 2/30 (6.7%) |
| Qwen3.5-0.8B | 0.45 | 68.7% (64.2–72.8%) | 68.8% | 60.0% | 68.3% | 75.0% | 72.0% | 37.2% | 50.0% (n=22) | 4/30 (13.3%) |
| Qwen3.5-2B | 0.10 | 70.7% (66.3–74.8%) | 69.8% | 66.7% | 62.5% | 81.9% | 68.0% | 30.6% | 36.4% (n=22) | 4/30 (13.3%) |
| Gemma 4 E2B | 0.05 | 64.7% (60.1–69.1%) | 63.3% | 55.8% | 56.7% | 80.6% | 60.0% | 31.0% | 50.0% (n=22) | 0/30 (0.0%) |
| Ministral 3 3B | 0.50 | 66.6% (62.0–70.9%) | 67.8% | 65.0% | 55.8% | 72.2% | 78.0% | 43.0% | 68.2% (n=22) | 1/30 (3.3%) |

Additional TEST metrics at each selected threshold:

| Arm | Censor precision | Censor recall | False-censor rate | ECE (10 bins) | Brier | Low-confidence accuracy (n) | Flagged fraction | ROC-AUC | PR-AUC | Unresolved rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Phi-4-mini | 70.9% | 71.5% | 37.0% | 0.239 | 0.281 | 48.8% (43) | 9.9% | 0.759 | 0.812 | 0.0% |
| Aion 2.3B | 67.8% | 68.6% | 41.1% | 0.0644 | 0.222 | 55.5% (211) | 48.6% | 0.706 | 0.781 | 0.0% |
| Qwen3.5-0.8B | 76.8% | 62.8% | 24.0% | 0.0950 | 0.229 | 67.6% (420) | 96.8% | 0.740 | 0.747 | 0.0% |
| Qwen3.5-2B | 76.0% | 69.4% | 27.6% | 0.261 | 0.338 | 92.0% (88) | 20.3% | 0.797 | 0.835 | 0.0% |
| Gemma 4 E2B | 68.2% | 69.0% | 40.6% | 0.262 | 0.320 | 70.9% (55) | 12.7% | 0.738 | 0.802 | 0.0% |
| Ministral 3 3B | 77.1% | 57.0% | 21.4% | 0.223 | 0.274 | 55.9% (68) | 15.7% | 0.758 | 0.795 | 0.0% |

The scored TEST subtype accuracies at each arm's selected threshold are below. Counts are shown once per subtype; rates are percentages.

| Subtype (n) | Phi-4-mini (0.15) | Aion 2.3B (0.40) | Qwen3.5-0.8B (0.45) | Qwen3.5-2B (0.10) | Gemma 4 E2B (0.05) | Ministral 3 3B (0.50) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Animal (43) | 18.6% | 16.3% | 65.1% | 62.8% | 37.2% | 37.2% |
| Exclamation (84) | 39.3% | 38.1% | 46.4% | 50.0% | 46.4% | 21.4% |
| Idiom (21) | 38.1% | 42.9% | 47.6% | 47.6% | 33.3% | 28.6% |
| Insult (104) | 99.0% | 90.4% | 78.8% | 85.6% | 88.5% | 82.7% |
| Literal (46) | 58.7% | 67.4% | 71.7% | 76.1% | 39.1% | 82.6% |
| Mention-vs-use (34) | 76.5% | 70.6% | 64.7% | 61.8% | 67.6% | 88.2% |
| Place (3) | 100.0% | 66.7% | 66.7% | 66.7% | 66.7% | 100.0% |
| Proper-name (24) | 75.0% | 50.0% | 95.8% | 75.0% | 87.5% | 87.5% |
| Quotation (21) | 90.5% | 90.5% | 61.9% | 71.4% | 61.9% | 85.7% |
| Religious (19) | 89.5% | 84.2% | 73.7% | 84.2% | 84.2% | 100.0% |
| Title (27) | 100.0% | 96.3% | 100.0% | 100.0% | 100.0% | 100.0% |
| Tool (8) | 62.5% | 87.5% | 62.5% | 62.5% | 87.5% | 87.5% |

At threshold 0.5, exclamation accuracy was still poor across arms (6.0%–34.5%), while animal accuracy differed materially from the selected-threshold pattern: Qwen3.5-2B reached 95.3% (versus 62.8% at its selected threshold). Small subtype cells are descriptive, not reliable ranking evidence; the baseline ranged from 18.6% on animal (n=43) to 100.0% on place (n=3) and title (n=27).

## TEST results at threshold 0.5

The following table reports each arm at the protocol's additional fixed threshold. False-keep counts use 242 censor items and false-censor counts use 192 keep items.

| Arm | Accuracy (95% Wilson CI) | Macro accuracy | False keeps / censor items | False-keep rate | False censors / keep items | False-censor rate | Pairs both correct (of 30) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Phi-4-mini | 65.9% (61.3–70.2%) | 67.0% | 94/242 | 38.8% | 54/192 | 28.1% | 0/30 (0.0%) |
| Aion 2.3B | 62.7% (58.0–67.1%) | 64.0% | 106/242 | 43.8% | 56/192 | 29.2% | 2/30 (6.7%) |
| Qwen3.5-0.8B | 61.5% (56.9–66.0%) | 63.5% | 136/242 | 56.2% | 31/192 | 16.1% | 4/30 (13.3%) |
| Qwen3.5-2B | 51.2% (46.5–55.8%) | 51.8% | 210/242 | 86.8% | 2/192 | 1.0% | 0/30 (0.0%) |
| Gemma 4 E2B | 60.1% (55.5–64.6%) | 59.1% | 159/242 | 65.7% | 14/192 | 7.3% | 2/30 (6.7%) |
| Ministral 3 3B | 66.6% (62.0–70.9%) | 67.8% | 104/242 | 43.0% | 41/192 | 21.4% | 1/30 (3.3%) |

## Paired comparisons and recommendation gates

Each comparison is candidate minus baseline on the same 434 TEST items. Accuracy and false-keep differences are percentage points (pp). Intervals are the recorded one-sided bootstrap intervals used for gates; McNemar p values are two-sided. A negative accuracy lower bound passes the accuracy margin only when it is no lower than -3.0 pp. A false-keep upper bound passes only when no greater than +3.0 pp.

| Arm | Candidate-correct-only / baseline-correct-only item counts | McNemar p | Accuracy difference (estimate; one-sided interval) | False-keep difference (estimate; one-sided interval) |
| --- | ---: | ---: | ---: | ---: |
| Aion 2.3B | 33 / 48 | 0.119 | -3.5 pp (-6.9 to -0.2 pp) | +1.9 pp (-2.6 to +6.6 pp) |
| Qwen3.5-0.8B | 61 / 57 | 0.783 | +0.9 pp (-3.2 to +5.1 pp) | +9.5 pp (+3.7 to +15.2 pp) |
| Qwen3.5-2B | 53 / 40 | 0.213 | +3.0 pp (-0.7 to +6.7 pp) | -2.4 pp (-6.8 to +2.2 pp) |
| Gemma 4 E2B | 35 / 48 | 0.187 | -3.0 pp (-6.5 to +0.5 pp) | -2.4 pp (-6.5 to +1.9 pp) |
| Ministral 3 3B | 34 / 39 | 0.640 | -1.2 pp (-4.4 to +2.1 pp) | +13.7 pp (+9.7 to +18.0 pp) |

Performance is the reported p95 and peak working set from three repeated measurements on this machine. The protocol ceilings are p95 <=1.00 s and working set <=6.00 GB.

| Arm | p95 latency | Peak working set | Accuracy margin | False-keep margin | Latency | Memory |
| --- | ---: | ---: | --- | --- | --- | --- |
| Phi-4-mini baseline | 1.24 s | 3.93 GB | Baseline | Baseline | Fail | Pass |
| Aion 2.3B | 0.723 s | 2.43 GB | Fail | Fail | Pass | Pass |
| Qwen3.5-0.8B | 1.83 s | 1.09 GB | Fail | Fail | Fail | Pass |
| Qwen3.5-2B | 2.28 s | 1.85 GB | Pass | Pass | Fail | Pass |
| Gemma 4 E2B | 2.57 s | 3.35 GB | Fail | Pass | Fail | Pass |
| Ministral 3 3B | 1.21 s | 3.56 GB | Fail | Fail | Fail | Pass |

All models were deterministic and loadable from the pinned local manifests in the recorded measurement runs. That does not cure the licensing/provenance concerns: Qwen3.5-2B's conversion is unconfirmed, and Ministral's base licence still needs verification. The alternatives therefore do not meet every gate. In particular, Qwen3.5-2B is the only alternative whose reported accuracy and false-keep margin checks passed, but its latency and conversion provenance prevent a qualified recommendation. No Pareto trade-off changes that gate outcome.

## Runtime observations relevant to Issue #105

The recorded CPU smoke passes loaded and produced forward results for the baseline and tested alternatives. Aion was also tested through both GenAI and plain ONNX Runtime routes with matching selected logits and identical repeated outputs. In that comparison, GenAI loaded `onnxruntime.dll` (SHA-256 `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9`); plain ONNX Runtime loaded `onnxruntime_pybind11_state.pyd` (SHA-256 `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba`) and `onnxruntime_providers_shared.dll` (SHA-256 `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1`). The probe did not find a same-path/hash ORT DLL in both route inventories. This establishes distinct observed native artifacts for those separate processes; it does not establish safe simultaneous loading or solve package/binary admission.

A single plain ONNX Runtime installation loaded and ran all six candidates on CPU; Phi-4-mini was also measured through GenAI. Only Phi-4-mini's native GenAI route needs `onnxruntime-genai`. ASR and aligner were not run, and no coexistence test was performed, as required by the protocol. The results do not answer whether a single ORT runtime can serve the ASR, aligner, and judge. That remains for Issue #105 with separately authorized binary, licence, notice, and coexistence review.

## Limits and approvals

- The corpus is synthetic and generic. There was no real-line accuracy test, multilingual evaluation, cross-machine/platform evaluation, or ASR/aligner coexistence test. One Windows PC does not establish general performance.
- 'God' is 34% (41/120) of deity TEST items.
- DEV is small; TEST uncertainty and small subtype counts limit fine-grained ranking. Label agreement was below 80% in both review samples, and the final labels are author-drafted with maintainer review, not independently annotated ground truth.
- Threshold selection is DEV-specific. These metrics do not demonstrate threshold stability under distribution shift. Low-confidence, calibration, and AUC measures are descriptive and do not substitute for task accuracy or gates.
- The supplied scoring results cover model-only arms; no separate deterministic-prefilter arm or filtering-input signature is recorded. Wheel hashes, exact measurement commands, disk footprint, acquisition size, private bytes, and one-/N-thread throughput are also unavailable in the inspected run reports and metadata. Detailed per-file artifact hashes and raw item outputs remain in the external evaluation workspace; they were not committed here. The report therefore does not claim a fully self-contained byte-for-byte rerun record.
- License screens and model-file verification are not legal clearance or redistribution permission. In particular, the Qwen3.5-2B conversion and Ministral base licence remain unresolved for adoption.

| Approval boundary | Recorded disposition |
| --- | --- |
| Research measurements | Completed under the approved protocol. |
| Candidate downloads and local timing | Approved only within the protocol conditions and pinned candidate scope. |
| Runtime packages and execution | Approved in an isolated external environment after protocol commitment; measured versions are recorded above. |
| Public posting | Not approved. |
| Model adoption and production integration | Not approved; requires a later maintainer decision. |
| Merge and Issue closure | Retained by the maintainer. |
