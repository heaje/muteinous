# Language evidence and edit isolation — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-language.md) · [Shared evidence](decision-coverage-evidence.md)

## D51

[Canonical definition](decisions-language.md#d51--english-only-initial-filtering-with-language-extensible-foundations)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D51 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | Assessment distinguishes English from unsupported and marks known unsupported occurrences skipped; the speech job also skips them ([#179](https://github.com/heaje/muteinous/issues/179)), with no edit or Apply integration. See the [guide](../language-assessment.md). |

## D52

[Canonical definition](decisions-language.md#d52--attempt-english-filtering-for-unknown-language-content-with-coverage-warning)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D52 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | Unknown-language occurrences are assessed as attempted with unverified coverage and are never reported as verified English; the speech job analyzes and records them as unverified ([#179](https://github.com/heaje/muteinous/issues/179)). Synthetic tests only ([assessment](../../tests/unit/core/filtering/language/test_language_assessment.py), [speech job](../../tests/integration/plugins/video_games/scanning/test_language_speech.py)). |

## D53

[Canonical definition](decisions-language.md#d53--mixed-language-content-language-handling-per-independently-filterable-occurrence)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D53 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | Assessment is per occurrence (segment); other occurrences in the same asset are assessed independently ([code](../../src/muteinous/core/filtering/language/outcome.py)). |

## D54

[Canonical definition](decisions-language.md#d54--establish-content-language-from-reliable-metadata-plus-cautious-heuristics)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D54 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | D174 clarifies metadata hierarchy and unknown/conflicting evidence. Explicit segment and asset metadata first, then generic path and source-text script heuristics; weak or conflicting evidence stays unknown; segment-scoped evidence overrides asset-scoped by maintainer decision ([2026-12-10 amendment](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96)). Heuristics are qualified only on synthetic fixtures, not real installations ([guide](../language-assessment.md)); follow-up [#153](https://github.com/heaje/muteinous/issues/153). The `jp` rule is tested with synthetic fixtures only and is unqualified ([amendment](decisions-amendments-december.md#amendment-2026-12-23-treat-a-jp-directory-as-japanese-153)). |

## D55

[Canonical definition](decisions-language.md#d55--safely-isolate-english-portions-within-a-known-mixed-language-occurrence)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D55 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148); [#243](https://github.com/heaje/muteinous/issues/243); [#250](https://github.com/heaje/muteinous/issues/250); [PR #420](https://github.com/heaje/muteinous/pull/420) | D174 requires mixed-language isolation across the entire actual edit including padding, fades and sample rounding. Only explicitly tagged English portions are eligible; the guard covers padding, fades and outward frame rounding. Checked against the real PCM editor ([integration test](../../tests/integration/filtering/test_language_isolation_edit.py)); the final planned-edit boundary check remains with M3.8. 2026-12-28 (#243): the final planned extent is checked with `EditGuard` in [audio_edits.py](../../src/muteinous/core/filtering/audio_edits.py) before application by [pcm.py](../../src/muteinous/core/audio/pcm.py); tests are [audio edit unit tests](../../tests/unit/core/filtering/test_audio_edits.py), [planning integration tests](../../tests/integration/filtering/test_audio_edit_planning.py) and [PCM tests](../../tests/unit/core/audio/test_pcm.py). Synthetic tests only; no application caller, no real audio/listening, and no actual application-level language isolation or qualification. 2026-12-28 [amendment](decisions-amendments-december.md#amendment-2026-12-28-mixed-language-isolation-is-independent-per-modality-d55): the maintainer's answer to a D55 question in PR #338; only the side that cannot be safely isolated is skipped, the other side's edits still apply, and the line is still reported as incomplete coverage. #250 combines audio and native-text plans independently per the amendment. No application caller, runnable demonstration (#102), UI, real provider or source-byte verification, real audio/listening, model, game data or native text reader; synthetic only. 2026-12-30 reconciliation: since [PR #420] the developer diagnostic command calls this planning and the preview service; this supersedes "no application caller, runnable demonstration" above for audio. No native text reader, listening check or game data. |

## D56

[Canonical definition](decisions-language.md#d56--per-content-language-coverage-summary-with-optional-occurrence-details)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D56 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | Per-status coverage counts with optional per-segment identifiers and no source text ([code](../../src/muteinous/core/filtering/language/outcome.py)); the #249 coverage report consumes `LanguageCoverage` but adds no persistence or presentation. |

## D57

[Canonical definition](decisions-language.md#d57--language-coverage-warnings-do-not-block-otherwise-safe-installation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D57 | Initial / as applicable | In progress | [#454](https://github.com/heaje/muteinous/issues/454) | The #454 scope listing in [prepare](../../src/muteinous/workflow/prepare.py) returns language warnings that do not block: unverified coverage (`LANGUAGE_UNVERIFIED`) and lines left out by language rules (`LEFT_BY_LANGUAGE`), with unreadable files listed separately. [Tests](../../tests/integration/workflow/test_prepare.py) check that unverified language is a warning rather than a block, and that unsupported language without an audio plan is warned. The prepared result carries these warnings, but there is no install-time presentation, final wording or UI, and no real language data is verified. Stale language assessments still block (D60), and failed required edits still block (D24). |

## D58

[Canonical definition](decisions-language.md#d58--shared-language-interpretation-with-optional-content-plugin-evidence)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D58 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | Shared interpretation lives in core; plugin evidence enters only as caller-supplied mappings and no plugin currently produces hints ([guide](../language-assessment.md)). |

## D59

[Canonical definition](decisions-language.md#d59--outdate-installed-filtering-when-effective-language-assessment-alters-coverage-or-edits)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D59 | Initial / as applicable | In progress | [#248](https://github.com/heaje/muteinous/issues/248); [#386](https://github.com/heaje/muteinous/issues/386); [PR #426](https://github.com/heaje/muteinous/pull/426) ; [#456](https://github.com/heaje/muteinous/issues/456)| 2026-12-28 #248: effective language outcomes, including D55 target-level skip coverage, participate in the edit basis with audio/text eligibility fingerprinted per modality ([outcome.py](../../src/muteinous/core/filtering/language/outcome.py), [reevaluation.py](../../src/muteinous/core/filtering/reevaluation.py), [test_reevaluation.py](../../tests/unit/core/filtering/test_reevaluation.py)). Synthetic tests only; no application caller or installed-filtering outdated marking is implemented or verified. 2026-12-30 reconciliation: the developer diagnostic command saves and compares the edit basis ([PR #426]); this supersedes "no application caller". Installed-filtering outdated marking remains unimplemented ([#386]).  2026-12-30 (#456): `GameSession.installed_outdated` compares the manifest edit basis, including language outcome, during explicit verify; synthetic workflow/CLI tests cover this path. This supersedes the earlier statement that installed-filtering outdated comparison is unimplemented, but nothing marks it automatically. No real installation or UI verification.|

## D60

[Canonical definition](decisions-language.md#d60--reject-prepared-installation-outputs-with-stale-effective-language-assessments)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D60 | Initial / as applicable | In progress | [#248](https://github.com/heaje/muteinous/issues/248); [#454](https://github.com/heaje/muteinous/issues/454) ; [#456](https://github.com/heaje/muteinous/issues/456)| 2026-12-28 #248: `stale_reasons` exposes effective-language and edit-outcome rejection reasons ([reevaluation.py](../../src/muteinous/core/filtering/reevaluation.py), [test_reevaluation.py](../../tests/unit/core/filtering/test_reevaluation.py)). 2026-12-30 (#454): `GameSession.prepare` produces prepared output and refuses a stale review (`STALE`) before writing; `check_prepared` reports the language reason after preparation, and `compare_current` reports it for a changed language assessment ([test_prepare.py](../../tests/integration/workflow/test_prepare.py)). The prepare-level refusal is tested for the audio reason, not the language reason. Synthetic only; no command or UI, and `Installer.apply` does not check freshness itself.  2026-12-30 (#456): the CLI invokes `check_prepared` immediately before apply; synthetic CLI tests cover the command path. This supersedes the statement above that no command exists and that `Installer.apply` is not preceded by a freshness check in production. Other callers still have no command-level final check; real-game behavior/UI remain unverified.|

## D61

[Canonical definition](decisions-language.md#d61--existing-scan-metadata-and-compact-effective-language-outcome-fingerprints)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D61 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148); [#248](https://github.com/heaje/muteinous/issues/248); [#454](https://github.com/heaje/muteinous/issues/454) ; [#456](https://github.com/heaje/muteinous/issues/456)| An outcome fingerprint is computed per assessment. 2026-12-30 (#454): the language-outcome fingerprint is carried in the edit basis, compared for prepared output (`stale_reasons`, see D60), and written to each installation manifest with `language_rules` from the plan basis ([installer](../../src/muteinous/infrastructure/installation/installer.py)); manifest tests cover only the schema. No installed-output check reads it back, and outdated marking is not implemented (#386). 2026-12-28 #248 adds an effective fingerprint for skipped segments and persists it in the separate edit-basis record ([outcome.py](../../src/muteinous/core/filtering/language/outcome.py), [edit_basis_payloads.py](../../src/muteinous/infrastructure/storage/edit_basis_payloads.py), [test_edit_basis_persistence.py](../../tests/integration/test_edit_basis_persistence.py)); this supersedes the persistence gap only, not prepared/installed-output comparison. Synthetic tests only; installed-output comparison is not implemented or verified; the manifest write and prepared-output comparison are synthetic only.  2026-12-30 (#456): version-2 manifest records language rules/outcome basis, and explicit verify reads and compares the basis through `installed_outdated`; synthetic manifest and installed-state tests cover serialization/comparison. This supersedes the earlier statement that installed-output comparison is not implemented. There is no automatic marking, real-game verification or UI.|

## D62

[Canonical definition](decisions-language.md#d62--reassess-affected-language-outcomes-when-evidence-or-interpretation-rules-change)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D62 | Initial / as applicable | No implementation evidence | — | — |

## D63

[Canonical definition](decisions-language.md#d63--small-effective-language-interpretation-rules-signature-for-reassessment)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D63 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148); [#248](https://github.com/heaje/muteinous/issues/248); [PR #426](https://github.com/heaje/muteinous/pull/426) | A rules signature is computed and kept separate from the outcome fingerprint; it is not yet persisted or used to trigger reassessment. 2026-12-28 #248 persists it in the edit basis and exposes `language_reassessment_needed`; signature change alone is not stale ([reevaluation.py](../../src/muteinous/core/filtering/reevaluation.py), [test_reevaluation.py](../../tests/unit/core/filtering/test_reevaluation.py)); this supersedes the persistence/reassessment gap in the core contract only. Synthetic only; no application caller or speech-result verdict refresh is implemented or verified. 2026-12-30 reconciliation: the developer diagnostic command saves the edit basis, including the rules signature ([PR #426]), but nothing in the application calls `language_reassessment_needed`. |

## D64

[Canonical definition](decisions-language.md#d64--optional-language-hints-as-small-asset--or-segment-scoped-scan-mappings)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D64 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148) | Evidence is accepted as plain asset- and segment-scoped mappings, with `LanguagePortion` as the single value type for portions, persisted in scan metadata and retained only for unchanged source fingerprints ([#179](https://github.com/heaje/muteinous/issues/179), [tests](../../tests/integration/plugins/video_games/scanning/test_language_speech.py)). Hint precedence, the portion value type and tag classification are recorded in the [2026-12-10 amendment](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96). |

## D65

[Canonical definition](decisions-language.md#d65--deterministic-per-segment-effective-language-outcome-fingerprints)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D65 | Initial / as applicable | In progress | [#96](https://github.com/heaje/muteinous/issues/96) / [PR #148](https://github.com/heaje/muteinous/pull/148); [#248](https://github.com/heaje/muteinous/issues/248); [PR #426](https://github.com/heaje/muteinous/pull/426) | Canonical JSON with integer coordinates and string status fields, sorted by segment identifier and hashed with SHA-256: audio ranges as frames plus sample rate, text ranges as code points. Encoding choices await maintainer review ([guide](../language-assessment.md)). 2026-12-28 #248 adds effective skipped-coverage fingerprinting in [outcome.py](../../src/muteinous/core/filtering/language/outcome.py), tested synthetically in [test_reevaluation.py](../../tests/unit/core/filtering/test_reevaluation.py); no application caller or manifest/prepared-output integration is implemented or verified. 2026-12-30 reconciliation: the developer diagnostic command saves and compares the edit basis, which includes the effective language fingerprint ([PR #426]); this supersedes "no application caller" for that record only. No manifest or prepared-output integration. |

