# NeMo INT8 aligner adoption plan

## Status

Accepted as the plan on 2026-12-06. This acceptance is not an implementation
go-ahead: no implementation work starts until a separate explicit go-ahead.
The qualification and open approval gates below must be met before switching.
Nothing in this proposal changes code, the model manifest, dependency set, or
analysis signature. Research evidence is in the
[aligner replacement evaluation](aligner-replacement-evaluation.md).
New hand-marked boundary and cutting-rule totals changed the boundary
assessment (evaluation section 5H). NeMo INT8 remains a candidate, but its raw
word ends are not suitable for muting on their own. The confirmation listening
totals are recorded in section 5I. Research for #116 is complete and does not
authorize adoption.

## Decisions recorded

The maintainer recorded decisions 1-10 on 2026-12-06 and decisions 11-12 on
2026-12-07:

1. Accept this proposal as the plan, but do not start implementation until a
   separate explicit go-ahead.
2. Use INT8 as the default candidate and document FP32 as the fallback.
3. For long audio, use overlapping windows with boundary reconciliation. Build
   and test windowing before the application switches. If windowing cannot be
   qualified, leave long clips unaligned rather than guessing. The maintainer
   expects hours-long audiobooks and movie audio tracks later; segmenting those
   into speech segments is a separate pipeline design. The audiobook PoC
   remains on hold, and this decision authorizes no audiobook support.
4. Add a versioned, tested end-time correction before switching. It must
   satisfy D68 and ASR-D01: do not fabricate intervals. Calibrate it using
   human-reference validation and synthetic truth; include it in aligner
   identity under D46 and check consumers including [#108](https://github.com/heaje/muteinous/issues/108).

    Note: section 5G shows that the 104 ms end extension helped raw NeMo but
    did not close its gap with the current aligner. This suggests an end-only
    correction helped but was insufficient on its own, based on one listener
    and 30 lines; before/after margins under
    [D34](architecture/decisions.md#d34--user-configurable-beforeafter-censorship-safety-margins)
    may matter more. Decision 4 remains recorded and under review, to be
    settled with the muting follow-up; the listening evidence does not change
    D68 or ASR-D01. One possible censor-edit rule starts before the aligner's
    word start and ends at the next word's start. It changes edit spans, not
    stored word timings, and relates to D34/D35. The confirmation test found
    that a 150 ms head start clipped the preceding word almost every time.
    Choosing the head start, considering an untested quiet-gap start, and
    setting any maximum run-on length belong to muting follow-up, not #116.
    Running to the next word start as a design decision needs separate
    maintainer approval and a decision-log entry.
5. Require human-reference validation before switching. The maintainer has
   completed blind listening on real game audio using `listen.py` (evaluation
   section 5G) and `confirm.py` (section 5I), and hand-marking using a
   throwaway local page that is not committed (section 5H). The tools and audio
   are local-only; only aggregate summaries may be recorded. Whether these
   results meet the required human-reference validation is an open maintainer
   decision.
6. The Whisper-path gate is not waived; its qualification is required and
   needs the `whisper.cpp` tool and its 574 MB model. A separate go-ahead is
   required for that download.
7. Correct the baseline manifest precision label together with the replacement
   signature change, so those two changes cause one invalidation. Follow D46.
   This was the recorded 2026-12-06 decision; its coordination with [#82](https://github.com/heaje/muteinous/issues/82)'s
   `PREPARATION_IDENTITY` is superseded by the later [2026-12-06 amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation).
   Preparation version 2 shipped in PR #119; a replacement therefore invalidates
   results again, which the maintainer accepted.
8. A local re-export of the original wav2vec2 is not authorized; retain the
   #105 U1 stance.
9. The model and every evaluated candidate are English-only. Multilingual
   alignment is out of scope and requires separate model qualification; this
   makes no claim about specific other models.
10. The application must support AMD, Intel, and NVIDIA GPUs for the GPU
    recognizer path using Vulkan via `whisper.cpp`. The aligner is CPU-only on
    all vendors, verified at construction by the existing placement check
    raising `PlacementError`; it needs no GPU provider or second ONNX Runtime
    package. The maintainer reads the Nov 27 aligner device-placement gate as
    satisfied by verified CPU-only placement on all vendors, so aligner
    CPU/GPU agreement is not applicable. This is a reading, not a waiver.
    Production placement refusal remains an acceptance check, the Whisper-path
    check remains required, and recognizer vendor qualification stays with #78.
    A GPU/DirectML aligner route is not pursued. The claim that ONNX Runtime
     lacks a vendor-neutral GPU provider comparable to Vulkan, and that
     DirectML would use a different package, is a hypothesis, not measured.

11. Finish the #116 aligner research here. Tune the head start later as part of
    the muting feature, outside #116.
12. Record the 2026-12-07 confirmation listening totals in evaluation section
    5I. This records evidence; it does not approve adoption or establish equal
    timing accuracy.

Still open: whether to accept the adapter's end-time clamp to clip length as a
documented boundary rule or replace it with D68-strict rejection; notice
carriage (installer/UI attribution) and independent legal review; approval of
artifact acquisition/distribution for the product; the separate explicit
implementation go-ahead; the Whisper-path qualification; and the Whisper-tool/
model acquisition go-ahead. GPU waiver question is resolved by the maintainer's
reading above, not by a waiver. Recognizer-side vendor qualification remains
with [#78](https://github.com/heaje/muteinous/issues/78). Decision 4 remains
under review and is to be settled with the muting follow-up. The D34 default
margins remain open. Whether the hand marks and confirmation listening meet
the required human-reference validation is for the maintainer to decide.
Whisper-path qualification, legal review and notices, implementation
go-ahead, product artifact approval, and the end-time clamp disposition remain
open. MFA is not pursued.

## Proposal

When separately authorized and qualified, replace the production aligner
default with BranchKit's NeMo
Conformer-CTC small INT8 conversion, revision
`4b77ce39fd7da7f1c6ea3418f97c20a4306b2145`, declared CC-BY-4.0 (not legal
clearance). Keep the FP32 conversion as the documented fallback. This plan is
not approval to download, host, distribute, or activate either artifact.

The evidence favors INT8 as the candidate: it timed every word in the
synthetic corpora, including invented names; onset error was comparable to the
baseline on an isolated-word synthetic corpus (not natural-speech timing
evidence under ASR-D02); it was about 6x faster on the synthetic corpus
(baseline vs NeMo RTF 0.0275 vs 0.0046) and 5.5x faster on real voice clips
(0.0287 vs 0.0052), with roughly one-quarter the baseline peak working set and
a much smaller model file
([evaluation sections 2 and 5](aligner-replacement-evaluation.md#2-summary-and-recommendation),
[candidate provenance](aligner-replacement-evaluation.md#3-candidates-and-provenance)).
On the approved real-audio aggregates, it timed all 842 recognized voice words
without failed clips and had 20 ms median onset and 60 ms median end difference
from baseline. FP32 and INT8 agreed to shown precision
([section 5F](aligner-replacement-evaluation.md#f-local-real-audio-aggregates-published-with-maintainer-approval-2026-12-06)).
Backend agreement is not accuracy. Section 5G found that the current aligner
was clearly better than raw NeMo under bare spans; the end extension helped
NeMo but did not close the gap. The evaluation also includes hand-marked
boundaries and confirmation listening on 30 selected lines. Raw aligner spans
are unsuitable for muting on their own; section 5I reports that the tested
150 ms head start clipped the preceding word almost every time. The aligners
were even under that different rule, which does not establish equal timing
accuracy. The evaluation also documents MFA's real/synthetic coverage problems
and the candidate's present 30-second research cap.

## Work packages after explicit go-ahead

| Work | Scope and acceptance checks |
| --- | --- |
| **W1. Artifact and store** | Add a pinned manifest entry for the exact separately approved artifact set: `model.int8.onnx`, `tokens.txt`, and `bpe.vocab`; `bpe.model` is optional if the selected implementation needs it. Use the evaluated revision and independently verified expected hashes. Define the application model-store layout and stage/verify/publish behavior consistent with [D144-D145](architecture/decisions.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse). Include complete required license and notice files plus attribution text. Test artifact inventory, revision, hashes, loading, missing/corrupt-file refusal, and offline reuse. Product acquisition/distribution and notice/legal approvals remain open; no downloads or product hosting before their separate approvals. |
| **W2. Production aligner** | Promote the research module to a production aligner with production naming and no research-only docstrings. Preserve tokenizer and feature-extraction policy versions in aligner identity. Keep it CPU-only on all vendors; retain a construction-time placement check that raises `PlacementError` for non-CPU placement, and verify this behavior on AMD, Intel, and NVIDIA machines. Match the current aligner's CPU placement handling, including disabling ONNX Runtime provider fallback as `wav2vec2.py` does. Check that the #119 worker cap and its memory assumptions remain suitable for the replacement. Build overlapping long-audio windows with boundary reconciliation and test/qualify them before switching; otherwise leave long clips unaligned. Decision 4's versioned end-time correction remains recorded but is under review. Any alternative censor-edit rule changes edit spans only, not stored word timings or D68/ASR-D01, and requires a separate maintainer design decision including a maximum length. The clamp (`min(end, clip duration)`) disposition remains open: accept it as a documented boundary rule or use D68-strict rejection. Test ordered words, repeated tokens, unaligned words, errors, supported durations, and all consumers including [#108](https://github.com/heaje/muteinous/issues/108). |
| **W3. Identity, signature, migration** | Under [D46](architecture/decisions.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity), bind the aligner identity, model/revision, precision and material tokenizer/feature/end-time policy to the speech-analysis signature. Correct the baseline manifest precision label together with the replacement signature change, so those two changes cause one invalidation. The 2026-12-06 decision to coordinate with [#82](https://github.com/heaje/muteinous/issues/82)'s `PREPARATION_IDENTITY` activation is superseded by the later [amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation): preparation version 2 shipped in PR #119, so replacement causes a further invalidation, accepted by the maintainer. Preserve historical results as historical, do not treat them as valid for the new signature, and require explicit user-requested reanalysis under [D145](architecture/decisions.md#d145--require-explicit-approval-for-speech-model-updates-and-user-initiated-reassessment). Test the single invalidation caused by the replacement-plus-label changes, unchanged scan validity, and no automatic reanalysis or installation. |
| **W4. Licensing and notices** | Update the licensing inventory and actual distribution notices; obtain independent legal review of conversion provenance, training-data licensing, and the required CC-BY attribution/modification statement. Notice carriage (installer/UI attribution) and independent legal review remain open. Complete artifact-specific notices and review before admission or redistribution. |
| **W5. Qualification gates** | Before changing the default, pass every admission gate in the [Nov 27 supporting-models amendment](architecture/decisions.md#amendment-2026-11-27-supporting-models-and-replaceability): synthetic corpora with per-clip scoring; word-list recall on real audio (kept local and never committed); silence and vocal-effort behavior; device-placement verification; memory; and speed. For the aligner, the maintainer reads device-placement verification as verified CPU-only placement on every vendor, making CPU/GPU agreement not applicable, not waived. The production placement test must confirm construction refuses non-CPU placement with `PlacementError` on AMD, Intel, and NVIDIA machines. The GPU recognizer path must support all three vendors; vendor qualification remains with [#78](https://github.com/heaje/muteinous/issues/78). Human-reference timing on real game audio is required before switching. Blind listening used `listen.py` (evaluation section 5G) and `confirm.py` (section 5I); hand-marking used a throwaway local page that is not committed (section 5H). Whether these results satisfy this gate remains the maintainer's open decision. The tools and audio are local-only; only aggregate summaries may be recorded. The Whisper-path check remains required: it runs the GPU recognizer and then the CPU aligner. Qualify replacement concurrency, shared-instance behavior, and per-worker memory assumptions under #82's serial shared-queue/bounded-worker design, including the #119 worker cap's memory assumptions; test other supported OSes. Whisper-path testing also requires `whisper.cpp` and its 574 MB model, whose download needs a separate go-ahead. |
| **W6. Rollout and rollback** | Keep the baseline selectable internally until qualification passes. Define a reversible default switch, diagnostics, and recovery path. A local re-export of the original wav2vec2 is not authorized (#105 U1 stance); do not create or host one. Remove the baseline model and close its [#105](https://github.com/heaje/muteinous/issues/105) obligations only after separate approval and legal review. Test rollback without silently reinterpreting cached timings; baseline removal has its own approved scope. |

## Decisions and remaining questions

| Decision | Recorded disposition |
| --- | --- |
| Plan and implementation | Plan accepted 2026-12-06; implementation remains blocked pending a separate explicit go-ahead. |
| Default and fallback | INT8 default; FP32 documented fallback. |
| Long audio | Overlapping windows and boundary reconciliation, built and qualified before switching; if not qualified, leave long clips unaligned. No audiobook support is authorized; speech segmentation is a separate pipeline design and the audiobook PoC remains on hold. |
| End-time policy | Recorded requirement: versioned, tested correction before switching, calibrated with human-reference validation and synthetic truth; no fabricated intervals. Include policy in D46 aligner identity and check #108 consumers. This requirement is under review after section 5H; the current clamp disposition and whether to use a separate censor-edit rule remain open. Any edit rule must not change stored word timings or D68/ASR-D01, and requires a maximum-length decision. |
| Human-reference validation | Required before switching; aggregate summaries of the 30 hand marks and confirmation listening are recorded, not per-line marks. The maintainer must decide whether they satisfy this gate; only aggregate summaries may be recorded. |
| Baseline precision label | Correct with the replacement signature change; those two changes cause one invalidation. The 2026-12-06 coordination with #82 `PREPARATION_IDENTITY` was superseded by the [later amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation): version 2 shipped in PR #119, so replacement invalidates results again, as accepted by the maintainer. |
| Local re-export of baseline | Not authorized; #105 U1 stance remains. |
| Language scope | English-only model and evaluated candidates; multilingual alignment is out of scope and needs separate model qualification. |
| GPU product and aligner placement | Application GPU recognizer support is required for AMD, Intel, and NVIDIA via Vulkan/`whisper.cpp`; recognizer qualification remains with #78. The aligner is CPU-only; the existing construction check raises `PlacementError` for non-CPU placement. The maintainer reads the aligner device-placement gate as satisfied by this verified CPU-only placement on all vendors; CPU/GPU agreement is not applicable, not waived. W2/W5 require testing production placement refusal on each vendor. GPU/DirectML for the aligner is not pursued; the provider/package statement is a hypothesis, not measured. |
| Notice carriage and legal review | Open: installer/UI attribution and independent legal review. |
| Artifact acquisition/distribution | Product acquisition/distribution approval remains open. |
| MFA | Not pursued. |

## Dependencies and coordination

| Dependency | Coordination needed |
| --- | --- |
| [#82](https://github.com/heaje/muteinous/issues/82) | The 2026-12-06 coordination of D46 with `PREPARATION_IDENTITY` is superseded by the [later amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation): version 2 shipped in PR #119, and the maintainer accepts the replacement's further invalidation. Qualify replacement shared-instance behavior, concurrency, and worker memory/cap assumptions rather than assuming the local comparison establishes them. |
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
- CPU aligner evidence does not establish GPU recognizer behavior; vendor
  qualification remains with #78. Production CPU-only placement refusal must
  be verified on AMD, Intel, and NVIDIA machines.
- CC-BY-4.0 on the converted artifact does not resolve training-data licensing, complete attribution carriage, or legal suitability.
- Keeping the baseline selectable carries its existing #105 obligations until its separate resolution.

## Muting-rule follow-up (outside #116)

The #116 research is complete. These questions belong to later muting-feature
work and do not reopen the aligner research:

- Tune the head-start value under [D34](architecture/decisions.md#d34--user-configurable-beforeafter-censorship-safety-margins); the tested 150 ms value clipped the preceding word almost every time.
- Consider a start at a quiet gap before the word. This alternative is untested.
- Set a maximum run-on length for long pauses, including in movie or audiobook audio.
- Decide whether running to the next word start becomes a muting design decision. This needs maintainer approval and a decision-log entry. It changes edit spans, not stored word timings or D68/ASR-D01; [D35](architecture/decisions.md#d35--limit-audio-censorship-safety-margins-to-segment-boundaries) still constrains edits at segment boundaries.

## Not authorized by this proposal

This plan authorizes no product downloads, model hosting or redistribution,
upstream contact, manifest/dependency/signature change, code implementation,
activation, merge, or baseline removal. Each requires explicit approval at the
appropriate scope. The decision-log amendment, including any new dated
amendment and decision-coverage ledger rows, is created only when the
maintainer approves adoption; the coordinator maintains those records at merge
time under the [decision-coverage update rules](architecture/decision-coverage.md#updating-this-tracker).

## Approval checklist

- [x] Accept this proposal as the plan on 2026-12-06; implementation still needs a separate explicit go-ahead.
- [x] Set INT8 as default and FP32 as documented fallback.
- [x] Require overlapping long-audio windows with boundary reconciliation, qualified before switching; otherwise leave long clips unaligned.
- [x] Require a versioned, tested end-time correction before switching, calibrated with human-reference validation and synthetic truth and bound into D46 identity; do not fabricate intervals.
- [x] Require human-reference validation before switching, by-ear on real game audio using the local-only blind listening tool; record only aggregate summaries.
- [x] Require aligner construction to reject non-CPU placement with `PlacementError` on AMD, Intel, and NVIDIA machines; the maintainer reads the aligner device-placement gate as satisfied by verified CPU-only placement, so CPU/GPU agreement is not applicable, not waived.
- [x] Require GPU recognizer support for AMD, Intel, and NVIDIA; vendor qualification remains with #78.
- [x] Keep the Whisper-path check required: GPU recognizer followed by CPU aligner.
- [x] Correct the baseline manifest precision label with the replacement signature change; those two changes cause one invalidation. The recorded 2026-12-06 coordination with #82 `PREPARATION_IDENTITY` was superseded by the [later amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation), after preparation version 2 shipped in PR #119; replacement therefore invalidates results again, as accepted by the maintainer.
- [x] Do not locally re-export the original wav2vec2; retain #105 U1.
- [x] Limit the model and evaluated candidates to English; multilingual alignment is out of scope and needs separate qualification.
- [x] Require the GPU recognizer path to support AMD, Intel, and NVIDIA via Vulkan/`whisper.cpp`; retain recognizer vendor qualification with #78.
- [x] Treat the aligner's verified CPU-only placement as satisfying its device-placement gate by the maintainer's reading, not a waiver; require production construction to reject non-CPU placement with `PlacementError` on every vendor.
- [x] Do not pursue a GPU/DirectML aligner route; the ONNX Runtime provider/package rationale is a hypothesis, not measured.
- [x] Do not pursue MFA.
- [ ] Decide whether the adapter's end-time clamp is an accepted documented boundary rule or must be replaced by D68-strict rejection.
- [ ] Decide notice carriage (installer/UI attribution) and complete independent legal review.
- [ ] Approve product acquisition/distribution of artifacts.
- [ ] Give explicit go-ahead to begin implementation.
- [ ] Give separate go-ahead to acquire the Whisper tool and 574 MB model.
- [ ] Approve any baseline removal separately; retain all remaining qualification gates and rollback requirements.
- [x] Record confirmation listening on unheard lines as aggregate totals in evaluation section 5I.
- [ ] Decide whether the hand marks and confirmation listening satisfy human-reference validation.
- [ ] Settle decision 4 with the muting-rule follow-up; any separate edit-rule design requires maintainer approval and a decision-log entry.
- [ ] Complete the muting-rule follow-up outside #116, including D34 head-start tuning, an assessment of quiet-gap starts, and a maximum run-on length.
