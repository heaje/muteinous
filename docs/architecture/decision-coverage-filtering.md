# M3 filtering, contextual judgment and coverage — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-filtering.md) · [Shared evidence](decision-coverage-evidence.md)

## D172

[Canonical definition](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D172 | M3 / initial | In progress | [#92](https://github.com/heaje/muteinous/issues/92), [#94](https://github.com/heaje/muteinous/issues/94); [PR #146](https://github.com/heaje/muteinous/pull/146); [#167](https://github.com/heaje/muteinous/issues/167) / [PR #219](https://github.com/heaje/muteinous/pull/219); [#95](https://github.com/heaje/muteinous/issues/95) | Implemented catalog-independent stable ID syntax and explicit Light/Moderate/Strict membership interface ([catalog.py](../../src/muteinous/core/filtering/catalog.py)); tri-state global/content preference resolution and custom entries ([effective.py](../../src/muteinous/core/filtering/effective.py), [settings.py](../../src/muteinous/core/filtering/settings.py)), covered by synthetic [unit tests](../../tests/unit/core/filtering/test_configuration.py). Production loads the shipped v1 catalog using [`load_word_catalog`](../../src/muteinous/core/filtering/word_catalog.py), with catalog and matching tests in [test_matching.py](../../tests/unit/core/filtering/test_matching.py) and [test_shipped_word_catalog.py](../../tests/unit/core/filtering/test_shipped_word_catalog.py). [PR #219](https://github.com/heaje/muteinous/pull/219) adds selectable regions with whole-set per-content inheritance, core-plus-region preset unions and the no-preset choice ([region tests](../../tests/unit/core/filtering/test_regions.py), [OS detection tests](../../tests/unit/infrastructure/platform/test_region.py)); synthetic catalogs only, with no native macOS region lookup ([limits](../censorship-configuration.md#regions)). #92 catalog tracking is complete under the [2026-12-17 clarification](decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92). Its bounded benign evidence is zero unconditional hits, with 13 synthetic and 2 public-domain contextual referrals reported separately; judge outcomes are not established. [WC-D20](decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20) governs v1; preserve the established regional, preset and preference contracts. |

## D173

[Canonical definition](decisions-filtering.md#d173--deterministic-matching-and-contextual-classification-routing)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D173 | M3 / initial | In progress | [#95](https://github.com/heaje/muteinous/issues/95) | Approved requirements; new production behavior not evidenced by M3.0. Existing M1/M2 evidence remains in applicable earlier rows. The completed #92 work provides an evaluation-only reference matcher and synthetic corpus, not production occurrence matching. The v1 benign-set checks report zero unconditional hits and separately report 13 synthetic and 2 public-domain contextual referrals; these do not establish judge outcomes. See the [2026-12-17 clarification](decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92). Production catalog matching and tests are implemented in [word_catalog.py](../../src/muteinous/core/filtering/word_catalog.py) and [matching.py](../../src/muteinous/core/filtering/matching.py), with coverage in [test_matching.py](../../tests/unit/core/filtering/test_matching.py) and [test_shipped_word_catalog.py](../../tests/unit/core/filtering/test_shipped_word_catalog.py); no qualification evidence is claimed. The [2026-12-23 phrase-level censoring unit amendment (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) is implemented by #95; no qualification evidence is claimed.

## D174

[Canonical definition](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D174 | M3 / initial | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | Assessment, isolation and fingerprint are implemented as a core contract ([guide](../language-assessment.md)). Limits: heuristics unqualified on real installations ([#153](https://github.com/heaje/muteinous/issues/153)); evidence persistence and speech-job skipping added in [#179](https://github.com/heaje/muteinous/issues/179) (synthetic tests only), optional plugin hints not yet supplied, final boundary integration with M3.8 pending. |

## D175

[Canonical definition](decisions-filtering.md#d175--qualify-contextual-inference-and-retain-valid-uncertainty)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D175 | M3 / initial | No implementation evidence | [#93](https://github.com/heaje/muteinous/issues/93), [PR #107](https://github.com/heaje/muteinous/pull/107); [#97](https://github.com/heaje/muteinous/issues/97) | Research/qualification evidence only, not implementation or adoption: [results](../context-model-evaluation-results.md) from a 9-model comparison on a 594-item synthetic corpus, with GPU, prefix-reuse, batching and robustness addenda, plus a private real-dialogue spot check (aggregates only); see [protocol](../context-model-evaluation.md) and [harness](../../benchmarks/context_model/). No arm met the protocol's qualified-for-recommendation gates as measured: Phi-4-mini fails the full-prompt 1 s p95 gate and offline model load is unverified. The conditional starting-point recommendation is Phi-4-mini on plain ONNX Runtime with prefix reuse behind a thin judge interface, pending a separate adoption decision. Offline load, ASR/aligner coexistence and memory (#110), and the always-censor baseline's implications for the judge (#109) remain open; model admission/acquisition/integration remains the separate scope of #97, not an outcome of this research. The [2026-12-23 phrase-level censoring unit amendment (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) decides what is marked for the judge; #108's planned new-TEST evaluation is dropped, and phrase marking is untested and unqualified. Context judgment is planned for CPU execution only under [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); GPU measurements are historical. |

## D176

[Canonical definition](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D176 | M3 / initial | No implementation evidence | [#97](https://github.com/heaje/muteinous/issues/97), [#98](https://github.com/heaje/muteinous/issues/98); [#93](https://github.com/heaje/muteinous/issues/93) / [PR #107](https://github.com/heaje/muteinous/pull/107) | Research/qualification evidence only, not implementation or adoption: [results](../context-model-evaluation-results.md) report a 9-model comparison on a 594-item synthetic corpus, GPU/prefix-reuse/batching/robustness addenda and a private real-dialogue spot check (aggregates only); see [protocol](../context-model-evaluation.md) and [harness](../../benchmarks/context_model/). No arm met the protocol's qualified-for-recommendation gates as measured: Phi-4-mini fails the full-prompt 1 s p95 gate and offline model load is unverified. Phi-4-mini on plain ONNX Runtime with prefix reuse behind a thin judge interface is only a conditional starting point for a separate adoption decision. Offline load, ASR/aligner coexistence and memory (#110), and the judge's role against the strong always-censor baseline (#109) remain open; #97 owns model admission/acquisition/integration, #98 owns contextual override behavior, and #109 owns the role investigation; none is established by this research. Context judgment is planned for CPU execution only under [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); GPU measurements are historical. The phrase unit was decided without new evaluation by the [2026-12-23 phrase-level censoring unit amendment (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108). |

## D177

[Canonical definition](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D177 | M3 / initial | In progress | [#95](https://github.com/heaje/muteinous/issues/95), [#99](https://github.com/heaje/muteinous/issues/99) | Approved requirements; new behavior not evidenced by M3.0. Existing M1/M2 evidence remains in applicable earlier rows. 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#124](https://github.com/heaje/muteinous/issues/124) research/verification pending, no new implementation or verification evidence. Production matching constructs distinct evidence and target spans and adapts matches to source occurrences in [matching.py](../../src/muteinous/core/filtering/matching.py), with tests in [test_matching.py](../../tests/unit/core/filtering/test_matching.py) and [test_shipped_word_catalog.py](../../tests/unit/core/filtering/test_shipped_word_catalog.py). 2026-12-22 [end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124): #124 research ended with no pass mark, qualification, implementation or verification evidence. The [2026-12-23 phrase-level censoring unit amendment (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) is implemented by #95; phrase marking remains untested and unqualified.

## D178

[Canonical definition](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D178 | M3 / initial; recovery conditional | No implementation evidence | [#99](https://github.com/heaje/muteinous/issues/99) | Approved requirements; new behavior not evidenced by M3.0. Existing M1/M2 evidence remains in applicable earlier rows. 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#124](https://github.com/heaje/muteinous/issues/124) research/verification pending, no new implementation or verification evidence. PR #117 provides research-only alternate-aligner adapters and limited comparison evidence, not detection of required unaligned targets or an adopted retry policy. #120 and #104 remain separate qualification/admission work. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](../speech-boundary-research-2026-12.md)). 2026-12-22 [end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124): #124 research ended; no implementation or verification evidence. |

## D179

[Canonical definition](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D179 | M3 / initial; natural speech replacement deferred | In progress | [#94](https://github.com/heaje/muteinous/issues/94), [#99](https://github.com/heaje/muteinous/issues/99); [PR #146](https://github.com/heaje/muteinous/pull/146) | Settings model implements independent audio/native-text enablement (both default on), per-field global/content inheritance, and 80/80/8 ms cosine defaults. Only silence and asterisks are selectable; other styles are modeled but rejected. Style fidelity, defaults and ranges are unqualified (M3.8 #99); no integrated filtering style rendering or edit planning; the shared PCM editor is a separate implemented primitive. Natural-speech replacement stays deferred. 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#124](https://github.com/heaje/muteinous/issues/124) research/verification pending, no new implementation or verification evidence. 2026-12-22 [neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99): maintainer design decision for the future censoring step only; defaults and styles unchanged, not implemented, with no implementation or verification evidence. 2026-12-22 [end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124): #124 research ended; accepted on development evidence without qualification; defaults and styles unchanged. |

## D180

[Canonical definition](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D180 | M3 / initial | In progress | [#100](https://github.com/heaje/muteinous/issues/100); [#167](https://github.com/heaje/muteinous/issues/167) / [PR #219](https://github.com/heaje/muteinous/pull/219) | [PR #146](https://github.com/heaje/muteinous/pull/146) provides [effective configuration](../../src/muteinous/core/filtering/effective.py), including the effective policy fingerprint as an ingredient of filtering-input validity; [tests](../../tests/unit/core/filtering/test_configuration.py) check configuration equivalence and fingerprint changes. [PR #219](https://github.com/heaje/muteinous/pull/219) adds effective region IDs and explicitly enabled entry IDs to that fingerprint ([tests](../../tests/unit/core/filtering/test_regions.py)). Full filtering-input signature, actual edit-outcome fingerprint, separate immutable filtering bundles, and installed/prepared-outcome comparison remain unimplemented in #100 and installation integration. The #95 catalog loading and matching tests are in [word_catalog.py](../../src/muteinous/core/filtering/word_catalog.py) and [test_matching.py](../../tests/unit/core/filtering/test_matching.py); no broader D180 evidence is implied. |

## D181

[Canonical definition](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D181 | M3 / initial | In progress | [#94](https://github.com/heaje/muteinous/issues/94), [#98](https://github.com/heaje/muteinous/issues/98), [#100](https://github.com/heaje/muteinous/issues/100); [PR #146](https://github.com/heaje/muteinous/pull/146); [#167](https://github.com/heaje/muteinous/issues/167) / [PR #219](https://github.com/heaje/muteinous/pull/219) | Implemented small schema-versioned durable global/per-content settings ([censorship_settings.py](../../src/muteinous/infrastructure/persistence/censorship_settings.py), [unit tests](../../tests/unit/infrastructure/test_censorship_settings.py)): atomic replace, strict refusal without rewriting, restart round-trip, and effective snapshots/fingerprints for later comparison. [PR #219](https://github.com/heaje/muteinous/pull/219) moves the file to schema 2 with region selections; valid schema-1 files migrate on load ([tests](../../tests/unit/infrastructure/test_censorship_settings.py)). Not implemented: source-bound contextual override records (#98), selective reevaluation, stale preview/plan invalidation, or installed-content outdated marking (#100). Single-writer assumption; synthetic tests only, cross-OS beyond portable CI tests unverified. #95 adds catalog loading/matching coverage but does not change D181's remaining behavior or qualification status. |

## D182

[Canonical definition](decisions-filtering.md#d182--safe-preview-service-and-multidimensional-coverage)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D182 | M3 / initial preview service | No implementation evidence | [#101](https://github.com/heaje/muteinous/issues/101), [#102](https://github.com/heaje/muteinous/issues/102) | Approved requirements; new behavior not evidenced by M3.0. Existing M1/M2 evidence remains in applicable earlier rows. |

## D183

[Canonical definition](decisions-filtering.md#d183--m2-exit-m3-scope-and-separate-adoptionacceptance-gates)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D183 | Cross-cutting milestone and qualification | No implementation evidence | [#91](https://github.com/heaje/muteinous/issues/91), [#102](https://github.com/heaje/muteinous/issues/102); [#93](https://github.com/heaje/muteinous/issues/93) / [PR #107](https://github.com/heaje/muteinous/pull/107) | Research/qualification evidence only, not implementation or adoption: [results](../context-model-evaluation-results.md) report a 9-model comparison on a 594-item synthetic corpus, GPU/prefix-reuse/batching/robustness addenda and a private real-dialogue spot check (aggregates only); see [protocol](../context-model-evaluation.md) and [harness](../../benchmarks/context_model/). No arm met the protocol's qualified-for-recommendation gates as measured: Phi-4-mini fails the full-prompt 1 s p95 gate and offline model load is unverified. Phi-4-mini on plain ONNX Runtime with prefix reuse behind a thin judge interface is a conditional starting point only, requiring a separate adoption decision. Offline load, ASR/aligner coexistence and memory (#110), and the judge's role against the always-censor baseline (#109) remain open; milestone integration remains within #102, not demonstrated by this research. The GPU measurements and #78 qualification direction are historical under the [CPU-only amendment](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); retain applicable CPU gates (#104, #123 and #110), not GPU-vendor qualification. Accepted M3 foundations: #94/PR #146 configuration and #96/PR #148, #152 language assessment (real-installation qualification #153); #92's catalog-tracking work is complete under [WC-D20 and its 2026-12-17 clarification](decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92). Catalog v1 remains unqualified; #95 loads it for production matching. Its bounded benign-set results do not establish judge outcomes. #136 is offline #104 tooling only; held-out speech qualification (#104) requires frozen criteria and separate authorization, so held-out execution remains blocked. #102 integration and separate verification/admission gates remain; the bounded Windows real-speech restart/reuse run was accepted under #159 (closed 2026-12-19; see [evidence and limits](../verification-evidence.md#issue-159)); retained speech provenance and #161 deferred native CPU qualification remain independently tracked under the [2026-12-23 ownership amendment](decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210). The phrase unit was decided without new evaluation by the [2026-12-23 phrase-level censoring unit amendment (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108), implemented by #95 without qualification. |

