# Audio timing, censorship and settings — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-audio-editing.md) · [Shared evidence](decision-coverage-evidence.md)

## D32

[Canonical definition](decisions-audio-editing.md#d32--floating-point-seconds-for-segment-relative-word-timings)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D32 | Initial / as applicable | In progress | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#18](https://github.com/heaje/muteinous/issues/18) / [PR #33](https://github.com/heaje/muteinous/pull/33) | Float seconds accepted by PCM editor (#19 / [PR #27](https://github.com/heaje/muteinous/pull/27)); [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py), reported Windows and earlier WSL evidence with macOS/remote outstanding. Speech word intervals use paired finite float seconds, half-open and duration-bounded; actual decoded-duration provenance and native mapping remain integration obligations. [speech model](../../src/muteinous/models/speech.py); [speech tests](../../tests/unit/models/test_speech.py); [final independent re-review](https://github.com/heaje/muteinous/pull/33#issuecomment-7180968665). Reported locked Windows 559 full / 521 portable tests; independently reproduced 38 focused tests in an unlocked Linux subset. Current M1 CI evidence and limits: see note above; nonportable platform tests and integration remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

## D33

[Canonical definition](decisions-audio-editing.md#d33--round-audio-censorship-boundaries-outward-to-whole-sample-frames)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D33 | Initial / as applicable | Implemented / unverified | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#243](https://github.com/heaje/muteinous/issues/243) | Outward frame rounding, including exact segment end. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)). 2026-12-28 (#243): final planned cuts and outward PCM application are in [audio_edits.py](../../src/muteinous/core/filtering/audio_edits.py) and [pcm.py](../../src/muteinous/core/audio/pcm.py); see [audio edit unit tests](../../tests/unit/core/filtering/test_audio_edits.py), [planning integration tests](../../tests/integration/filtering/test_audio_edit_planning.py) and [PCM tests](../../tests/unit/core/audio/test_pcm.py). Synthetic tests only; no application caller, real audio or listening, and no alignment qualification. |

## D34

[Canonical definition](decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D34 | Initial / as applicable | In progress | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#94](https://github.com/heaje/muteinous/issues/94) / [PR #146](https://github.com/heaje/muteinous/pull/146); [#243](https://github.com/heaje/muteinous/issues/243) | Configurable before/after margins at editor boundary; the persisted global/per-content setting is modeled and validated by [PR #146](https://github.com/heaje/muteinous/pull/146), while consumption by shared edit planning (#99) and application wiring remain open; defaults/ranges are provisional. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)). 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#124](https://github.com/heaje/muteinous/issues/124) research/verification pending, no new implementation or verification evidence. 2026-12-22 [neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99): maintainer design decision for the future censoring step only; not implemented, with no implementation or verification evidence. 2026-12-22 [end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124): #124 research ended with no pass mark, qualification, implementation or verification evidence. 2026-12-28 (#243): configurable margins are consumed for core plans in [audio_edits.py](../../src/muteinous/core/filtering/audio_edits.py), applied by [pcm.py](../../src/muteinous/core/audio/pcm.py), with [audio edit unit tests](../../tests/unit/core/filtering/test_audio_edits.py), [planning integration tests](../../tests/integration/filtering/test_audio_edit_planning.py) and [PCM tests](../../tests/unit/core/audio/test_pcm.py). Synthetic tests only; no application caller or real-audio/listening verification; settings defaults and ranges remain unqualified. |

## D35

[Canonical definition](decisions-audio-editing.md#d35--limit-audio-censorship-safety-margins-to-segment-boundaries)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D35 | Initial / as applicable | Implemented / unverified | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#243](https://github.com/heaje/muteinous/issues/243) | Margins clamped to segment boundaries. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)). 2026-12-07 [interview amendment](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): [#124](https://github.com/heaje/muteinous/issues/124) research/verification pending, no new implementation or verification evidence. 2026-12-22 [neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99): maintainer design decision for the future censoring step only; not implemented, with no implementation or verification evidence. 2026-12-22 [end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124): #124 research ended with no pass mark, qualification, implementation or verification evidence. 2026-12-28 (#243): planned margins clip to the segment under D35 in [audio_edits.py](../../src/muteinous/core/filtering/audio_edits.py) and apply through [pcm.py](../../src/muteinous/core/audio/pcm.py); see [audio edit unit tests](../../tests/unit/core/filtering/test_audio_edits.py), [planning integration tests](../../tests/integration/filtering/test_audio_edit_planning.py) and [PCM tests](../../tests/unit/core/audio/test_pcm.py). Synthetic tests only; no application caller or real-audio/listening verification; no native integration. |

## D36

[Canonical definition](decisions-audio-editing.md#d36--merge-overlapping-or-touching-audio-censorship-intervals-before-pcm-editing)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D36 | Initial / as applicable | Implemented / unverified | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#243](https://github.com/heaje/muteinous/issues/243) | Touching/overlapping ranges merged before rounding; rounded overlaps coalesced. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)). 2026-12-28 (#243): overlap joining before one margin application and touching-cut merging are planned in [audio_edits.py](../../src/muteinous/core/filtering/audio_edits.py), applied via [pcm.py](../../src/muteinous/core/audio/pcm.py), with [audio edit unit tests](../../tests/unit/core/filtering/test_audio_edits.py), [planning integration tests](../../tests/integration/filtering/test_audio_edit_planning.py) and [PCM tests](../../tests/unit/core/audio/test_pcm.py). Synthetic tests only; no application caller, real audio or listening; overlapping/adjacent rendered audio and native application integration are unverified. |

## D37

[Canonical definition](decisions-audio-editing.md#d37--one-user-configurable-fade-duration-for-audio-censorship-transitions)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D37 | Initial / as applicable | In progress | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#94](https://github.com/heaje/muteinous/issues/94) / [PR #146](https://github.com/heaje/muteinous/pull/146) | Fade duration accepted by editor; the persisted global/per-content setting is modeled and validated by [PR #146](https://github.com/heaje/muteinous/pull/146), while consumption by shared edit planning (#99) and application wiring remain open; defaults/ranges are provisional. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

## D38

[Canonical definition](decisions-audio-editing.md#d38--place-censorship-fades-only-within-available-safety-margin-regions)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D38 | Initial / as applicable | Implemented / unverified | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#243](https://github.com/heaje/muteinous/issues/243) | Fades limited to available outer safety margins. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)). 2026-12-22 [neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99): maintainer design decision for the future censoring step only; not implemented, with no implementation or verification evidence. 2026-12-22 [end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124): #124 research ended with no pass mark, qualification, implementation or verification evidence. 2026-12-28 (#243): planned fades remain in available padding in [audio_edits.py](../../src/muteinous/core/filtering/audio_edits.py) and are applied by [pcm.py](../../src/muteinous/core/audio/pcm.py); see [audio edit unit tests](../../tests/unit/core/filtering/test_audio_edits.py), [planning integration tests](../../tests/integration/filtering/test_audio_edit_planning.py) and [PCM tests](../../tests/unit/core/audio/test_pcm.py). Synthetic tests only; no application caller, real audio or listening, and no style/fidelity qualification. |

## D39

[Canonical definition](decisions-audio-editing.md#d39--three-selectable-fade-curves-cosine-by-default)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D39 | Initial / as applicable | In progress | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#94](https://github.com/heaje/muteinous/issues/94) / [PR #146](https://github.com/heaje/muteinous/pull/146) | Linear/cosine/equal-power curves; cosine default; the persisted global/per-content setting is modeled and validated by [PR #146](https://github.com/heaje/muteinous/pull/146), while consumption by shared edit planning (#99) and application wiring remain open; defaults/ranges are provisional. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

## D40

[Canonical definition](decisions-audio-editing.md#d40--global-audio-censorship-defaults-with-optional-per-content-overrides)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D40 | Initial / as applicable | In progress | [#94](https://github.com/heaje/muteinous/issues/94) / [PR #146](https://github.com/heaje/muteinous/pull/146) | Global defaults with optional per-content overrides for margins, fade and curve are implemented in the config service ([settings.py](../../src/muteinous/core/filtering/settings.py), [censorship_settings.py](../../src/muteinous/infrastructure/persistence/censorship_settings.py)) and covered by [configuration tests](../../tests/unit/core/filtering/test_configuration.py) and [persistence tests](../../tests/unit/infrastructure/test_censorship_settings.py). No application/UI wiring, edit-planning consumption (#99), prepared-plan or installed-content comparison, or outdated marking (#100); defaults/ranges are provisional and unqualified. |

## D41

[Canonical definition](decisions-audio-editing.md#d41--per-setting-inheritance-for-content-specific-audio-configuration)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D41 | Initial / as applicable | In progress | [#94](https://github.com/heaje/muteinous/issues/94) / [PR #146](https://github.com/heaje/muteinous/pull/146) | Per-setting inheritance is implemented and unit tested: unspecified content settings inherit the current global value, and customizing one setting does not freeze others ([effective.py](../../src/muteinous/core/filtering/effective.py), [settings.py](../../src/muteinous/core/filtering/settings.py), [configuration tests](../../tests/unit/core/filtering/test_configuration.py), [persistence tests](../../tests/unit/infrastructure/test_censorship_settings.py)). Effective-value validation exists; prepared-plan handling remains unimplemented. No application/UI wiring, edit-planning consumption (#99), prepared-plan or installed-content comparison, or outdated marking (#100); defaults/ranges are provisional and unqualified. |

## D42

[Canonical definition](decisions-audio-editing.md#d42--explicit-reapplication-when-effective-audio-censorship-settings-change)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D42 | Initial / as applicable; contextual overrides included (D176); other occurrence choices deferred (D159) | In progress | [#248](https://github.com/heaje/muteinous/issues/248) | See D180 for distinct filtering-input signature and actual-edit-outcome fingerprint; D181 governs reevaluation. PR #146 supplies effective configuration and policy fingerprints as prerequisites only; #100 still owns filtering-input/outcome comparison and selective reevaluation, not demonstrated by settings tests. Synthetic tests only; no application outdated-marking or installation integration is implemented or verified. 2026-12-28 #248: the core compares effective audio settings only while audio censorship is enabled; enabling/disabling is detected, and enabled-setting changes remain stale even if cuts are identical ([reevaluation.py](../../src/muteinous/core/filtering/reevaluation.py), [test_reevaluation.py](../../tests/unit/core/filtering/test_reevaluation.py)). This supersedes the core audio-settings comparison gap only. 2026-12-29 (#354): beep tone settings affect the beep audio fingerprint and edit digest only ([effective.py](../../src/muteinous/core/filtering/effective.py), [reevaluation.py](../../src/muteinous/core/filtering/reevaluation.py), [test_reevaluation.py](../../tests/unit/core/filtering/test_reevaluation.py)); synthetic tests only, no application caller, real audio/listening, beep qualification/selectability, or real low-rate game audio verified. |

## D43

[Canonical definition](decisions-audio-editing.md#d43--persist-effective-audio-settings-snapshots-in-installation-recovery-metadata)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D43 | Initial / as applicable | No implementation evidence | — | — |

## D44

[Canonical definition](decisions-audio-editing.md#d44--reject-prepared-filtered-assets-when-effective-audio-settings-become-stale)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D44 | Initial / as applicable | In progress | [#248](https://github.com/heaje/muteinous/issues/248) | D180/D181 clarify effective-edit equivalence and selective reevaluation; no prepared-plan integration evidence yet. PR #146 supplies effective configuration and policy fingerprints as prerequisites only; #100 still owns filtering-input/outcome comparison and selective reevaluation, not demonstrated by settings tests. 2026-12-28 #248 adds the core stale-reason contract ([reevaluation.py](../../src/muteinous/core/filtering/reevaluation.py), [test_reevaluation.py](../../tests/unit/core/filtering/test_reevaluation.py)); this supersedes the prior core comparison gap only. Rejecting prepared output is not implemented or verified. |

## D45

[Canonical definition](decisions-audio-editing.md#d45--reuse-valid-scan-and-speech-analysis-results-when-censorship-settings-change)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D45 | Initial / as applicable | In progress | [#248](https://github.com/heaje/muteinous/issues/248) | D180/D181 add filtering-result reuse and selective reevaluation requirements. PR #146 supplies effective configuration and policy fingerprints as prerequisites only; #100 still owns filtering-input/outcome comparison and selective reevaluation, not demonstrated by settings tests. 2026-12-28 #248 adds inference-free recalculation over existing reusable filtering results ([reevaluation.py](../../src/muteinous/core/filtering/reevaluation.py), [test_reevaluation.py](../../tests/unit/core/filtering/test_reevaluation.py)); this supersedes the prior selective-reevaluation gap for the core contract only. Synthetic only; application wiring and installed/prepared-output handling are not implemented or verified. |

