# Context-model evaluation results — method provenance

[Parent record and current limitations](context-model-evaluation-results.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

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
- **Post hoc robustness checks:** the four protocol checks were originally not run. Coordinator-defined variants were later scored on DEV only for three GPU arms; the variants were not frozen in advance, the protocol did not define the paraphrases/truncation levels/metadata variants, and no other models were covered. The post hoc results and the absence of eligible DEV repeated-occurrence pairs are detailed in [Post hoc robustness checks](context-model-evaluation-results-extended-evidence.md#post-hoc-robustness-checks).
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

