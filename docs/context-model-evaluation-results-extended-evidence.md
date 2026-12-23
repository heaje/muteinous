# Context-model evaluation results — extended evidence

[Parent record and current limitations](context-model-evaluation-results.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

**Status clarification (2026-12-17):** References below to independent legal review for retained runtime/model provenance are superseded by the [per-artifact maintainer licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). They do not waive applicable evidence or license-imposed obligations.

GPU experiments are historical under the CPU-only decision; CPU prefix reuse and the real-dialogue spot check remain research evidence, not production adoption.

## Runtime findings relevant to Issue #105

The recorded Aion probe successfully loaded and forwarded through both ONNX Runtime GenAI and plain ONNX Runtime routes, with matching selected logits and identical repeated outputs. GenAI loaded `onnxruntime.dll` (SHA-256 `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9`); plain ONNX Runtime loaded `onnxruntime_pybind11_state.pyd` (SHA-256 `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba`) and `onnxruntime_providers_shared.dll` (SHA-256 `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1`). The probe did not find the same-path/hash ORT DLL in both route inventories. This establishes distinct observed artifacts in those separate processes, not safe simultaneous loading or package/binary admission.

The retained CPU smoke records include successful forward passes for Phi-4-mini and the five Wave 1 alternatives; the same plain ONNX Runtime installation was used for those alternatives. Phi-4-mini also has a measured GenAI route. Wave 2 model measurements are present in the all-model scoring/performance records, but no Wave 2 smoke artifacts are supplied in the `smoke` directory. Do not infer a Wave 2 dual-route comparison. ASR and aligner were not run, and no coexistence test was performed; At the time of this research, Issue #105 tracked runtime binary/license/notice review. It is now closed as an evidence task, not clearance. [#120](https://github.com/heaje/muteinous/issues/120) owned replacement-specific admission and, until 2026-12-19, U1–U4 (closed not planned; NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)); U1–U4 were reassigned to [#160](https://github.com/heaje/muteinous/issues/160) on 2026-12-19 (ownership only); retained CPU runtime/recognizer provenance is now tracked under #140, #209 and #210 ([2026-12-23 ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210)); [#140](https://github.com/heaje/muteinous/issues/140) owns exact frozen-bundle, notices and packaging checks; [#161](https://github.com/heaje/muteinous/issues/161) owns deferred native Linux/macOS CPU and applicable platform-artifact review. Combined CPU memory/latency and coexistence evidence remain in [#110](https://github.com/heaje/muteinous/issues/110); context-model admission/integration remains separate in [#97](https://github.com/heaje/muteinous/issues/97). Historical WebGPU observations do not establish current CPU-path coexistence.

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

This is a limited spot check, not a general real-world accuracy estimate: one labeller, one profane novel, ASR text, and 27 labelled keeps. The estimates depend on reweighting from a 40-item agreement sample; labels were not double-annotated, and no label-guide calibration beyond the protocol was performed. Two slur-agreement labels were omitted; their labels and exact effect on the baseline cannot be determined from retained labels. Small category cells are uncertain, including slur-ambiguous (n=1). No source text, title, chapter names, timestamps, occurrence identifiers, or verbatim snippets are reproduced here. Phrase-level censoring units and their effect are follow-ups for Issue #108; judge value versus the strong always-censor baseline is a hypothesis for Issue #109. **Dated note (2026-12-23):** the unit has since been decided; its effect remains unevaluated. See the [#108 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108).

### Scope and limitations

Evidence is from one AMD GPU on Windows only: AMD Radeon RX 7900 XT. No NVIDIA, Intel, Linux, or macOS GPU was tested. The onnxruntime-ep-webgpu 0.6.0 distribution publishes Windows x64/ARM64, Linux x64/ARM64, and macOS 14+ universal2 wheels (PyPI metadata verified 2026-12-03); wheel availability does not establish runtime behavior on those platforms.

The post hoc robustness checks above are DEV-only and limited to the three measured GPU arms; they do not establish robustness for other models. Variants were coordinator-defined after the main results and were not frozen in advance. GPU utilization was not measured; these timings are not an upper bound on achievable GPU throughput. Batching was tested and was not materially helpful in these runs. Prefix reuse was tested on CPU and WebGPU as detailed above; avoiding CPU fallbacks remains untested. The cache is per process and per prompt version, and any prompt change invalidates it. For Issue #105, standard ONNX Runtime plus the WebGPU plugin ran these three models; the ONNX Runtime GenAI route was not used for GPU runs. No ASR/aligner coexistence test was performed.

