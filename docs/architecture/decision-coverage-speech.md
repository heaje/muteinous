# Speech recognition, alignment and model lifecycle — implementation and verification coverage

[Status clarification (2026-12-17; ownership updated 2026-12-23): Any historical reference in these coverage rows to independent legal review as a gate is superseded by the [per-artifact maintainer licensing amendment](decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). The maintainer decides per-artifact admission/distribution and records license facts, notices and accepted residual risk. Technical, provenance/authenticity, expected-hash and license-imposed obligations remain. Current issue ownership is recorded in the [2026-12-23 amendment](decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210).]

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-speech.md) · [Shared evidence](decision-coverage-evidence.md)

## D46

[Canonical definition](decisions-speech.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D46 | Initial / as applicable | In progress | [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#105](https://github.com/heaje/muteinous/issues/105) / [PR #113](https://github.com/heaje/muteinous/pull/113); [#82](https://github.com/heaje/muteinous/issues/82) / [PR #119](https://github.com/heaje/muteinous/pull/119); [#308](https://github.com/heaje/muteinous/issues/308) / [PR #313](https://github.com/heaje/muteinous/pull/313); [#307](https://github.com/heaje/muteinous/issues/307) / [PR #325](https://github.com/heaje/muteinous/pull/325); [#394](https://github.com/heaje/muteinous/issues/394) / [PR #424](https://github.com/heaje/muteinous/pull/424); [PR #426](https://github.com/heaje/muteinous/pull/426) | Canonical deterministic signature binds recognition, aligner, gate, output limits, audio preparation and effective language; see [provider identity code](../../src/muteinous/infrastructure/inference/identities.py), [analysis signature](../../src/muteinous/core/speech/signature.py), [signature tests](../../tests/unit/core/speech/test_contracts.py), and [speech guide](../speech-recognition.md#bounded-analysis-and-validity). #55 binds speech reuse to the effective signature and scan configuration, keeping speech-signature changes from invalidating otherwise-valid native scan evidence ([persistence](../../src/muteinous/plugins/video_games/scanning/persistence.py)). Synthetic speech-persistence evidence only. Local CPU qualification and real-audio evaluation are partial single-machine evidence; natural-speech timing ([#104](https://github.com/heaje/muteinous/issues/104)), other supported platforms, CPU throughput/memory ([#123](https://github.com/heaje/muteinous/issues/123)) and license/binary review remain open. GPU qualification was superseded by the [2026-12-08 CPU-only amendment](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) / [PR #129](https://github.com/heaje/muteinous/pull/129); the CPU signature remains unchanged. [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence); [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). [#209](https://github.com/heaje/muteinous/issues/209) corrected the aligner manifest's precision label from `int8` to `fp32` to match the pinned FP32 file, changing the signature ([amendment](decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209), [record](../speech-runtime-provenance-evidence-artifact-details.md#wav2vec2-aligner-identity-and-runtime-record-2026-12-23-209), [identity test](../../tests/unit/infrastructure/inference/test_inference.py)); speech results stored under the old label no longer match. [2026-12-05 amendment](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) and [2026-12-06 amendment](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation): preparation identity version 2 is active; speech results invalidate once while scan evidence stays valid ([resampler](../../src/muteinous/core/audio/resample.py), [resampler tests](../../tests/unit/core/audio/test_resample.py), [identity tests](../../tests/unit/core/speech/test_contracts.py)). Implemented in [PR #119](https://github.com/heaje/muteinous/pull/119); independent review and the three CI jobs passed at d5f29dc. Real-installation evidence and limits are in the [speech guide](../speech-recognition.md#real-installation-throughput-2026-12-07-installation-a). 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#120](https://github.com/heaje/muteinous/issues/120) research/verification pending, no new implementation or verification evidence. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](../speech-boundary-research-2026-12.md)). The bounded Windows real-speech restart/reuse run was accepted under [#159](https://github.com/heaje/muteinous/issues/159) (closed 2026-12-19; [evidence and limits](../verification-evidence.md#issue-159)); scan-only or synthetic evidence does not expand its limits. [#308](https://github.com/heaje/muteinous/issues/308) / [PR #313](https://github.com/heaje/muteinous/pull/313) (preparation under 82-D03, which has no row of its own) converts speech audio to 16 kHz as blocks arrive instead of collecting the whole source clip first, so only the 16 kHz result grows with clip length ([resampler](../../src/muteinous/core/audio/resample.py), [speech job](../../src/muteinous/plugins/video_games/scanning/speech.py)). Output was byte-identical to the previous whole-clip conversion on the tested synthetic inputs ([resampler tests](../../tests/unit/core/audio/test_resample.py)), and `PREPARATION_IDENTITY` is unchanged, so this change does not invalidate stored results. Error handling while streaming is covered by `test_streaming_speech.py`. On one Windows 11 PC, one run converting a generated 120-minute 48 kHz stereo clip peaked at 0.51 GiB working set ([measurement](../speech-recognition.md#bounded-analysis-and-validity)); that excludes speech models, format readers and decoders and source files, and the speech job maximum is 1,800 seconds by default (configurable since #307). The 130-D01 in-flight audio-duration limit and the 60-second pieces are unchanged by #313. Real game files, other sample formats, channel counts and rates for memory, other hardware and platforms, and speech-job memory with real readers are not verified. For #307, the maximum is `AudioLimits.max_speech_clip_seconds` (1,800–7,200 s), fixed at submission and used for the read decision, temporary-space estimate, in-flight admission and analysis; output-limit identity is version 3, so stored speech results rerun once. Synthetic-only evidence: [range and settings test](../../tests/unit/infrastructure/test_limit_settings.py) (`test_speech_clip_limit_range_and_round_trip`), [raised-limit analysis test](../../tests/unit/core/speech/test_analysis.py) (`test_single_piece_uses_one_call_and_preserves_decoded_duration_bound`), and [persisted lifecycle test](../../tests/integration/plugins/video_games/scanning/test_persistence.py) (`test_persisted_speech_limit_raise_lower_and_reanalysis`). The developer diagnostic command now loads the settings file. Not verified: real models or real game files with clips over 30 minutes, speech-job memory for long clips. 2026-12-30 reconciliation: [PR #424] decodes Ogg Opus with libopus and adds `source_decode: 2` to the speech preparation identity (an agent-session implementation choice), so speech results stored earlier rerun once for every format; scan results stay valid. [PR #426] makes the developer diagnostic command reuse saved speech results across runs. |

Amendment [286-D01](decisions-amendments-december.md#amendment-2026-12-27-long-clips-are-analyzed-in-pieces-286) changed the clip limit and output-limit identity; human transcript correctness, word-timing effects and other-hardware behavior remain unverified. The [#307 amendment](decisions-amendments-december.md#amendment-2026-12-28-the-maximum-clip-length-for-speech-analysis-is-a-limit-setting-307) makes the maximum a limit setting and removes it from that identity; see the D46 row. The [#381 amendment](decisions-amendments-december.md#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381) changes 286-D01 accounting to `min(duration, piece)`; 130-D01's formula, floor and worker rules remain unchanged. Synthetic admission/accounting coverage is in [`test_speech.py`](../../tests/integration/plugins/video_games/scanning/test_speech.py), including `test_two_long_clips_fit_two_piece_budget_but_not_a_third`.

## D47

[Canonical definition](decisions-speech.md#d47--application-managed-speech-recognition-model-selection)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D47 | Initial / as applicable | In progress | [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#125](https://github.com/heaje/muteinous/issues/125) | One CPU engine: Parakeet through sherpa-onnx; separate CPU wav2vec2 aligner. [Planning](../../src/muteinous/infrastructure/inference/pipeline.py), [tests](../../tests/unit/infrastructure/inference/test_pipeline.py), [speech guide](../speech-recognition.md#engines-and-gate). CPU-only code removal committed in `0257053`; `task check` passed locally with 862 tests. See [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu). [PR #117](https://github.com/heaje/muteinous/pull/117) added the explicit aligner composition seam and research-only candidate adapters; the default and saved signature format were unchanged by that PR. #129 removed GPU recognition; #120 owned separate candidate admission. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](../speech-boundary-research-2026-12.md)). |

## D48

[Canonical definition](decisions-speech.md#d48--automatic-gpu-preferred-inference-with-explicit-device-overrides)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D48 | Superseded | Superseded by Amendment 2026-12-08 | [#125](https://github.com/heaje/muteinous/issues/125) | Device/GPU selection code removed in `0257053`; [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu). `task check` passed locally with 862 tests. |

## D49

[Canonical definition](decisions-speech.md#d49--no-silent-fallback-for-explicitly-selected-gpu)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D49 | Superseded | Superseded by Amendment 2026-12-08 | [#125](https://github.com/heaje/muteinous/issues/125) | GPU refusal/fallback behavior no longer applies; device-selection code removed in `0257053`. [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); `task check` passed locally with 862 tests. |

## D50

[Canonical definition](decisions-speech.md#d50--reuse-speech-analysis-across-equivalent-cpugpu-execution)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D50 | Superseded | Superseded by Amendment 2026-12-08 | [#125](https://github.com/heaje/muteinous/issues/125) | CPU/GPU reuse is no longer applicable; the D46 signature is unchanged and remains responsible for materially different analysis inputs. Signature identical before and after code removal committed in `0257053`; at head `de8500c`, the default analysis signature (canonical JSON, 597 bytes, SHA-256 `9c8e6a62c859b3060792055f86349a70dec4813a2b008c3405b6cbaae51122de`) was compared with the same plan built from `origin/main` `70c4813` with the pinned models and found byte-identical (one-time local comparison, not a pinned test). `task check` passed locally with 862 tests. [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu). |

## D66

[Canonical definition](decisions-speech.md#d66--small-immutable-recognized-word-timing-objects)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D66 | Initial / as applicable | Implemented / unverified | [#18](https://github.com/heaje/muteinous/issues/18) / [PR #33](https://github.com/heaje/muteinous/pull/33); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) | Immutable word values preserve text and optional paired times; production CPU alignment uses wav2vec2 CTC with vocabulary lookup, separated words, and retained unaligned words ([aligner](../../src/muteinous/infrastructure/inference/wav2vec2.py), [tests](../../tests/unit/infrastructure/inference/test_speech.py)). Synthetic qualification and local real audio are partial evidence; natural-speech word timing was not human-verified. [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence). [PR #136](https://github.com/heaje/muteinous/pull/136) merged offline human-reference qualification tooling/protocol, not completed qualification. #104 remains open; held-out qualification requires frozen criteria and separate authorization, and the private pilot remains provisional. |

## D67

[Canonical definition](decisions-speech.md#d67--optional-word-level-alignment-score-separate-match-decision-confidence)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D67 | Initial / as applicable | In progress | [#18](https://github.com/heaje/muteinous/issues/18) / [PR #33](https://github.com/heaje/muteinous/pull/33); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#240](https://github.com/heaje/muteinous/issues/240); [PR #417](https://github.com/heaje/muteinous/pull/417) | Optional provider-specific alignment score is produced by the wav2vec2 aligner; no universal normalization or filtering confidence is implied. [Word timing model](../../src/muteinous/models/speech.py), [aligner](../../src/muteinous/infrastructure/inference/wav2vec2.py), [tests](../../tests/unit/infrastructure/inference/test_speech.py). Quality policy and natural-speech timing remain unverified; [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence). D173/D175 preserve separate classification confidence and alignment quality. [PR #136](https://github.com/heaje/muteinous/pull/136) merged offline human-reference qualification tooling/protocol, not completed qualification. #104 remains open; held-out qualification requires frozen criteria and separate authorization, and the private pilot remains provisional. #240 implements confidence separation in [judgment.py](../../src/muteinous/core/filtering/judgment.py), tested in [test_judgment.py](../../tests/unit/core/filtering/test_judgment.py) with a synthetic fake only; nothing in the application calls it, and real judge confidence calibration remains unverified. 2026-12-30 reconciliation: the developer diagnostic command calls the judge ([PR #417]); this supersedes "nothing in the application calls it". Judge confidence calibration remains unverified. |

## D68

[Canonical definition](decisions-speech.md#d68--validate-word-timings-and-speech-results-without-imposing-perfect-alignment)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D68 | Initial / as applicable | Implemented / unverified | [#18](https://github.com/heaje/muteinous/issues/18) / [PR #33](https://github.com/heaje/muteinous/pull/33); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) | Intrinsic validation, positive construction-only duration, nondecreasing timed starts, overlaps and unaligned entries preserved, no repairs. Caller duration provenance and downstream edit validation remain separate. [Speech word/result model](../../src/muteinous/models/speech.py), [unit tests](../../tests/unit/infrastructure/inference/test_speech.py). Local CPU qualification does not verify natural-speech timing (#104). GPU behavior is historical, not a current gate; strict rejection/no arbitrary clamping remains controlling; [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence). 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#120](https://github.com/heaje/muteinous/issues/120) research/verification pending, no new implementation or verification evidence. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](../speech-boundary-research-2026-12.md)). [PR #114](https://github.com/heaje/muteinous/pull/114) corrected wav2vec2 frame-stride mismatch to fail the individual clip, with a regression test in `test_speech.py`. [PR #136](https://github.com/heaje/muteinous/pull/136) merged offline human-reference qualification tooling/protocol, not completed qualification. #104 remains open; held-out qualification requires frozen criteria and separate authorization, and the private pilot remains provisional. |

## D69

[Canonical definition](decisions-speech.md#d69--preserve-partial-speech-analysis-and-track-unaligned-words-without-unsafe-edits)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D69 | Initial / as applicable | In progress | [#18](https://github.com/heaje/muteinous/issues/18) / [PR #33](https://github.com/heaje/muteinous/pull/33); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Partial analysis preserves unaligned words (paired absent times), and no edit authority is granted; #55 persists partial alignment and unaligned words rather than treating them as failure or fabricating timings ([payload validation](../../src/muteinous/infrastructure/storage/scan_payloads.py), [persistence tests](../../tests/integration/plugins/video_games/scanning/test_persistence.py)). Required-edit refusal/fallback awaits matching/filtering (D24/D72). [Aligner and analysis](../../src/muteinous/infrastructure/inference/wav2vec2.py), [tests](../../tests/unit/infrastructure/inference/test_speech.py). Synthetic tests and one-machine local evaluations do not verify natural-speech timing; [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence); [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#120](https://github.com/heaje/muteinous/issues/120) research/verification pending, no new implementation or verification evidence. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](../speech-boundary-research-2026-12.md)). The bounded Windows real-speech restart/reuse run was accepted under [#159](https://github.com/heaje/muteinous/issues/159) (closed 2026-12-19; [evidence and limits](../verification-evidence.md#issue-159)); this does not qualify natural-speech timing. [PR #136](https://github.com/heaje/muteinous/pull/136) merged offline human-reference qualification tooling/protocol, not completed qualification. #104 remains open; held-out qualification requires frozen criteria and separate authorization, and the private pilot remains provisional. |

## D70

[Canonical definition](decisions-speech.md#d70--store-unaligned-words-as-a-small-mapping-within-speechanalysisresult)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D70 | Superseded | Superseded by D71 | [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) | Superseded requirement for a separate unaligned-word map is not implemented; PR #76 retains words in D71's single ordered result with absent timings instead ([aligner](../../src/muteinous/infrastructure/inference/wav2vec2.py), [tests](../../tests/unit/infrastructure/inference/test_speech.py)). See [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence); natural-speech timing remains unverified. |

## D71

[Canonical definition](decisions-speech.md#d71--use-one-ordered-recognized-word-sequence-with-paired-optional-timestamps)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D71 | Initial / as applicable | Implemented / unverified | [#18](https://github.com/heaje/muteinous/issues/18) / [PR #33](https://github.com/heaje/muteinous/pull/33); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Single ordered result retains repetitions and unaligned words without D70 mapping; the aligner preserves missing timings rather than fabricating/clamping them. [Pipeline](../../src/muteinous/infrastructure/inference/wav2vec2.py), [tests](../../tests/unit/infrastructure/inference/test_speech.py). CPU synthetic/local runs are partial evidence; natural-speech timing remains unverified. [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence). Validated speech payloads preserve ordered words including absent timings; the bounded Windows real-speech restart/reuse run was accepted under [#159](https://github.com/heaje/muteinous/issues/159) (closed 2026-12-19; [evidence and limits](../verification-evidence.md#issue-159)); scan-only restart/reuse was verified on seven Steam originals (see [#103 evidence](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)). 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#120](https://github.com/heaje/muteinous/issues/120) research/verification pending, no new implementation or verification evidence. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](../speech-boundary-research-2026-12.md)). [PR #136](https://github.com/heaje/muteinous/pull/136) merged offline human-reference qualification tooling/protocol, not completed qualification. #104 remains open; held-out qualification requires frozen criteria and separate authorization, and the private pilot remains provisional. |

## D72

[Canonical definition](decisions-speech.md#d72--explicit-whole-segment-fallback-for-required-unaligned-audio-censorship)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D72 | Initial: refuse-only; approval UI deferred (D159) | In progress | [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#454](https://github.com/heaje/muteinous/issues/454) | Refuse half only. PR #76 does not implement whole-segment fallback or edit authority; speech analysis alone cannot authorize censorship. 2026-12-30 (#454): a ready audio line whose required edit is unaligned is listed as blocked (`LineBlock.UNALIGNED`), and `GameSession.prepare` refuses the whole preparation (`LINES_BLOCKED`) unless that line is excluded under D143 ([prepare](../../src/muteinous/workflow/prepare.py); [test_prepare.py](../../tests/integration/workflow/test_prepare.py) tests the listing, not the prepare-level refusal). Not implemented: the whole-segment fallback, its user approval, segment bounds and eligibility checks, approval persistence, and any presentation. Excluding a line is a user scope choice (D143), not this fallback. No real speech or game run. [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence). |

## D73

[Canonical definition](decisions-speech.md#d73--bind-whole-segment-censorship-approval-to-source-audio-and-scope)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D73 | Initial: refuse-only; approval UI deferred (D159) | No implementation evidence | — | — |

## D74

[Canonical definition](decisions-speech.md#d74--present-unresolved-required-censorship-edits-in-normal-review)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D74 | Initial / as applicable | No implementation evidence | — | — |

## D75

[Canonical definition](decisions-speech.md#d75--prefer-validated-precise-word-level-censorship-over-whole-segment-fallback)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D75 | Initial / as applicable | No implementation evidence | — | — |

## D76

[Canonical definition](decisions-speech.md#d76--consolidate-required-unaligned-words-into-one-segment-level-fallback)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D76 | Initial: refuse-only; approval UI deferred (D159) | No implementation evidence | — | — |

## D77

[Canonical definition](decisions-speech.md#d77--permit-one-bounded-optional-speech-alignment-retry)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D77 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | D178 requires detection/reporting; integration of bounded recovery is conditional on qualification. |

## D78

[Canonical definition](decisions-speech.md#d78--preserve-valid-initial-word-timings-and-fill-only-reliable-gaps)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D78 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | — |

## D79

[Canonical definition](decisions-speech.md#d79--trigger-alignment-retry-only-for-required-unaligned-censorship-edits)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D79 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | — |

## D80

[Canonical definition](decisions-speech.md#d80--cache-alignment-retry-outcomes-by-source-and-effective-configuration)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D80 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | — |

## D81

[Canonical definition](decisions-speech.md#d81--bound-optional-alignment-retries-and-preserve-valid-analysis-on-timeout)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D81 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | — |

## D82

[Canonical definition](decisions-speech.md#d82--allow-explicit-bounded-manual-alignment-retry-after-timeout)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D82 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | — |

## D83

[Canonical definition](decisions-speech.md#d83--keep-manual-timeout-retries-user-driven-and-nonconcurrent-without-a-count-cap)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D83 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | — |

## D84

[Canonical definition](decisions-speech.md#d84--treat-user-cancellation-of-alignment-retry-as-a-distinct-nonfailure-outcome)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D84 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | — |

## D85

[Canonical definition](decisions-speech.md#d85--separate-logical-cancellation-from-physical-provider-concurrency)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D85 | Initial / as applicable; recovery conditional (D178) | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#82](https://github.com/heaje/muteinous/issues/82) / [PR #119](https://github.com/heaje/muteinous/pull/119) | Queue-level only: under the serial queue, a cancelled running job holds the single physical gate until the worker returns (the earlier slot-era claim that it "keeps its slots" is historical and superseded), and late results/reports are rejected ([cancellation tests](../../tests/integration/jobs/test_job_queue_cancellation.py)). Alignment-specific retry policy remains unimplemented; scheduled scan and speech cancellation use the queue. Speech worker cancellation and provider failure join in-flight workers before return ([speech tests](../../tests/integration/plugins/video_games/scanning/test_speech.py)); implemented in [PR #119](https://github.com/heaje/muteinous/pull/119), with independent review and the three CI jobs passed at d5f29dc. Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integration remains open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). Native/OS blocking may delay physical termination. [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. |

## D86

[Canonical definition](decisions-speech.md#d86--allow-one-cancellable-pending-explicit-alignment-retry-while-resources-are-unavailable)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D86 | Initial / as applicable; recovery conditional (D178) | No implementation evidence | — | [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. |

## D144

[Canonical definition](decisions-speech.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D144 | Initial / as applicable | In progress | [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#105](https://github.com/heaje/muteinous/issues/105) / [PR #113](https://github.com/heaje/muteinous/pull/113); [#303](https://github.com/heaje/muteinous/issues/303) / [PR #309](https://github.com/heaje/muteinous/pull/309); [#326](https://github.com/heaje/muteinous/issues/326) / [PR #328](https://github.com/heaje/muteinous/pull/328) ; [#242](https://github.com/heaje/muteinous/issues/242); [PR #417](https://github.com/heaje/muteinous/pull/417); [#458](https://github.com/heaje/muteinous/issues/458) | Pinned model manifest and `ModelStore` implement artifact identity, HTTPS host restriction, exact-set download approval, staged size/SHA-256 verification, offline resolution and separate activation approval ([manifest](../../src/muteinous/infrastructure/inference/manifest.py), [store tests](../../tests/unit/infrastructure/inference/test_inference.py), [guide](../speech-recognition.md#pinned-model-artifacts-and-provenance)). Development assets were verified locally. The [#105 evidence record](../speech-runtime-provenance-evidence.md) ([PR #113](https://github.com/heaje/muteinous/pull/113), 2026-12-05) recomputed the wav2vec2 pin and found the file is FP32 (manifest label corrected to `fp32` by #209). The maintainer [accepted the unknown converted-weights license, converter terms and attribution](decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209) for on-demand download and use, not bundled; native-binary/notice review and the end-user workflow remain outstanding. [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence). D176 extends mandatory verified availability to the context judge; context-model admission and integration remain open. Issue #93 / [PR #107](https://github.com/heaje/muteinous/pull/107) adds research-only context-model evaluation evidence, not implementation or adoption. The #105 [Model delivery note](../speech-runtime-provenance-evidence.md#maintainer-stated-release-scope-and-vc-redistribution-terms-2026-12-10) records the unbundled D144 flow and open Parakeet artifact license/provenance U16; no D144 status change is implied. The 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) leaves #120 research/verification first; #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](../speech-boundary-research-2026-12.md)). [#120](https://github.com/heaje/muteinous/issues/120) owned replacement-specific admission and, until 2026-12-19, U1–U4; the [2026-12-23 ownership amendment](decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210) assigns U1–U4 to #209. The 2026-12-17 amendment removes independent legal review as a gate; the maintainer decides admission/distribution per exact artifact. #105 is closed evidence, not clearance. [#303](https://github.com/heaje/muteinous/issues/303) / [PR #309](https://github.com/heaje/muteinous/pull/309) made a model download stop as soon as it would exceed a file's pinned size: the exceeding chunk is not written, nothing is published and staging is removed ([shared download helpers](../../src/muteinous/infrastructure/downloads.py), [model store](../../src/muteinous/infrastructure/inference/models.py), [store tests](../../tests/unit/infrastructure/inference/test_inference.py), which simulate the HTTPS response). Approval, pinned size and SHA-256 verification, staging and offline reuse are unchanged. Real downloads from the upstream hosts were not verified. [#326](https://github.com/heaje/muteinous/issues/326) / [PR #328](https://github.com/heaje/muteinous/pull/328): a failed removal of the model staging folder no longer replaces the download's failure or cancellation; one warning is logged and the folder is left in place. Verification and publication are unchanged ([model store](../../src/muteinous/infrastructure/inference/models.py), [store tests](../../tests/unit/infrastructure/inference/test_inference.py)). The tests inject the removal failure with a controlled fetch; no real download was exercised. 2026-12-29 #242: the context judge uses this lifecycle through the existing `ModelStore`; `require_judge` never downloads or activates and reports missing, corrupt and incompatible setup ([context_judge.py](../../src/muteinous/infrastructure/inference/context_judge.py), [tests](../../tests/unit/infrastructure/inference/test_context_judge.py): no automatic download, integrity failure and offline reuse, with controlled fetch and inference). A real download of the pinned Phi-4-mini files, and later verification, loading and judging with Python socket connections blocked, were run on one Windows PC ([runtime qualification](../context-model-decision.md#runtime-qualification-242)). No user interface requests approval, the provider cannot observe a declined download, and nothing in the application calls the judge. 2026-12-30 reconciliation: the developer diagnostic command calls the judge ([PR #417]); this supersedes "nothing in the application calls the judge". It does not download models or request approval. 2026-12-30 (#458): the shared [download service](../../src/muteinous/workflow/downloads.py) and [download command](../../src/muteinous/cli/download.py) provide explicit, one-invocation approval for models, and service/command tests ([service tests](../../tests/integration/workflow/test_downloads.py), [command tests](../../tests/integration/cli/test_download.py)) use synthetic files and a fake transport only. This supersedes the statements above that no command requests approval; no UI exists, no real model/tool download was run, and issue #458 remains open. |

## D145

[Canonical definition](decisions-speech.md#d145--require-explicit-approval-for-speech-model-updates-and-user-initiated-reassessment)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D145 | Initial / as applicable | In progress | [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) ; [#242](https://github.com/heaje/muteinous/issues/242); [PR #417](https://github.com/heaje/muteinous/pull/417); [#458](https://github.com/heaje/muteinous/issues/458) | Download approval is distinct from activation; no automatic downloads/updates, offline validation and preservation of existing valid models are implemented ([ModelStore](../../src/muteinous/infrastructure/inference/models.py), [tests](../../tests/unit/infrastructure/inference/test_inference.py)). No user-facing update notification/reassessment workflow or complete production dependency audit; [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence). D176/D180 require explicit approval and separate filtering-input reassessment; context judge remains unimplemented. The 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) leaves #120 research/verification first; #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](../speech-boundary-research-2026-12.md)). [#120](https://github.com/heaje/muteinous/issues/120) owned replacement-specific admission and, until 2026-12-19, U1–U4; current ownership follows the [2026-12-23 amendment](decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210). The maintainer decides admission/distribution per exact artifact; #105 is closed evidence, not clearance. 2026-12-29 #242: the context judge resolves only the explicitly activated revision; another selected model or revision is reported as incompatible and nothing is downloaded or activated for it ([context_judge.py](../../src/muteinous/infrastructure/inference/context_judge.py), [tests](../../tests/unit/infrastructure/inference/test_context_judge.py)). No context-model update, notification or reassessment flow exists. 2026-12-30 reconciliation: "context judge remains unimplemented" above is superseded by the #242 adapter and the diagnostic command ([PR #417]). No context-model update or reassessment flow exists. 2026-12-30 (#458): approval from the [download service](../../src/muteinous/workflow/downloads.py) covers downloading and selecting listed items for one call; synthetic service and command tests ([service tests](../../tests/integration/workflow/test_downloads.py), [command tests](../../tests/integration/cli/test_download.py)) use a fake transport only. There is still no model update or reassessment flow, no screen, and no real download was run. |

