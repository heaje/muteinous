# Draft proposal: NeMo INT8 aligner adoption

## Status

Draft for maintainer decision; explicit approval is required before any
implementation or adoption work. Nothing in this proposal changes code, the
model manifest, dependency set, or analysis signature. Research evidence is in
the [aligner replacement evaluation](aligner-replacement-evaluation.md).

## Proposal

If approved, replace the production aligner default with BranchKit's NeMo
Conformer-CTC small INT8 conversion, revision
`4b77ce39fd7da7f1c6ea3418f97c20a4306b2145`, declared CC-BY-4.0 (not legal
clearance). Keep the FP32 conversion as the documented fallback. This is a proposal, not approval to
download, host, distribute, or activate either artifact.

The evidence favors INT8 as the candidate: it timed every word in the
synthetic corpora, including invented names; onset error was comparable to the
baseline on an isolated-word synthetic corpus (not natural-speech timing
evidence under ASR-D02); it was about six times faster with roughly
one-quarter the baseline peak working set and a much smaller model file
([evaluation sections 2 and 5](aligner-replacement-evaluation.md#2-summary-and-recommendation),
[candidate provenance](aligner-replacement-evaluation.md#3-candidates-and-provenance)).
On the approved real-audio aggregates, it timed all 842 recognized voice words
without failed clips and had 20 ms median onset and 60 ms median end difference
from baseline. FP32 and INT8 agreed to shown precision
([section 5F](aligner-replacement-evaluation.md#f-local-real-audio-aggregates-published-with-maintainer-approval-2026-12-06)).
Backend agreement is not accuracy: no human-reference timing exists, and ends
differ under the models' CTC conventions. The evaluation also documents MFA's
real/synthetic coverage problems and the candidate's present 30-second
research cap.

## Work packages if approved

| Work | Scope and acceptance checks |
| --- | --- |
| **W1. Artifact and store** | Add a pinned manifest entry for the exact approved artifact set: `model.int8.onnx`, `tokens.txt`, and `bpe.vocab`; `bpe.model` is optional if the selected implementation needs it. Use the evaluated revision and independently verified expected hashes. Define the application model-store layout and stage/verify/publish behavior consistent with [D144-D145](architecture/decisions.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse). Include the complete required license and notice files plus attribution text. Acceptance: artifact inventory, revision, hashes, loading, missing/corrupt-file refusal, and offline reuse are tested; the bundle's notices and attribution are reviewed against the exact packaged set. No downloads or product hosting before explicit approval of that separate scope. |
| **W2. Production aligner** | Promote the research module to a production aligner with production naming and no research-only docstrings. Preserve tokenizer and feature-extraction policy versions in aligner identity. Resolve the long-clip policy: window clips over 30 seconds with overlap and validated boundary reconciliation, or refuse/fallback under a documented policy; no choice is made here. Resolve end-time policy: preserve the raw CTC end convention, subject to D68, or use documented calibration/extension. Reconcile the current adapter end-time clamp (`min(end, clip duration)`) with [D68](architecture/decisions.md#d68--validate-word-timings-and-speech-results-without-imposing-perfect-alignment) and [ASR-D01](architecture/decisions.md#approved-issue-54-implementation-decisions-2026-11-29): reject or leave unaligned out-of-bounds timings rather than silently clamp, or have the maintainer explicitly accept a documented boundary-quantization rule. Test ordered words, repeated tokens, unaligned words, errors, supported durations, and all consumers including [#108](https://github.com/heaje/muteinous/issues/108). |
| **W3. Identity, signature, migration** | Under [D46](architecture/decisions.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity), bind the aligner identity, model/revision, precision and material tokenizer/feature/end-time policy to the speech-analysis signature. Decide whether to correct the baseline manifest precision label (provenance evidence records this as a maintainer decision deferred to the aligner change). Coordinate with [#82](https://github.com/heaje/muteinous/issues/82)'s approved `PREPARATION_IDENTITY` activation so stored speech results are invalidated once, not repeatedly. Specify migration/regeneration behavior: preserve historical results as historical, do not treat them as valid for the new signature, and require explicit user-requested reanalysis under [D145](architecture/decisions.md#d145--require-explicit-approval-for-speech-model-updates-and-user-initiated-reassessment). Acceptance: signature and migration tests prove one-time invalidation, unchanged scan validity, and no automatic reanalysis or installation. |
| **W4. Licensing and notices** | Update the licensing inventory and actual distribution notices; obtain independent legal review of conversion provenance, training-data licensing, and the required CC-BY attribution/modification statement. Decide how attribution is carried in installers and UI before distribution. Acceptance: legal review and artifact-specific notices are complete before admission or redistribution. |
| **W5. Qualification gates** | Before changing the default, pass every admission gate in the [Nov 27 supporting-models amendment](architecture/decisions.md#amendment-2026-11-27-supporting-models-and-replaceability): synthetic corpora with per-clip scoring; word-list recall on real audio (kept local and never committed); silence and vocal-effort behavior; device-placement verification with CPU/GPU agreement; memory; and speed. Also complete human-reference timing on an approved sample under [#104](https://github.com/heaje/muteinous/issues/104), run both Parakeet and Whisper paths, qualify concurrency under #82's serial shared-queue/bounded-parallelism design, and test other supported OSes. Record failures, coverage, speed and resource use with documented methods. The GPU and Whisper paths cannot run in the current locked runtime/environment, so adoption remains blocked until a provider/environment exists or the maintainer records an explicit waiver. |
| **W6. Rollout and rollback** | Keep the baseline selectable internally until qualification passes. Define a reversible default switch, diagnostics, and recovery path. Remove the baseline model and close its [#105](https://github.com/heaje/muteinous/issues/105) obligations only after separate approval and legal review. Acceptance: rollback is tested and does not silently reinterpret cached timings; baseline removal has its own approved scope. |

## Decisions for the maintainer

| Decision | Recommendation |
| --- | --- |
| Long clips over 30 seconds | Prefer windowing with overlap and explicit validation/reconciliation; if boundary behavior cannot be qualified, refuse rather than silently truncating. |
| End-time policy | Initially preserve the raw CTC end convention, subject to D68, and document it. Decide whether measured consumer needs justify a separately versioned calibration/extension before adoption; separately resolve the current end-time clamp under W2. |
| INT8 or FP32 default | Prefer INT8 for footprint and speed; retain FP32 as documented fallback pending independent qualification. |
| Retain baseline as fallback | Retain it internally until candidate qualification and rollback pass; removal requires separate approval. |
| Block adoption on human-reference timing | Yes. Agreement and synthetic results do not establish real timing accuracy. |
| Waive or defer CPU/GPU agreement and Whisper-path gates | Do not waive. GPU/Whisper paths cannot run in the current locked runtime/environment; adoption stays blocked until a provider/environment exists or the maintainer records a waiver. |
| Notice carriage | Require full CC-BY attribution and modification notice in redistributed notices and an appropriate user-facing location; obtain legal review of installer/UI placement. |

## Dependencies and coordination

| Dependency | Coordination needed |
| --- | --- |
| [#82](https://github.com/heaje/muteinous/issues/82) | Coordinate the D46 signature change with `PREPARATION_IDENTITY` activation to invalidate stored speech results once; qualify shared-queue concurrency rather than assuming the local comparison establishes it. |
| [#97](https://github.com/heaje/muteinous/issues/97) | Check compatibility with the context-model/runtime work and avoid assuming that a candidate removes or changes the shared runtime footprint. |
| [#104](https://github.com/heaje/muteinous/issues/104) | Obtain authorized human-reference timing and complete speech qualification. |
| [#105](https://github.com/heaje/muteinous/issues/105) | Resolve the baseline artifact's provenance, precision-label correction, and runtime/binary obligations; do not infer that candidate adoption closes them. |
| [#108](https://github.com/heaje/muteinous/issues/108) | Validate end-time semantics against phrase-level censoring and downstream consumers. |
| [#110](https://github.com/heaje/muteinous/issues/110) | Reassess combined model/runtime footprint and interaction with other supporting models. |
| [D46](architecture/decisions.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity) | Include the actual aligner and materially result-affecting settings in analysis identity; test invalidation and reuse boundaries. |
| ASR-D01 | Keep a separate word aligner for both recognizer paths; preserve unaligned recognized words, do not fabricate intervals or apply arbitrary offsets, and include actual aligner identity/settings in analysis signatures. See [Approved Issue #54 implementation decisions](architecture/decisions.md#approved-issue-54-implementation-decisions-2026-11-29) and the [Nov 27 Admission criteria](architecture/decisions.md#amendment-2026-11-27-supporting-models-and-replaceability). |

## Risks

- The real-audio measurements compare backends without reference timings; none establishes accuracy or downstream censorship quality.
- End-time policy, long-clip handling and tokenizer/feature policy maintenance can alter stored results and consumer behavior.
- CPU results do not establish GPU placement/agreement or other-platform behavior.
- CC-BY-4.0 on the converted artifact does not resolve training-data licensing, complete attribution carriage, or legal suitability.
- Keeping the baseline selectable carries its existing #105 obligations until its separate resolution.

## Not authorized by this proposal

This draft authorizes no product downloads, model hosting or redistribution,
upstream contact, manifest/dependency/signature change, code implementation,
activation, merge, or baseline removal. Each requires explicit approval at the
appropriate scope. The decision-log amendment, including any new dated
amendment and decision-coverage ledger rows, is created only when the
maintainer approves adoption; the coordinator maintains those records at merge
time under the [decision-coverage update rules](architecture/decision-coverage.md#updating-this-tracker).

## Approval checklist

- [ ] Approve or reject the proposed INT8 default and FP32 fallback.
- [ ] Decide long-clip and end-time policies.
- [ ] Decide whether to correct the baseline manifest precision label alongside the aligner change.
- [ ] Decide whether baseline fallback remains and whether human-reference timing is a blocking gate.
- [ ] Approve separate artifact acquisition/distribution and notice-carriage scope.
- [ ] Approve W1-W6 implementation and qualification work only after the above decisions are recorded.
