# Technology, occurrence identity and analysis records — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-identity.md) · [Shared evidence](decision-coverage-evidence.md)

## D25

[Canonical definition](decisions-identity.md#d25--python-first-with-replaceable-compiled-components)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D25 | Initial / as applicable | In progress | [#2](https://github.com/heaje/muteinous/issues/2) / [PR #3](https://github.com/heaje/muteinous/pull/3); [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [PR #117](https://github.com/heaje/muteinous/pull/117) | Python-first single installable package; narrow [lossless storage protocol](../../src/muteinous/core/audio/storage.py), shared PCM editor, built-in format contract and [explicit aligner backend seam](../../src/muteinous/infrastructure/inference/pipeline.py) are concrete replacement boundaries. Native dependencies are used by pinned CPU recognizer/aligner and BLAKE3 fingerprinting. [Scratch injection/round-trip tests](../../tests/integration/test_audio_scratch.py) and [backend planning tests](../../tests/unit/infrastructure/inference/test_pipeline.py) exercise specific seams, not a general proof that compiled replacements are interchangeable. Compiled replacement parity, production native reconstruction and packaging qualification remain separate. |

## D26

[Canonical definition](decisions-identity.md#d26--segment-represents-any-independently-filterable-occurrence)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D26 | Initial / as applicable | In progress | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80) | Identity-only occurrence representation; standalone AST/WAV occurrence discovery is implemented; container/other-format coverage remains open. [Model tests](../../tests/unit/models/); Earlier local results are historical. Current M1 CI evidence and limits: see note above; see [current evidence and limits](../../.agents/current-state.md#deferred-verification). See [scan identity](../scanning.md#explicit-scheduled-scan-boundary); broader qualification remains open. |

## D27

[Canonical definition](decisions-identity.md#d27--keep-segment-as-an-identity-only-class)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D27 | Initial / as applicable | Implemented / unverified | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24) | Frozen slotted identity-only Segment; opaque IDs. [Model tests](../../tests/unit/models/); Earlier local results are historical. Current M1 CI evidence and limits: see note above; see [current evidence and limits](../../.agents/current-state.md#deferred-verification). |

## D28

[Canonical definition](decisions-identity.md#d28--segment-identifiers-are-scoped-to-a-content-item)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D28 | Initial / as applicable | Implemented / unverified | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24) | SegmentKey combines content and segment identity; caller supplies content context. [Model tests](../../tests/unit/models/); Earlier local results are historical. Current M1 CI evidence and limits: see note above; see [current evidence and limits](../../.agents/current-state.md#deferred-verification). |

## D29

[Canonical definition](decisions-identity.md#d29--content-ids-identify-compatible-occurrence-namespaces)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D29 | Initial / as applicable | In progress | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Content identity namespace represented; compatibility derivation and installation validity remain open. PR #67 allocates a provisional opaque namespace per verified original-source context; #55 durably restores that allocation only for a caller-verified same context through [namespace persistence](../../src/muteinous/infrastructure/storage/scan_persistence.py). Synthetic namespace/persistence tests and bounded real scan-only evidence; cross-context compatibility remains open ([#68](https://github.com/heaje/muteinous/issues/68)); real installation validity and D15 original/backup resolution remain open. See [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence) and [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). PR #135 verified namespace retention and independent-scan agreement on seven Steam originals, not cross-installation identity equivalence. |

## D30

[Canonical definition](decisions-identity.md#d30--scan-scoped-mapping-for-exact-source-backed-text)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D30 | Initial / as applicable | In progress | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24) | SourceTexts mapping distinguishes missing and empty and preserves exact text; actual scan population remains open. [Model tests](../../tests/unit/models/); Earlier local results are historical. Current M1 CI evidence and limits: see note above; see [current evidence and limits](../../.agents/current-state.md#deferred-verification). |

## D31

[Canonical definition](decisions-identity.md#d31--one-immutable-speechanalysisresult-per-speech-segment)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D31 | Initial / as applicable | Implemented / unverified | [#18](https://github.com/heaje/muteinous/issues/18) / [PR #33](https://github.com/heaje/muteinous/pull/33); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Immutable SegmentKey-associated speech result with original transcript and ordered words, no source/cache/processing metadata; provider and persistence metadata remain separate from the immutable speech model. [speech model](../../src/muteinous/models/speech.py); [speech tests](../../tests/unit/models/test_speech.py); [final independent re-review](https://github.com/heaje/muteinous/pull/33#issuecomment-7180968665). Reported locked Windows 559 full / 521 portable tests; independently reproduced 38 focused tests in an unlocked Linux subset. Current M1 CI evidence and limits: see note above; nonportable platform tests and downstream integration remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification)). The ordered speech model is populated by local recognition/alignment and validated on bundle reload; natural-speech timing remains unverified. The bounded Windows real-speech restart/reuse run was accepted under [#159](https://github.com/heaje/muteinous/issues/159) (closed 2026-12-19; [evidence and limits](../verification-evidence.md#issue-159)); scan-only restart/reuse was verified on seven Steam originals (see [#103 evidence](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)). |

