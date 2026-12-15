# M3 filtering, contextual judgment and coverage — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-filtering.md) · [Shared evidence](decision-coverage-evidence.md)

## D172

[Canonical definition](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D172 | M3 / initial | In progress | [#92](https://github.com/heaje/muteinous/issues/92), [#94](https://github.com/heaje/muteinous/issues/94); [PR #146](https://github.com/heaje/muteinous/pull/146) | Implemented catalog-independent stable ID syntax and explicit Light/Moderate/Strict membership interface ([catalog.py](../../src/muteinous/core/filtering/catalog.py)); tri-state global/content preference resolution and custom entries ([effective.py](../../src/muteinous/core/filtering/effective.py), [settings.py](../../src/muteinous/core/filtering/settings.py)), covered by synthetic [unit tests](../../tests/unit/core/filtering/test_configuration.py). Catalog `0.8.0-draft` has **research/qualification evidence only**, no D172 production implementation or regional integration; #92 [PR #168](https://github.com/heaje/muteinous/pull/168) records a bounded status effective only on maintainer merge, not qualification: G1/G7 unmet, thresholds unchanged/not waived, no formal TEST. [Coverage and limits](../word-catalog-limited-evidence-decision-proposal.md#3-approved-bounded-decision-wording-effective-on-merge); [2026-12-15 amendment](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92). |

## D173

[Canonical definition](decisions-filtering.md#d173--deterministic-matching-and-contextual-classification-routing)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D173 | M3 / initial | No implementation evidence | [#95](https://github.com/heaje/muteinous/issues/95) | Approved requirements; new behavior not evidenced by M3.0. Existing M1/M2 evidence remains in applicable earlier rows. #92/PR #149 provides an evaluation-only reference matcher and synthetic corpus. The [2026-12-15 bounded catalog status](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92) (effective only on maintainer merge of PR #168) records catalog `0.8.0-draft` as a working reference draft with documented limitations for development, regression and CI only: not qualification, not production matching, no G1/G7 pass. [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92): new requirements have no additional implementation or verification evidence. |

## D174

[Canonical definition](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D174 | M3 / initial | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | Assessment, isolation and fingerprint are implemented as a core contract ([guide](../language-assessment.md)). Limits: heuristics unqualified on real installations ([#153](https://github.com/heaje/muteinous/issues/153)), no persisted evidence or plugin hints, final boundary integration with M3.8 pending. |

## D175

[Canonical definition](decisions-filtering.md#d175--qualify-contextual-inference-and-retain-valid-uncertainty)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D175 | M3 / initial | No implementation evidence | [#93](https://github.com/heaje/muteinous/issues/93), [PR #107](https://github.com/heaje/muteinous/pull/107); [#97](https://github.com/heaje/muteinous/issues/97) | Research/qualification evidence only, not implementation or adoption: [results](../context-model-evaluation-results.md) from a 9-model comparison on a 594-item synthetic corpus, with GPU, prefix-reuse, batching and robustness addenda, plus a private real-dialogue spot check (aggregates only); see [protocol](../context-model-evaluation.md) and [harness](../../benchmarks/context_model/). No arm met the protocol's qualified-for-recommendation gates as measured: Phi-4-mini fails the full-prompt 1 s p95 gate and offline model load is unverified. The conditional starting-point recommendation is Phi-4-mini on plain ONNX Runtime with prefix reuse behind a thin judge interface, pending a separate adoption decision. Offline load, ASR/aligner coexistence and memory (#110), phrase-level censoring (#108), and the always-censor baseline's implications for the judge (#109) remain open; model admission/acquisition/integration remains the separate scope of #97, not an outcome of this research. Context judgment is planned for CPU execution only under [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); GPU measurements are historical. |

## D176

[Canonical definition](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D176 | M3 / initial | No implementation evidence | [#97](https://github.com/heaje/muteinous/issues/97), [#98](https://github.com/heaje/muteinous/issues/98); [#93](https://github.com/heaje/muteinous/issues/93) / [PR #107](https://github.com/heaje/muteinous/pull/107) | Research/qualification evidence only, not implementation or adoption: [results](../context-model-evaluation-results.md) report a 9-model comparison on a 594-item synthetic corpus, GPU/prefix-reuse/batching/robustness addenda and a private real-dialogue spot check (aggregates only); see [protocol](../context-model-evaluation.md) and [harness](../../benchmarks/context_model/). No arm met the protocol's qualified-for-recommendation gates as measured: Phi-4-mini fails the full-prompt 1 s p95 gate and offline model load is unverified. Phi-4-mini on plain ONNX Runtime with prefix reuse behind a thin judge interface is only a conditional starting point for a separate adoption decision. Offline load, ASR/aligner coexistence and memory (#110), phrase-level censoring (#108), and the judge's role against the strong always-censor baseline (#109) remain open; #97 owns model admission/acquisition/integration, #98 owns contextual override behavior, and #109 owns the role investigation; none is established by this research. Context judgment is planned for CPU execution only under [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); GPU measurements are historical. |

## D177

[Canonical definition](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D177 | M3 / initial | No implementation evidence | [#95](https://github.com/heaje/muteinous/issues/95), [#99](https://github.com/heaje/muteinous/issues/99) | Approved requirements; new behavior not evidenced by M3.0. Existing M1/M2 evidence remains in applicable earlier rows. 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#124](https://github.com/heaje/muteinous/issues/124) research/verification pending, no new implementation or verification evidence. #92/PR #149's evaluation reference matcher does not implement production occurrence/target construction. [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92): new requirements have no additional implementation or verification evidence. |

## D178

[Canonical definition](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D178 | M3 / initial; recovery conditional | No implementation evidence | [#99](https://github.com/heaje/muteinous/issues/99) | Approved requirements; new behavior not evidenced by M3.0. Existing M1/M2 evidence remains in applicable earlier rows. 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#124](https://github.com/heaje/muteinous/issues/124) research/verification pending, no new implementation or verification evidence. PR #117 provides research-only alternate-aligner adapters and limited comparison evidence, not detection of required unaligned targets or an adopted retry policy. #120 and #104 remain separate qualification/admission work. |

## D179

[Canonical definition](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D179 | M3 / initial; natural speech replacement deferred | In progress | [#94](https://github.com/heaje/muteinous/issues/94), [#99](https://github.com/heaje/muteinous/issues/99); [PR #146](https://github.com/heaje/muteinous/pull/146) | Settings model implements independent audio/native-text enablement (both default on), per-field global/content inheritance, and 80/80/8 ms cosine defaults. Only silence and asterisks are selectable; other styles are modeled but rejected. Style fidelity, defaults and ranges are unqualified (M3.8 #99); no integrated filtering style rendering or edit planning; the shared PCM editor is a separate implemented primitive. Natural-speech replacement stays deferred. 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#124](https://github.com/heaje/muteinous/issues/124) research/verification pending, no new implementation or verification evidence. |

## D180

[Canonical definition](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D180 | M3 / initial | In progress | [#100](https://github.com/heaje/muteinous/issues/100) | [PR #146](https://github.com/heaje/muteinous/pull/146) provides [effective configuration](../../src/muteinous/core/filtering/effective.py), including the effective policy fingerprint as an ingredient of filtering-input validity; [tests](../../tests/unit/core/filtering/test_configuration.py) check configuration equivalence and fingerprint changes. Full filtering-input signature, actual edit-outcome fingerprint, separate immutable filtering bundles, and installed/prepared-outcome comparison remain unimplemented in #100 and installation integration. [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92): new requirements have no additional implementation or verification evidence. |

## D181

[Canonical definition](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D181 | M3 / initial | In progress | [#94](https://github.com/heaje/muteinous/issues/94), [#98](https://github.com/heaje/muteinous/issues/98), [#100](https://github.com/heaje/muteinous/issues/100); [PR #146](https://github.com/heaje/muteinous/pull/146) | Implemented small schema-versioned durable global/per-content settings ([censorship_settings.py](../../src/muteinous/infrastructure/persistence/censorship_settings.py), [unit tests](../../tests/unit/infrastructure/test_censorship_settings.py)): atomic replace, strict refusal without rewriting, restart round-trip, and effective snapshots/fingerprints for later comparison. Not implemented: source-bound contextual override records (#98), selective reevaluation, stale preview/plan invalidation, or installed-content outdated marking (#100). Single-writer assumption; synthetic tests only, cross-OS beyond portable CI tests unverified. [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92): new requirements have no additional implementation or verification evidence. |

## D182

[Canonical definition](decisions-filtering.md#d182--safe-preview-service-and-multidimensional-coverage)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D182 | M3 / initial preview service | No implementation evidence | [#101](https://github.com/heaje/muteinous/issues/101), [#102](https://github.com/heaje/muteinous/issues/102) | Approved requirements; new behavior not evidenced by M3.0. Existing M1/M2 evidence remains in applicable earlier rows. |

## D183

[Canonical definition](decisions-filtering.md#d183--m2-exit-m3-scope-and-separate-adoptionacceptance-gates)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D183 | Cross-cutting milestone and qualification | No implementation evidence | [#91](https://github.com/heaje/muteinous/issues/91), [#102](https://github.com/heaje/muteinous/issues/102); [#93](https://github.com/heaje/muteinous/issues/93) / [PR #107](https://github.com/heaje/muteinous/pull/107) | Research/qualification evidence only, not implementation or adoption: [results](../context-model-evaluation-results.md) report a 9-model comparison on a 594-item synthetic corpus, GPU/prefix-reuse/batching/robustness addenda and a private real-dialogue spot check (aggregates only); see [protocol](../context-model-evaluation.md) and [harness](../../benchmarks/context_model/). No arm met the protocol's qualified-for-recommendation gates as measured: Phi-4-mini fails the full-prompt 1 s p95 gate and offline model load is unverified. Phi-4-mini on plain ONNX Runtime with prefix reuse behind a thin judge interface is a conditional starting point only, requiring a separate adoption decision. Offline load, ASR/aligner coexistence and memory (#110), phrase-level censoring (#108), and the judge's role against the always-censor baseline (#109) remain open; milestone integration remains within #102, not demonstrated by this research. The GPU measurements and #78 qualification direction are historical under the [CPU-only amendment](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); retain applicable CPU gates (#104, #123 and #110), not GPU-vendor qualification. Accepted M3 foundations: #94/PR #146 configuration and #96/PR #148, #152 language assessment (real-installation qualification #153); #92/PR #149 is research without formal TEST or adoption; the [2026-12-15 bounded catalog status](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92) (effective only on maintainer merge of PR #168) is documented development status, not qualification or adoption of an acceptance gate. #136 is offline #104 tooling only; held-out speech qualification (#104) requires #162 acceptance, frozen criteria, and separate authorization, so held-out execution remains blocked. #102 integration and separate verification/admission gates remain; #159 real speech reuse, #160 runtime provenance, and #161 deferred native CPU qualification are tracked independently. [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92): new requirements have no additional implementation or verification evidence. |

