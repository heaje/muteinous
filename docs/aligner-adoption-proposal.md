# NeMo INT8 aligner adoption plan

> **2026-12-08:** [CPU-only decision](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes the Vulkan/Whisper preservation (120-D09) and GPU-specific qualification provisions of 120-D10. Recognition, alignment and context judgment are CPU-only. The [audio limit and per-core worker default amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default) supersedes the worker/thread default formula in 120-D12/D13; the RAM-derived cap and overrides are unchanged.

## Status

Original plan accepted 2026-12-06; research #116 complete. The 2026-12-07 maintainer interview (120-D01–D16) supersedes conflicting original directions. **As of 2026-12-17, research and verification first (D16 B): no production adapter implementation, model admission, activation or baseline removal is authorized.** Revisit with #104, major suitability and artifact-specific licensing evidence and explicit implementation go-ahead; live status is tracked in [#120](https://github.com/heaje/muteinous/issues/120). The canonical [interview amendment](architecture/decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) and [per-artifact maintainer licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision) record the decisions; the [original plan](https://github.com/heaje/muteinous/blob/2587e35841236bf964a2a7004830421cefb98c82/docs/aligner-adoption-proposal.md) and [evaluation](aligner-replacement-evaluation.md) preserve historical evidence. Tracking/documentation changes are approved, not merge or execution permission beyond specifically granted acquisition.

## Decisions recorded

| Interview ID | Accepted direction |
| --- | --- |
| 120-D01 A | Model-derived word timing separate from edit spans; no arbitrary end correction. |
| 120-D02 A+ | Strict D68 rejection, mandatory boundary geometry investigation; qualify genuine coordinate mapping separately if needed. |
| 120-D03 C | Complete #104 before adoption; prior listening/marks insufficient. |
| 120-D04 B | Bounded neighboring-word-aware censorship with configurable margins. |
| 120-D05 B + C investigation | Qualify fixed additional expansion cap, investigate adaptive cap with absolute ceiling. |
| 120-D06 custom | No need for unrelated work to wait for NeMo; investigate suitability. #99 and full censorship research are not blanket adoption prerequisites; adverse findings matter. |
| 120-D07 A | Exact pinned artifacts for development/qualification only, with verification. |
| 120-D08 B+ | Direct upstream acquisition and local attribution; no default hosting/bundling. The maintainer makes and records the exact-artifact admission/distribution decision under the [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision); no separate legal reviewer is required. |
| 120-D09 A+ | Historical direction superseded by the 2026-12-08 CPU-only amendment; no Vulkan, Whisper or WebGPU path is required. |
| 120-D10 A | GPU-vendor qualification is superseded; retain replacement-specific CPU qualification and provider safeguards. |
| 120-D11 A | Overlapping acoustic inference windows and reconciled frame evidence; bound inference and alignment memory. |
| 120-D12 A | Shared concurrent instance, deterministic contract results and local invocation state. |
| 120-D13 A | Preserve the worker cap and overrides and measure assumptions; the default formula is superseded by the [audio limit and per-core worker default amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default). |
| 120-D14 A + mandatory follow-up | Existing locked runtime. The 2026-12-10 UTC closure of [#125](https://github.com/heaje/muteinous/issues/125#issuecomment-7572291117) keeps published sherpa-onnx for Parakeet and separate published onnxruntime for alignment; no custom build, replacement adapter or alternate export for consolidation now. This settles architecture choice, not runtime admission or the restrictions retained from closed #105; see #160 and #140. |
| 120-D15 C | Retire wav2vec2 on successful NeMo adoption, not a permanent production fallback. |
| 120-D16 B | Research and verification first, separate later implementation approval; documentation and issue tracking approved. |

Unchanged: English-only alignment; no audiobook PoC adoption, MFA, baseline re-export, upstream contact, GPU aligner or new runtime dependency. INT8 default candidate, FP32 documented alternative; no automatic substitution. #82 preparation identity v2 already active, replacement causes a further speech-signature invalidation (accepted); coordinate baseline FP32 metadata disposition without intermediate invalidation. D145 explicit reassessment, source/scan validity and historical identities preserved.

## Proposal

Candidate: BranchKit NeMo Conformer-CTC Small English INT8, revision `4b77ce39fd7da7f1c6ea3418f97c20a4306b2145`, declared CC-BY-4.0 (not legal clearance). [Exact artifact identities and provenance](aligner-replacement-evaluation.md#3-candidates-and-provenance) govern; INT8 `model.int8.onnx` 27,419,471 B, `tokens.txt` 11,611 B, `bpe.vocab` 26,947 B; optional `bpe.model` only if needed; FP32 `model.onnx` 60,136,330 B for comparative qualification if needed. Necessary license/notice files included in qualification acquisition scope. Reuse authorized verified local copies; independently verify expected hashes and provenance before relying on new copies. No product registration or acquisition authorization.

Evidence: synthetic and real clip speed/size advantage; 842 recognized real voice words timed by both aligners, not accuracy proof. Raw NeMo end timings worse than baseline in limited hand marks; bare spans unsuitable for muting. Confirmation listening on unheard lines under a 150 ms head start yielded only 3/30 clean cuts per aligner. The 104 ms extension and unbounded next-word rule are research comparators, not approved policies. See evaluation sections 5G–I. Current research cap 30 seconds; duration/memory series exploratory and not reproducible from retained harness. Shared-instance timing equivalence on 40 clips is encouraging, not a production concurrency guarantee. No new native measurements or legal clearance from this interview.

## Work packages after explicit go-ahead

**Do not begin production implementation under D16 B.** Research-first evidence and implementation authorization precede engineering packages; preparatory research protocols and licensing inventory are not admission. Use controlled fixtures, existing governance, independent review and required checks.

| Work | Scope and acceptance |
| --- | --- |
| W1 Artifact and store | Inactive verified manifest/store design; exact approved revision/file set and independently verified expected hashes, staged publication, corrupt/missing refusal, offline reuse, artifact-associated license/attribution. No active registration/end-user acquisition until approval. |
| W2 Production aligner | Strict D68 validation, no unconditional clamp; independently investigate frame geometry and legitimate mapping. Preserve ordered word occurrences, paired absent times when legitimately unavailable; distinguish invalid output. CPU-only construction/refusal and disable ORT fallback. Overlapping acoustic inference with deterministic frame reconciliation and bounded feature/emission/search/backtracking memory; qualify overlap/context/normalization and segment coordinates, otherwise long clips unaligned. Shared session, local per-call state; preserve #82 queue, worker cap and overrides and cancellation; the default formula is superseded by the [audio limit and per-core worker default amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default). |
| W3 Identity and migration | D46 actual revision/precision/tokenizer/feature/window/timing policy; coordinate baseline FP32 label disposition with switch and retirement, no intermediate invalidation or rewrite of historic signatures. Preserve source/scan validity, no automatic reanalysis or application; test exact signature matching. |
| W4 Licensing and notices | Establish available original/conversion/training-data license facts and exact runtime obligations; record required notices and attribution in the local cache, repository inventory, actual distribution artifacts and eventual accessible UI. The maintainer decides admission/distribution per exact artifact and records accepted residual risk; no separate legal reviewer is required. No bundled or project-hosted weights by default. |
| W5 Qualification | Complete #104 including human-reference timing/transcripts, overlap, silence/vocal effort, unsupported languages, coverage, memory/speed. Qualify boundary geometry and windows, deterministic sequential/concurrent results across supported worker/thread counts, full pipeline memory and overrides, CPU-only execution and execution-provider refusal/fallback safeguards on applicable supported OSes. No GPU recognition path or GPU-vendor qualification is required. Reuse applicable exact-version evidence; mocks not native proof. |
| W6 Activation and retirement | Separately approve product admission, acquisition and activation. Test failed-update handling, reversible development changes, exact signature validity and no silent fallback. Retire wav2vec2 active registration/dedicated adapter on successful adoption; retain historic evidence and permitted research copies only as needed. No permanent production fallback; separately qualify/approve NeMo FP32 before use. Review baseline-specific U1–U4 disposition in #120; do not close unrelated obligations. |

## Decisions and remaining questions

Implementation go-ahead remains blocked. D16 B requires research/verification first: complete #104, major suitability evidence, reviewed readiness and explicit go-ahead. The exact window/overlap algorithm, frame geometry, limits, acceptance thresholds, censorship caps, notices and applicable CPU runtime acquisition details remain open evidence/design items. Product admission, end-user acquisition, activation and distribution remain separate gates, with per-artifact licensing decisions by the maintainer under the [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). #105's later maintainer-authorized U8 import and CPU-session tests are recorded in the [evidence record](speech-runtime-provenance-evidence.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10); the frozen-layout check was deferred to build work and is not covered by the recorded authorization; a future check requires separate maintainer authorization. Parakeet/sherpa recognizer execution remains outside the recorded authorization.

## Dependencies and coordination

| Tracking | Work and dependency |
| --- | --- |
| [#104](https://github.com/heaje/muteinous/issues/104) | Mandatory completion before adoption; use authorized held-out human references, preparation v2, predeclared criteria; prior limited marks/listening insufficient. [PR #136](https://github.com/heaje/muteinous/pull/136) merged the [protocol](speech-qualification-protocol.md) and offline tooling; the human annotation/judging interface was accepted in PR #166, and #162 closed 2026-12-18 ([closure](https://github.com/heaje/muteinous/issues/162#issuecomment-7831163369)). NeMo runner support must be verified and criteria frozen before held-out output inspection. The maintainer confirmed listening-based cut usability for #104 on 2026-12-11; [reviewer confirmation for #120](https://github.com/heaje/muteinous/issues/120#issuecomment-7625978571) remains outstanding. Cut usability is not human-reference millisecond accuracy; no held-out qualification. |
| [#124](https://github.com/heaje/muteinous/issues/124) | Required censorship research, coordinate #99/#108/#104. Independent; material adverse findings inform adoption. |
| [#125](https://github.com/heaje/muteinous/issues/125#issuecomment-7572291117) | Closed completed 2026-12-10 UTC: retain both published CPU runtimes; no consolidation prerequisite remains. This is an architecture choice, not admission or clearance. The applicable provenance/notices/authenticity obligations from closed #105 remain open in #160/#140; its limited import and CPU-session U8 tests are recorded in the [evidence record](speech-runtime-provenance-evidence.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10), while frozen-layout and Parakeet/sherpa recognizer execution remain unauthorized. #110 combined footprint and #97 judge integration remain separate. #104 independently remains mandatory before #120 adoption. |
| [#78](https://github.com/heaje/muteinous/issues/78) | Historical GPU research; superseded by the CPU-only amendment and PR #129. No acquisition, integration or qualification obligation remains for Whisper or Vulkan. |
| [#105](https://github.com/heaje/muteinous/issues/105) (closed evidence task), [#160](https://github.com/heaje/muteinous/issues/160), [#140](https://github.com/heaje/muteinous/issues/140), [#161](https://github.com/heaje/muteinous/issues/161) | [#120](https://github.com/heaje/muteinous/issues/120) owns U1–U4 and replacement-specific admission; [#160](https://github.com/heaje/muteinous/issues/160) owns retained CPU runtime/recognizer provenance; [#140](https://github.com/heaje/muteinous/issues/140) owns exact frozen-bundle, notices and packaging checks; [#161](https://github.com/heaje/muteinous/issues/161) owns deferred native Linux/macOS CPU and applicable platform-artifact review. The maintainer makes the per-artifact admission/distribution decision; technical, notice, provenance and authenticity obligations remain open as applicable. Production restrictions remain; no waiver from closure. |
| [#82](https://github.com/heaje/muteinous/issues/82) / [#123](https://github.com/heaje/muteinous/issues/123) | Preserve worker policy and serial queue; baseline hardware measurements not replacement qualification. |
| [#97](https://github.com/heaje/muteinous/issues/97) / [#110](https://github.com/heaje/muteinous/issues/110) | Judge/runtime choice and combined memory evidence; not blanket #120 prerequisites unless directly applicable. |
| [#99](https://github.com/heaje/muteinous/issues/99) / [#108](https://github.com/heaje/muteinous/issues/108) | Downstream edits and phrase-level evidence; no fabricated word intervals or edit authority. |

## Risks

Natural speech timing/coverage and censorship quality remain unqualified; window context and final-frame mapping can change timing. Concurrent maximum-window memory and native provider safety not proven. Legal/provenance and native binary obligations remain open. GPU recognition was evaluated and rejected; it is not a qualification gate. Upstream availability risk accepted in preference to hosting; unavailable approved artifacts cause a setup blocker, not silent substitution. Earlier studies exercised the current two-runtime configuration; they do not establish execution or transcript equivalence for the alternative plain-ORT Parakeet graph, or admission.

## Muting-rule follow-up (outside #116)

[#124](https://github.com/heaje/muteinous/issues/124) tracks bounded neighboring-word-aware design, fixed cap and adaptive investigation, head start/quiet-gap research, held-out single/phrase target listening and damage/coverage metrics. No numerical defaults adopted; preserve D34–D39, D68–D71, D177–D179, no skipping unaligned neighbors or shortening required target spans. #99 implementation remains separately authorized.

## Not authorized by this proposal

Production adapter implementation now; new unapproved artifacts, executable builds or dependencies; unrestricted native execution or private data access; production registration/admission, end-user acquisition, activation, distribution, hosting, merge, baseline re-export, upstream inquiry, multilingual alignment, audiobook support, automatic fallback, arbitrary model-selection UI or muting implementation. Baseline retirement design is approved at successful adoption, not execution now. No research or test results are claimed by the documentation changes.

## Approval checklist

- [x] Maintainer interview design and research-first direction; documentation and tracking authorized.
- [x] Exact development acquisition scope for NeMo, conditional on verification and permitted use. Historical Whisper acquisition scope was superseded by the CPU-only amendment.
- [ ] Reviewed research readiness, #104 completion and major suitability evidence; explicit implementation approval.
- [ ] Exact artifact expected-hash/provenance verification, applicable runtime/binary evidence and maintainer's recorded per-artifact admission/distribution decision. This does not waive license-imposed notices or other duties.
- [ ] All W1–W6 engineering/qualification evidence for the CPU-only pipeline, strict timing/windowing/concurrency/memory gates and independent review.
- [ ] Product admission, end-user acquisition and activation approval; separately approved merge.
- [ ] Successful activation, coordinated signature/metadata disposition and baseline retirement; reconcile decision coverage from accepted evidence.
