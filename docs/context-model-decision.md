# Context model decision record (#241)

The maintainer decided on 2026-12-28 to adopt Phi-4-mini, provisionally, and
confirmed its runtime. The
decision is the [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-28-provisionally-adopt-phi-4-mini-as-the-context-judge-model-241);
this page records the exact artifacts, their provenance and what the evidence
does and does not show.

**Only the developer diagnostic command calls the context model** (#102); there is no user-facing workflow or setup flow. [#242](https://github.com/heaje/muteinous/issues/242) implemented the model adapter and acquisition behind the [judge contract](context-judge.md) and ran the model on the CPU ([runtime qualification](#runtime-qualification-242)). This record itself authorizes no download, execution or dependency change. The user approval and hash verification of [D144](architecture/decisions-speech.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse) still apply.

## Model

| Field | Value |
| --- | --- |
| Model repository (Hugging Face) | `microsoft/Phi-4-mini-instruct-onnx`, published by Microsoft |
| Revision | `fc04c8f93df696602fd9f300a30d1bf2e3081347` |
| Export folder | `cpu_and_mobile/cpu-int4-rtn-block-32-acc-level-4/` |
| Base model | `microsoft/Phi-4-mini-instruct`; the research protocol recorded revision `cfbefacb99257ffa30c83adab238a50856ac3083` |

Which base revision the export was converted from, and with which tool version,
has not been established.

### Files

| File in the export folder | Bytes | SHA-256 |
| --- | ---: | --- |
| `added_tokens.json` | 249 | `d4f2aceb0f20b71dd1f4bcc7e052e4412946bf281840b8f83d39f259571af486` |
| `config.json` | 2,504 | `ac65d86061d3d0d704ee2511fd0eb8713ef19eb6eedba17c3080a4165d5b933b` |
| `configuration_phi3.py` | 10,875 | `ec2044b77d0b8111640ac134daa3af1f40dc552a739f8959626e7e58ea3352df` |
| `genai_config.json` | 1,520 | `0fcfa1e663f2bc867f8dc62fae65dd0924f0a4d68b43d1234df742dd19171470` |
| `merges.txt` | 2,418,348 | `856ce61180bb689282eed6b3a6838bb1f438399be23aefe9d20eb379791fb4ad` |
| `model.onnx` | 52,118,230 | `701aa5d185b6a782bc27104a990dd5b634fa507840b7c42f7ee6f1fb812d0b83` |
| `model.onnx.data` | 4,856,573,952 | `cb0267fa60befa1a4ade8c98b6d32a3d67f51abbd307c7f793f132e8d9092131` |
| `special_tokens_map.json` | 587 | `aff38493227d813e29fcf8406e8e90062f1f031aa47d589325e9c31d89ac7cc3` |
| `tokenizer.json` | 15,524,095 | `382cc235b56c725945e149cc25f191da667c836655efd0857b004320e90e91ea` |
| `tokenizer_config.json` | 2,960 | `c565326a315fbe62cda093a59d298828c8f3f823122661325f41f3ba577a7dec` |
| `vocab.json` | 3,910,310 | `6cb65a857824fa6615bb1782d95d882617a8bbce1da0317118586b36f39e98bd` |

Total: 4,930,563,630 bytes (4.59 GiB).

The hashes come from the research
[manifest](../benchmarks/context_model/manifest.json) of the files used in
[#93](https://github.com/heaje/muteinous/issues/93). On 2026-12-28 the public
file metadata at this revision was compared with it, without downloading model
files. All 11 sizes match. SHA-256 matches for the nine files for which the hub
publishes one. For `configuration_phi3.py` and `merges.txt` the hub publishes
only a Git blob SHA-1, which matches the manifest's; their SHA-256 comes from
the manifest alone.

The research's plain ONNX Runtime code reads `model.onnx` (with `model.onnx.data`) and `tokenizer.json` ([code](../benchmarks/context_model/evalcore.py)). `genai_config.json` configures the ONNX Runtime GenAI route. `configuration_phi3.py` is Python source, and this decision does not permit running it. The application acquires only `model.onnx`, `model.onnx.data` and `tokenizer.json`, 4,924,216,277 bytes (#242).

## Licence and provenance

Recorded for [D168–D171](architecture/decisions-governance.md#approved-external-tool-architecture-2026-11-28):

- **Export:** the repository's model card metadata declares MIT, and a `LICENSE`
  file is present at its root (1,084 bytes, Git blob SHA-1
  `8ab7b4964d147858b89544e8ca33203237161edc`).
- **Base model:** its metadata declares MIT; `LICENSE` and `NOTICE.md` files are
  present.
- The licence and notice texts were not read or copied for this record. This is
  not a legal review or clearance.
- **Purpose and platform:** contextual censor/keep judgment on the CPU. Only
  Windows was measured.
- **Acquisition:** application-managed, on demand, from the pinned revision,
  with explicit approval and hash verification (D144, D169). Implemented for
  those three files (#242); there is no user interface for approving it.
- **Distribution:** not decided. The project does not bundle or host these
  files. Required notices and accepted residual risk must be recorded under the
  [per-artifact licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision);
  no residual risk has been accepted by this record.

## Runtime

The maintainer confirmed on 2026-12-28 that the runtime for this provisional
adoption is **plain ONNX Runtime 1.32.0 with the CPU execution provider, reusing
the fixed prompt prefix**. It was also the
[research's](context-model-evaluation-results.md) conditional starting point.

- `onnxruntime` 1.32.0 is the version already locked in
  [`uv.lock`](../uv.lock) (the project allows `>=1.23,<2`). The locked Windows
  x64 CPython 3.14 wheel is `onnxruntime-1.32.0-cp314-cp314-win_amd64.whl`,
  SHA-256 `2b08ee990d00ab2ee129c5e039f7339963335a4d76f5bd22bfb4f896ae1cec0a`.
- The [licensing inventory](licensing-inventory.md) lists it as MIT. Its open
  runtime provenance and notice items remain open.
- The research did not keep wheel hashes. The binary hashes it recorded from a
  plain ONNX Runtime probe (run with Aion, not Phi-4-mini) match those
  [inventoried](speech-runtime-provenance-evidence-inventory.md) from the locked
  Windows wheel: `onnxruntime_pybind11_state.pyd`
  `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba` and
  `onnxruntime_providers_shared.dll`
  `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1`.
  No binary hashes were recorded for the Phi-4-mini runs themselves.
- The research environment also used Python 3.14.10, NumPy 2.5.5 and
  `tokenizers` 0.23.3. #242 added `tokenizers` 0.23.3, which brought in
  packages with MPL-2.0 code that the maintainer approved on 2026-12-29 for
  those packages only
  ([licensing inventory](licensing-inventory.md#context-judge-runtime-dependencies-242)).
  It was upgraded to 1.0.1 on 2026-12-29; the 1.0.1 wheel lists a further
  MPL-2.0 crate, `colored`, approved separately by the maintainer on
  2026-12-29 for that component in the 1.0.1 wheel only; this is not release
  clearance.
- **ONNX Runtime GenAI 0.20.0 is not adopted.** The research used it for some of
  the figures below.

## Which runtime each figure belongs to

All figures are from one Windows PC. GiB is what the research harness computes;
some research text labels the same values GB.

| Figure | Runtime and configuration |
| --- | --- |
| Synthetic accuracy, 67.7% micro / 69.7% macro on 434 TEST items | First scored on GenAI 0.20.0. A later plain ONNX Runtime 1.32.0 CPU arm gave identical logits and decisions on all 590 DEV and TEST items, and prefix reuse matched full-prompt results on plain ONNX Runtime CPU. |
| p95 1.24 s, peak working set 3.93 GiB, cold load 3.75 s | GenAI, CPU, full prompt (main performance table). |
| p95 1.680 s (route comparison) and 1.665 s (prefix experiment) | Plain ONNX Runtime, CPU, full prompt. |
| p95 0.258 s, peak working set 3.85 GiB | Plain ONNX Runtime, CPU, prefix reuse; p95 is the mean of three repeats. |
| Real-dialogue spot check, 81.7% | Plain ONNX Runtime with the WebGPU plugin **on a GPU**, full prompt (the research's `phi4mini-gpu` arm). The research records `onnxruntime` 1.32.0 and `onnxruntime-ep-webgpu` 0.6.0 for the GPU experiment that defines that arm. The plugin is not adopted, and the figure was not measured on the adopted CPU configuration. |

The accuracy figures used prompt `issue-93-v3` from the
[protocol](context-model-evaluation.md), a comparison of the Yes and No logits
for the first answer token, and decision threshold 0.15, selected on 156 DEV
items. The prompt format was written by hand and was not mechanically compared
with the model's chat template. No low-confidence limit has been chosen. The
application's judge input and [marked phrases](architecture/decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108)
have not been run through this model.

## What the evidence does not show

Adoption is provisional and is **not qualification**.

- No model in the research met all protocol gates. Phi-4-mini's full-prompt CPU
  p95 exceeds 1 s on both routes, and offline model load is unverified. Prefix
  reuse, which brings latency under 1 s, was tried after the protocol was
  frozen.
- On synthetic TEST it was not significantly different from several
  alternatives. Its accuracy on exclamation uses was 39.3%, and it got both
  occurrences right in 2 of 30 paired examples.
- **Censoring every match did better on the only real data.** On one novel's
  transcript with one labeller, reweighted accuracy was 87.1% (95% interval
  76.6–93.4%) for censoring every match and 81.7% (70.3–89.4%) for Phi-4-mini.
  The intervals overlap. Phi-4-mini kept 13.9% (7.0–25.7%) of the words the
  labeller would censor, which censoring every match cannot do, and censored
  48.7% (22.5–75.5%) of the words the labeller would keep, estimated from only
  27 such labels. This evidence does not show that the model improves on
  censoring every match; the judge's role is open in
  [#109](https://github.com/heaje/muteinous/issues/109).
- Memory use with speech recognition and alignment loaded was **unmeasured**
  when this decision was made; on 2026-12-29 (#110) it was measured in a Windows
  sizing simulation (see the [measurement and recommendation](context-judge-memory.md)).
  Memory pressure on a physical 8 GB PC is still unmeasured. The research named
  Aion 2.3B as a lighter alternative (peak working set 2.43 GiB); it is not
  adopted.
- No Linux or macOS measurement exists. The synthetic corpus is author-drafted
  and its label review agreement was below 80%.

No new measurement was run for this decision
([D175](architecture/decisions-filtering.md#d175--qualify-contextual-inference-and-retain-valid-uncertainty)).

## Runtime qualification (#242)

Run on 2026-12-29 with [`scripts/qualify_context_judge.py`](../scripts/qualify_context_judge.py) on one Windows 11 PC: AMD Ryzen 9 9900X (12 cores, 24 logical processors), about 32 GiB RAM, CPython 3.14.11, ONNX Runtime 1.32.0 with the CPU execution provider, `tokenizers` 0.23.3 and NumPy 2.5.5.

The three files were downloaded through `ModelStore` with approval and verified against the pinned SHA-256 digests. The measured runs then verified and loaded the installed files with Python socket connections blocked. That does not block native code, and no network capture was made.

Inputs were the 590 DEV and TEST items of the [research corpus](../tests/fixtures/context_eval/corpus.jsonl) other than the four few-shot examples, each with its full text, no speaker and no neighbouring dialogue.

| Check | Result |
| --- | --- |
| Prompt text identical to the research harness's | 590 of 590 |
| Prefix plus suffix token IDs equal to encoding the whole prompt | 590 of 590 |
| Prefix reuse against the full prompt | All 590: largest probability difference 0.0, no changed decision |
| Two more runs of the first 20 items | No difference |
| Accuracy at 0.15, TEST (434 items) | 67.7% micro, 69.7% macro by category |
| Accuracy at 0.15, DEV (156 items; the threshold was selected on DEV) | 68.6% micro, 69.7% macro by category |

Timing and memory were taken while other processes were using the machine, so they are not clean benchmarks. The model files were probably already in the operating system's file cache.

| Measure | Prefix reuse only | With the full-prompt comparison |
| --- | --- | --- |
| Total processor load | 42% before, 18% after | 73–100% during, sampled every 20 s (includes this run) |
| Judgment with prefix reuse, p50 / p95 / max | 0.197 / 0.229 / 0.331 s | 0.196 / 0.312 / 0.965 s |
| Judgment with the full prompt, p50 / p95 / max | not run | 1.33 / 2.08 / 3.37 s |
| Integrity verification of the installed files | 2.8 s | 3.0 s |
| Load and prefix run, after verification | 4.8 s | 4.8 s |
| Peak working set after load | 3.74 GiB | 3.74 GiB |
| Peak working set of the whole run | 3.87 GiB | 4.18 GiB |

Limits: one PC and Windows only; the real model was not run on Linux or macOS (CI uses controlled inference); loading from a cold disk and on a machine with less memory was not measured; this run did not measure memory together with speech recognition and alignment (#110); the corpus is synthetic and author-drafted, so matching the research figures shows the adapter reproduces the research configuration, not that its decisions are good enough; speaker and neighbouring dialogue were not exercised. Dated note (2026-12-29, #110): the later Windows sizing simulation and the maintainer's lifecycle decision are recorded in the [memory evidence](context-judge-memory.md); a physical 8 GB PC remains unmeasured.

## Tokenizer upgrade to 1.0.1

On 2026-12-29, tokenizers 0.23.3 and 1.0.1 (using `compile()`) were compared on
Windows x64 CPython 3.14.11 against the pinned Phi-4-mini `tokenizer.json`
(SHA-256 `382cc235b56c725945e149cc25f191da667c836655efd0857b004320e90e91ea`,
verified), with `add_special_tokens=False`. Across 2,265,657 synthetic inputs
(Yes/No answers, few-shot prefix, 704 judge suffixes plus their 704 full
prompts from the 590+4 research corpus items, edge cases and one long input;
contractions/apostrophes,
non-English and unusual characters, added-token strings, long text, random
strings, and every Unicode scalar value), there were 0 differences in token
IDs (18,626,491 tokens), 0 differences decoding them, and 0 differences
decoding each single token ID. `Yes`=13022, `No`=3160 and the prefix was 322
tokens in both. The model was not loaded or run; this comparison was Windows-only.

## Changing or adding a model

The maintainer requires that models be easy to swap, or for more than one to be
supported. The [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-28-provisionally-adopt-phi-4-mini-as-the-context-judge-model-241)
states the requirement for #242. The core filtering code today:

- works through the `JudgeProvider` and `ContextJudge` interfaces in
  [`judgment.py`](../src/muteinous/core/filtering/judgment.py) and names no
  model;
- identifies a judge with `JudgeIdentity`: model ID, model revision, prompt ID,
  prompt version, answer rule, decision threshold and low-confidence limit;
- stores all of those fields in each saved filtering result's signature
  ([`results.py`](../src/muteinous/core/filtering/results.py)), and reuses a
  saved decision only when the signature, content, source fingerprints and
  judge input all match, so a changed identity judges contextual words again.

Limits of the current code:

- The signature holds no file hashes, runtime version or adapter code version. A
  change to those that can change decisions is not detected unless one of the
  identity fields also changes.
- A [contextual override](contextual-overrides.md) keeps the original decision
  and confidence, and records the judge identity of the decision it overrides.
- The context length bounds and sentence splitting are shared by all models.
