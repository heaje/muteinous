# Aligner replacement research - Issue #116

> **2026-12-08:** The CPU-only decision supersedes the GPU recognizer, Whisper and Vulkan requirements below; they are historical ([Amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)).

> **Later decision (2026-12-07):** This is the retained #116 research evidence. The completed maintainer interview supersedes conflicting plan/status statements; see the [current adoption plan](aligner-adoption-proposal.md) and [canonical amendment](architecture/decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120). Research/verification first, no implementation or admission; #104 required, strict boundary policy and retirement on successful adoption approved as design. No new evidence is claimed here.

> **Navigation:** Current status, recommendations and unresolved gates remain here. Detailed methods, measurements, provenance and historical records are preserved in linked pages. Original headings are retained for compatibility; the linked sections contain the full evidence, not new approvals.

## 1. Status and scope

Research only: no candidate is admitted or adopted, and the existing wav2vec2
backend remains the production default. This comparison does not authorize
model hosting, redistribution, upstream contact, a signature or manifest
change, or any other adoption. A separate maintainer approval is required for
adoption and each of those decisions. Merge and Issue closure are
maintainer-owned. See [Issue #116](https://github.com/heaje/muteinous/issues/116)
and the [licensing policy](licensing.md).

Downloads of the research artifacts (candidate model files, the NVIDIA
original used for provenance, and the MFA archive) were performed under the
maintainer's research authorization 116-D01 A
([comment](https://github.com/heaje/muteinous/issues/116#issuecomment-7451006829)),
for research only and outside the repository; no production adoption was
authorized. ASR-D05 and D183 make clear that these research downloads do not
authorize production adoption.

The existing internal [Aligner protocol](../src/muteinous/core/speech/stages.py)
allows alternate backends; recognizer selection remains independent. The
research adapters are not production registrations or user-facing model
choices. The baseline artifact's manifest precision-label discrepancy is
unchanged. This change (PR #117) adds research-only adapter modules, an
explicit-backend composition seam in `pipeline.py` whose default is the
unchanged wav2vec2 backend, a harness and this report. It changes no production
default, model manifest, dependency, plan format or signature.

## 2. Summary and recommendation

The maintainer accepted the separate adoption proposal as the plan on
2026-12-06, but no implementation work starts until a separate explicit
go-ahead. The planned default is BranchKit's NeMo Conformer-CTC small INT8
conversion at revision `4b77ce39fd7da7f1c6ea3418f97c20a4306b2145`, with FP32 as
the documented fallback. Adoption and artifact acquisition/distribution are
not authorized by acceptance of the plan.
Research under #116 is complete. NeMo INT8 remains a candidate for its more
documented license chain, speed, and size: synthetic tests timed every word,
and INT8 was about 6x faster on the synthetic corpus (baseline vs NeMo RTF
0.0275 vs 0.0046) and about 5.5x faster on real voice clips (0.0287 vs 0.0052).
It used about one-quarter of the baseline peak working set (158.2 vs 621.3 MiB)
and had a roughly 14x smaller model file. FP32 was about 5.6x faster and used
about 30% of the baseline peak working set. Both use the already locked ONNX
Runtime.
On 150 locally processed real English voice clips, NeMo FP32 and INT8 timed
all 842 recognized words with no failed clips; their median onset difference
from baseline was 20 ms and median end difference was 60 ms. These are
backend-agreement figures, not accuracy measurements.
The initial blind listening check found the current aligner clearly better
than raw NeMo, while a 104 ms end extension helped NeMo but did not close the
gap (section 5G). A later blind check on unheard lines found poor clean-cut
results for both aligners under a rule with a 150 ms head start (section 5I);
neither result establishes equal timing accuracy.
Attribution duties appear concrete: identify NVIDIA's original model, state
that the conversion/quantization modified it, and carry the CC BY 4.0 license
link/text as applicable. The maintainer records the per-artifact decision and
applicable notices under the [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision).

The hand-marked sample in section 5H found NeMo INT8 raw ends much earlier than
the baseline's on these acted voice lines; this difference was larger than in
the synthetic isolated-word results. One possible explanation is that acted
lines hold words longer, but that is a hypothesis. Raw aligner spans from
either model are unsuitable for muting on their own. On unheard lines, the
150 ms head start clipped the preceding word almost every time, while only
three of 30 cuts per aligner removed the target cleanly. The results are
consistent with ending at the next word start for removing the target; it also
removed a median 250-290 ms beyond the aligner's own span, and adopting it
needs separate design approval.
Choosing a better head start is muting-feature follow-up outside #116. The
similar outcomes do not establish equal timing accuracy; the rule was chosen
from earlier data, and the listener, source, and sample are limited. The
current research cap is 30 seconds because of full-attention memory growth.
Project-owned feature extraction and tokenizer code need maintenance.
Whisper-path results, GPU recognizer evidence and training-data licensing
assessment are unavailable. Like the
baseline, CTC alignment alone assigns timings to supplied words on non-speech.

Do not select MFA as the primary replacement: it misses invented names,
exhibits unexplained call-history-dependent timing, is not equivalent on
shared-instance tests, and has unresolved archive/word-list/test-audio
provenance and notices. Its strong precision for words it can time and its
refusal on non-speech could motivate a hybrid investigation, but a hybrid is
only a design idea and was not evaluated.

The baseline remains in production pending a separate decision. Its converted
artifact has an unresolved license/conversion-provenance gap (#105). A local
re-export of the Apache-2.0 original could address the conversion gap, but the
maintainer decided on 2026-12-06 that it is not authorized; hosting a converted
model is not authorized. The recorded [2026-12-05 U1
decision](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions)
allows no hosted or self-converted model for now.

## 3. Candidates and provenance

[Read the full retained section](aligner-replacement-evaluation-method-provenance.md#3-candidates-and-provenance).

## 4. Method

[Read the full retained section](aligner-replacement-evaluation-method-provenance.md#4-method).

## 5. Results

[Read the full retained section](aligner-replacement-evaluation-measurements.md#5-results).

### F. Local real audio (aggregates published with maintainer approval, 2026-12-06)

[Read the full retained section](aligner-replacement-evaluation-measurements.md#f-local-real-audio-aggregates-published-with-maintainer-approval-2026-12-06).

### G. Maintainer listening check (2026-12-06)

[Read the full retained section](aligner-replacement-evaluation-measurements.md#g-maintainer-listening-check-2026-12-06).

### H. Hand-marked boundaries and cutting rules (2026-12-06)

[Read the full retained section](aligner-replacement-evaluation-measurements.md#h-hand-marked-boundaries-and-cutting-rules-2026-12-06).

### I. Confirmation listening on unheard lines (2026-12-07)

[Read the full retained section](aligner-replacement-evaluation-measurements.md#i-confirmation-listening-on-unheard-lines-2026-12-07).

## 6. Findings against Issue #116 questions

- **Artifact and license:** Exact files/hashes, declared licenses and gaps are
  in section 3. NeMo's conversion chain, hashes and attribution requirements
  are more concrete than baseline's undeclared converted artifact. MFA's
  package has unresolved bundled-content provenance/notices. Neither research
  evidence nor a declared license is legal clearance. Under the
  [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision),
  the maintainer decides admission/distribution per exact artifact and records
  license facts, notices and accepted residual risk; provenance, authenticity
  and expected-hash verification remain required.
- **Admission checks:** Synthetic known-transcript scoring favors NeMo coverage
  and speed over baseline, while the baseline has less early end bias in that
  isolated-word test. Hand-marked acted lines in section 5H show a larger
  NeMo-to-baseline difference in early ends (299 ms vs 138 ms median). The
  reason is unknown; acted lines holding words longer is a hypothesis. MFA is
  precise on covered words but misses invented names. Parakeet transcript
  scoring suggests alignment metrics persist on exactly matched recognized
  words, but does not assess all transcript errors. Section 5I records the
  confirmation listening totals; the test remains limited to one listener,
  one source, and 30 lines, and its rule was chosen from earlier data.
  Silence/vocal-effort controls show only MFA
  refuses the forced non-speech word list; this is not a complete speech-gate
  qualification. NeMo INT8 aligner CPU RTF was about 0.0046 on the synthetic
  corpus versus 0.0275 for the baseline (about 6x faster), and 0.0052 on real
  voice clips versus 0.0287 for the baseline (about 5.5x faster), with four
  threads. No full-scan aligner timing was measured. The #82 full-run figure is
  38,105.991 audio seconds (about 10.6 hours), not 8.4 hours, so no 8.4-hour
  scan-time estimate is stated here. The maintainer's 2026-12-06 reading is
  that the aligner's device-placement gate
  is satisfied by verified CPU-only placement on all vendors, making
  CPU/GPU agreement not applicable to the aligner, not waived. The production
  construction check must reject non-CPU placement with `PlacementError` on
  AMD, Intel, and NVIDIA machines (the vendor-specific wording is historical).
  The subsequent [CPU-only amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes the GPU recognizer and #78 vendor qualification; retain the CPU placement/refusal safeguard. Memory and speed are measurements
  in section 5, not cross-platform guarantees.
- **Invented names:** Both NeMo variants and baseline timed all synthetic
  invented names. MFA withheld all such timings because its lexicon maps
  unknown words to a generic phone. In the approved local real-audio
  aggregates, MFA timed 700/842 recognized words (0.831), leaving 142 untimed
  (28 out-of-lexicon on aligned clips and 114 on 20 failed clips); its
  `ClipAnalysisError` rate was 20/150 (13.3%). The whole-clip failure cause
  was not diagnosed. NeMo FP32 and INT8 each timed 842/842 words with no
  failures. These figures are not accuracy evidence.
- **Parakeet and Whisper / ASR-D01:** Parakeet-provided ordered words were
  measured (section 5). Whisper was not. Since alignment takes the supplied
  ordered word list independently of the recognizer, Whisper compatibility is
  an interface-level expectation, not demonstrated performance.
- **Runtime and #97/#110:** Baseline and NeMo use the project's locked ONNX
  Runtime CPU wheel; NeMo therefore does not add a runtime. MFA uses the
  sherpa-onnx bundled runtime and its native API exposes no provider/thread
  settings. The separate #93 context-model research recommends plain ORT; #97
  and #110 are dependent implementation/combined-footprint work. Thus MFA alone
  could remove the separate ONNX Runtime wheel for the aligner, but would not
  remove ONNX Runtime from the application if the #93 plain-ORT recommendation
  is adopted. The sherpa-onnx native code imports
  `onnxruntime.dll` by name; the sherpa-onnx-core wheel supplies a build with
  that name, but which DLL the loader binds in-process was not tested
  ([#105 U8](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions); dated note 2026-12-23: the Parakeet recognizer's binding was later observed in the [2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210); MFA was not tested).
  The U5 restriction applies to that sherpa-onnx-core build.
  The sherpa and ONNX Runtime Windows
  builds' provenance/notices and co-process loader behavior have separate
  unresolved gates in [#105 evidence](speech-runtime-provenance-evidence-artifact-details.md#the-two-onnx-runtime-builds).
- **#82 shared-instance design:** The observed baseline and NeMo equivalence
  supports further testing of a serial shared queue with bounded
  operation-local parallelism; it is not a concurrency guarantee. Bounded
  in-job workers were implemented in PR #119 for the current wav2vec2 aligner.
  A replacement aligner's shared-instance behavior and memory per worker,
  including the worker cap's memory assumptions, still need qualification.
  MFA's order-dependent results make it unsafe to assume a shared instance is
  equivalent. NeMo INT8 has the lowest per-run memory; NeMo FP32 and MFA are
  similar in steady RSS (157.7 vs 151.0 MiB), and all are well below the
  baseline.
- **D46 and precision label:** Any replacement changes aligner identity and
   therefore the stored-results signature under [D46](architecture/decisions.md).
   The maintainer's recorded 2026-12-06 decision was to correct the existing
   manifest's `int8` label for the FP32 baseline file together with the
   replacement signature change, so those two changes cause one invalidation.
   Its coordination with #82 `PREPARATION_IDENTITY` was superseded by the
   [later amendment](architecture/decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation):
   preparation version 2 shipped in PR #119, and the maintainer accepts that a
   replacement invalidates results again. Both replacement-related changes
   remain for a separately approved adoption step; this research changes
   neither.

## 7. Limitations and open gates

The following paragraphs retain the original study limitations and December 6–7 planning record as **historical evidence**, not a current action list. The current gates are listed below and in the [adoption proposal](aligner-adoption-proposal.md). In particular, the GPU/Whisper/vendor requirements, discretionary end clamp, automatic FP32 fallback and potential waiver of #104 do not apply under the recorded maintainer amendments.

Hand-marked boundaries and confirmation listening are available for 30
selected targets each, but both checks used one listener and the cutting rule
was selected using earlier data. The confirmation test found damage to the
preceding word on 51 of 58 rated versions with a 150 ms head start. Its
no-maximum run-on result does not qualify long pauses. The earlier blind
comparison omitted D34 margins. Neighbor-word damage after other margins is
unmeasured. Whisper path not measured; GPU recognizer vendor
qualification is not complete; no non-English qualification; long-clip
behavior not qualified beyond research caps; concurrency tested only on the
stated local workload; other platforms and hardware untested. The CPU-only
aligner placement gate is satisfied by the maintainer's 2026-12-06 reading,
not a waiver; the production construction check must reject non-CPU placement
with `PlacementError` on AMD, Intel, and NVIDIA machines. No full-scan aligner
timing was measured. MFA history dependence is unexplained. Training-data
license facts, attribution and required notices remain open for the
maintainer's per-artifact decision under the
[2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). NeMo end
time policy, long-clip handling, production placement-test coverage,
recognizer vendor qualification under #78, other-OS qualification, and
whether the hand marks and listening satisfy human-reference qualification
under #104 remains open for the maintainer. Other adoption gates remain.

Maintainer decisions recorded on 2026-12-06 and 2026-12-07 are detailed in the
[adoption proposal](aligner-adoption-proposal.md#decisions-recorded): the plan
is accepted, INT8 is the default with FP32 fallback, long audio uses qualified
overlapping windows or remains unaligned, a versioned end-time correction
(under review, see the adoption proposal) and
human-reference validation are required before switching, the aligner is
CPU-only with CPU/GPU agreement not applicable under the maintainer's reading
(not a waiver), GPU recognizer support is required across AMD, Intel, and
NVIDIA with vendor qualification under #78, the Whisper gate remains required,
the baseline precision label is corrected with the signature change, causing
one invalidation from those two changes; the earlier coordination with
`PREPARATION_IDENTITY` was superseded by the later amendment after preparation
version 2 shipped in PR #119, and the maintainer accepts a further invalidation
when a replacement is adopted. Local baseline re-export is not authorized, and
scope is English-only. Research is
complete for #116, and the muting-rule head start is follow-up outside that
scope. MFA is not pursued.

Historical proposed questions at the time of the study (superseded where answered or retired):

1. Decide whether to accept the adapter's end-time clamp as a documented
   boundary rule or replace it with D68-strict rejection.
2. Decide notice carriage (installer/UI attribution) and approve any product
   acquisition/distribution of artifacts. **Superseded 2026-12-17:** separate
   independent legal review is not required; see the
   [per-artifact maintainer licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision).
3. Give the explicit go-ahead to begin implementation and a separate go-ahead
   for acquisition of `whisper.cpp` and its 574 MB model.
4. Decide whether the hand marks and listening satisfy the required
   human-reference validation. Complete the Whisper-path check (GPU recognizer
   followed by CPU aligner); its tool/model acquisition go-ahead remains
   separate. Complete GPU recognizer vendor qualification under #78. Production
   aligner placement refusal on non-CPU placement must be tested on AMD, Intel,
   and NVIDIA machines. Only local data and aggregate summaries are permitted.
5. As a follow-up outside #116, decide the head-start value under D34, whether
   to test a quiet-gap start, whether to cap run-on length, and whether ending
   at the next word start becomes a muting design decision. Maintainer approval
   and a decision-log entry are required for that design decision.

### Remaining gates: [#120](https://github.com/heaje/muteinous/issues/120) closed not planned 2026-12-19; NeMo INT8 not adopted ([record](speech-boundary-research-2026-12.md))

- NeMo INT8 remains a candidate; wav2vec2 remains the production baseline. Strict D68 validation rejects out-of-range timing; arbitrary end-time clamping is not approved. FP32 is a separately qualified and approved alternative, not automatic fallback.
- Complete #104 under 120-D03 C. The [#104 gate failed](speech-boundary-research-2026-12.md); the aggregate-only 2026-12-19 development study did not tune on its held-out pool and is not qualification ([record](speech-boundary-research-2026-12.md)). [PR #136](https://github.com/heaje/muteinous/pull/136) merged the [protocol](speech-qualification-protocol.md) and offline tools; the human-task interface was accepted in [PR #166](https://github.com/heaje/muteinous/pull/166), and #162 closed 2026-12-18 after CI remediation in [PR #181](https://github.com/heaje/muteinous/pull/181) and maintainer acceptance of the independent-review coverage limit ([closure](https://github.com/heaje/muteinous/issues/162#issuecomment-7831163369)). This does not qualify speech. The maintainer confirmed listening cut usability in place of hand-placed boundaries for #104; it does not establish millisecond accuracy. #120 reviewer confirmation: see [#120](https://github.com/heaje/muteinous/issues/120) (closed not planned 2026-12-19; NeMo INT8 not adopted, see [record](speech-boundary-research-2026-12.md)). The single-annotator pilot remains provisional after the fade fix.
- Qualify overlapping windows, timing geometry, bounded memory, deterministic sequential/concurrent CPU execution, supported OS/hardware and CPU provider placement/refusal safeguards. No GPU path, vendor gate, Whisper, Vulkan or WebGPU acquisition/integration remains required.
- Complete applicable artifact provenance and notices and obtain separate research/verification readiness and explicit implementation authorization, then separate admission, acquisition and activation approval. The maintainer makes and records the per-artifact licensing decision under the [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision); separate independent legal review is not required. #125 completed without runtime consolidation; #110 remains separate.
- #124 owned bounded censorship-boundary research until it ended on 2026-12-22 ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124)), not a replacement for alignment accuracy or approval of a production edit policy. The 2026-12-19 development evidence favors provisional 80/80 margins over 70/10 in paired listening, identifies end-of-word residue as the remaining weakness, and does not support changing defaults or adopting a model. A later wav2vec2 80/140 ms listening result also left 80/80 as the best-tested setting, with neighbor damage in 50% of cuts. Coordinate #99/#108; see the [aggregate record](speech-boundary-research-2026-12.md).

## 8. Reproduction

[Read the full retained section](aligner-replacement-evaluation-method-provenance.md#8-reproduction).

## 9. Checkpoint

Research was done against base
`4d247dbc64e67be7e67d123160f6c40ddc539eb7`. On 2026-12-07, the branch was
rebased onto main at `f12aeae`, including [#118](https://github.com/heaje/muteinous/pull/118)
and [#119](https://github.com/heaje/muteinous/pull/119). Measurements were not
rerun after the rebase; they used audio preparation version 1, which PR #119
replaced with version 2. As the [2026-12-06 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation)
records, tested outputs were bit-identical at 48, 24 and 16 kHz (16 kHz
evidence is synthetic noise only); at 44.1 and 22.05 kHz the maximum observed
float32 difference was 1.49e-8. See [PR #117](https://github.com/heaje/muteinous/pull/117).
