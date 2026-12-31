# Native content, installation and source boundaries — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-native-boundaries.md) · [Shared evidence](decision-coverage-evidence.md)

## D01

[Canonical definition](decisions-native-boundaries.md#d01--simpler-installation-recovery)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D01 | Initial / as applicable | In progress | [#452](https://github.com/heaje/muteinous/issues/452) / [PR #480](https://github.com/heaje/muteinous/pull/480) | The shared installer saves and verifies originals before game-folder writes, durably records its manifest, and restores only bytes it installed; interruption and restore cases are covered by [apply](../../tests/integration/installation/test_apply.py), [interruption](../../tests/integration/installation/test_interruption.py), and [restore](../../tests/integration/installation/test_restore.py) tests. No command/UI caller or real installation/game run; power-loss durability is not tested. |

## D02

[Canonical definition](decisions-native-boundaries.md#d02--shared-installation-authority)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D02 | Initial / as applicable | In progress | [#452](https://github.com/heaje/muteinous/issues/452) / [PR #480](https://github.com/heaje/muteinous/pull/480); [#453](https://github.com/heaje/muteinous/issues/453) / [PR #483](https://github.com/heaje/muteinous/pull/483) | Shared installation infrastructure owns plan validation, managed writes, restore, and apply/restore guards; synthetic [apply](../../tests/integration/installation/test_apply.py), [restore](../../tests/integration/installation/test_restore.py), and [guard](../../tests/integration/installation/test_guards.py) tests cover those paths. Plugin-to-installer production caller and UI/command do not exist yet; no real game or installation run. |

## D03

[Canonical definition](decisions-native-boundaries.md#d03--minimal-plugin-contract-with-optional-capabilities)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D03 | Initial / as applicable | In progress | [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80) | Maintainer-approved M2 planning decision (2026-11-26): define the minimal scan contract with the first real reader, not up front. PR #67 grows content-neutral scan types and an internal audio-format contract; PR #80 adds WAV to the explicit built-in reader list without creating a public plugin SDK. Synthetic AST/WAV reader and scan tests: [AST](../../tests/unit/plugins/video_games/formats/audio/test_ast.py), [WAV](../../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py), [scan integration](../../tests/integration/plugins/video_games/scanning/test_scan.py). Real WAV scan evidence and limits: [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence). The game-audio readers ([PR #233](https://github.com/heaje/muteinous/pull/233), [PR #251](https://github.com/heaje/muteinous/pull/251), [PR #252](https://github.com/heaje/muteinous/pull/252), [PR #263](https://github.com/heaje/muteinous/pull/263), [PR #265](https://github.com/heaje/muteinous/pull/265)) and archive and bundle readers ([PR #264](https://github.com/heaje/muteinous/pull/264), [PR #268](https://github.com/heaje/muteinous/pull/268), [PR #280](https://github.com/heaje/muteinous/pull/280), [PR #283](https://github.com/heaje/muteinous/pull/283), [PR #293](https://github.com/heaje/muteinous/pull/293), [PR #295](https://github.com/heaje/muteinous/pull/295)) grow the same internal audio-format contract; there is still no public plugin SDK; [shared evidence](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295). |

## D04

[Canonical definition](decisions-native-boundaries.md#d04--content-neutral-segment)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D04 | Initial / as applicable | In progress | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24) | Content-neutral Segment and models stdlib dependency boundary; no discovery/adapter capability. [Model tests](../../tests/unit/models/); Earlier local results are historical. Current M1 CI evidence and limits: see note above; see [current evidence and limits](../../.agents/current-state.md#deferred-verification). |

## D05

[Canonical definition](decisions-native-boundaries.md#d05--strict-audio-fidelity-and-engine-compatibility)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D05 | Initial / as applicable | In progress | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#450](https://github.com/heaje/muteinous/issues/450) / [PR #478](https://github.com/heaje/muteinous/pull/478) | Shared PCM editor preserves supported representations and unaffected frames; [write_censored_wav](../../src/muteinous/plugins/video_games/formats/audio/wav_writer.py) verifies synthetic loose PCM WAV output and preserves non-edited bytes ([writer tests](../../tests/unit/plugins/video_games/formats/audio/test_wav_writer.py)). No caller yet and no game-loader acceptance or real audio/install verified. Native integration/compatibility remains open. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); earlier AST/Ogg and CI limits remain as recorded. |

## D06

[Canonical definition](decisions-native-boundaries.md#d06--bounded-temporary-wav-workflow)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D06 | Initial / as applicable | In progress | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27) | Narrow replaceable storage protocol, bounded WAV scratch and [benchmark](../audio-storage.md); broader job integration and native tool capability not established. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)).  [#20](https://github.com/heaje/muteinous/issues/20) / [retained branch checkpoint `ccaf315`](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda): Real lossless WAVE working storage used in both isolated specimens; no production native integration or additional backend claim. [AST](../../.agents/findings/ast-pcm-roundtrip.md), [Vorbis](../../.agents/findings/vorbis-lossy-roundtrip.md), [verification handoff](https://github.com/heaje/muteinous/blob/ccaf315096509037e3784f1d73dca0d25841fdda/.agents/handoffs/issue-20.md). Native hosted AST reruns on 2026-11-28 again exercised isolated real WAVE scratch/storage; [verification PR](https://github.com/heaje/muteinous/pull/61). 2026-12-28 (#245): scratch reader and preview original expose bounded frame-range reads, used by reversal; synthetic tests only, no application caller. |

## D07

[Canonical definition](decisions-native-boundaries.md#d07--plugin-owned-native-asset-grouping)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D07 | Initial / as applicable | No implementation evidence | [#20](https://github.com/heaje/muteinous/issues/20) / [retained branch checkpoint `ccaf315`](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda) | Synthetic grouping, one rebuild per affected asset and untouched exclusion demonstrated; production adapter grouping not implemented. [AST](../../.agents/findings/ast-pcm-roundtrip.md), [Vorbis](../../.agents/findings/vorbis-lossy-roundtrip.md), [verification handoff](https://github.com/heaje/muteinous/blob/ccaf315096509037e3784f1d73dca0d25841fdda/.agents/handoffs/issue-20.md). Native hosted AST reruns on 2026-11-28 reconfirmed this synthetic behavior; [verification PR](https://github.com/heaje/muteinous/pull/61). |

## D08

[Canonical definition](decisions-native-boundaries.md#d08--plugin-coordinates-reconstruction-shared-audio-functions-perform-censorship)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D08 | Initial / as applicable | In progress | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#450](https://github.com/heaje/muteinous/issues/450) / [PR #478](https://github.com/heaje/muteinous/pull/478) | Shared PCM editing is used by [write_censored_wav](../../src/muteinous/plugins/video_games/formats/audio/wav_writer.py) to create and validate staged loose WAV output; synthetic writer coverage is in [test_wav_writer.py](../../tests/unit/plugins/video_games/formats/audio/test_wav_writer.py). No caller or game acceptance; native/reconstruction consumers and the production plugin contract remain open. |

## D09

[Canonical definition](decisions-native-boundaries.md#d09--core-passes-concrete-editing-instructions)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D09 | Initial / as applicable | In progress | [#244](https://github.com/heaje/muteinous/issues/244) | D176 narrows D159's review deferral; D177 specifies separate concrete audio/native-text instructions.  2026-12-28 #244: segment-keyed native-text planning and language/style handling are implemented in [text_edits.py](../../src/muteinous/core/filtering/text_edits.py), tested in [test_text_edits.py](../../tests/unit/core/filtering/test_text_edits.py). Tests are synthetic. No caller, native reader, or native reconstruction is verified.|

## D10

[Canonical definition](decisions-native-boundaries.md#d10--reject-edits-when-scanned-source-content-changes)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D10 | Initial / as applicable | In progress | [#17](https://github.com/heaje/muteinous/issues/17) / [PR #38](https://github.com/heaje/muteinous/pull/38); [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#272](https://github.com/heaje/muteinous/issues/272) / [PR #330](https://github.com/heaje/muteinous/pull/330) | Deterministic BLAKE3 content fingerprints and `require_source_validity` stale-source refusal, as a shared foundation: the caller must already have established unmodified originals (D14-D15 deferred to M4), and edit-preparation and installation integration do not exist yet. [Source validity](../source-validity.md); [fingerprint](../../tests/unit/infrastructure/sources/test_fingerprints.py), [validity](../../tests/unit/infrastructure/sources/test_validity.py) and [integration](../../tests/integration/test_source_validity.py) tests. Windows `task check` and tests re-run on main `6f057f5` (570 full / 524 portable passed, CPython 3.14.10, locked); PR #43 CI ran full Windows and marked Linux/macOS subsets on a tree-equivalent synthetic merge. Four exact-main release preflights also ran full Windows (574) and portable Linux/macOS (530 each), but not as PR-event required checks. Linux/macOS ran one marked fingerprint determinism/algorithm-distinction test and one marked validity test; remaining fingerprint/validity tests ran only on Windows. Merged PR #46 records warm-cache Windows/WSL2 chunk sweeps and a clean advisory recheck; cold-cache/native Linux/macOS benchmark work remains open ([evidence](../../.agents/current-state.md#deferred-verification)). [Approved amendment](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity); BLAKE3 approved 2026-11-25 on [PR #34](https://github.com/heaje/muteinous/pull/34) benchmark evidence. [#52 approved scheduling amendment](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing); Merged [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) adds sequential scheduled verification using bounded BLAKE3 fingerprints and source-validity comparison in [scheduled.py](../../src/muteinous/infrastructure/sources/scheduled.py) and [fingerprints.py](../../src/muteinous/infrastructure/sources/fingerprints.py). [Scheduled integration tests](../../tests/integration/test_scheduled_source_verification.py) cover positive-only retention, changes/missing assets, cancellation and reused buffers; [fingerprint tests](../../tests/unit/infrastructure/sources/test_fingerprints.py) cover bounded deterministic reads and stability. The harness now exercises production fingerprinting but adds no performance evidence. [accepted CI evidence](decision-coverage-evidence.md#issue-52-pr-59-accepted-evidence). Explicit scans and speech jobs independently verify original content before restart-loaded reuse; verified-original resolution and edit/Apply integration remain open. Container scans read through block verification against the file's fingerprint ([PR #263](https://github.com/heaje/muteinous/pull/263), [PR #268](https://github.com/heaje/muteinous/pull/268)), including staged banks and archive entry copies ([PR #265](https://github.com/heaje/muteinous/pull/265), [PR #280](https://github.com/heaje/muteinous/pull/280), [PR #295](https://github.com/heaje/muteinous/pull/295)). A change that keeps size and timestamp after a bank has been copied is not noticed until the next scan; [shared evidence](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295). #272 / PR #330: a rescan of a container with an earlier failure reuses a successful sound only when the container and every dependency fingerprint match; synthetic [rescan tests](../../tests/integration/plugins/video_games/scanning/test_rescan_reuse.py). Not verified: real installations or private data, time saved, and any app entry point (none uses rescanning, #102, #122). This does not add an edit or Apply-time check. |

## D11

[Canonical definition](decisions-native-boundaries.md#d11--invalidate-scan-results-by-affected-source-asset)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D11 | Initial / as applicable | In progress | [#17](https://github.com/heaje/muteinous/issues/17) / [PR #38](https://github.com/heaje/muteinous/pull/38); [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#272](https://github.com/heaje/muteinous/issues/272) / [PR #330](https://github.com/heaje/muteinous/pull/330); [#331](https://github.com/heaje/muteinous/issues/331) / [PR #345](https://github.com/heaje/muteinous/pull/345) | `compare_source_evidence` retains only results whose prior and current dependency sets match and whose every dependency fingerprint is equal; changed or missing fingerprints invalidate the segment, absent dependency records invalidate every supplied result, and files that cannot be read raise during hashing instead of producing evidence. Explicit scans and speech jobs compare source evidence and verify actual content before reusing restart-loaded historical results. Automatic rescan at startup and optional historical cache remain unimplemented. [Source validity](../source-validity.md); [validity](../../tests/unit/infrastructure/sources/test_validity.py), [integration](../../tests/integration/test_source_validity.py), and [persistence](../../tests/integration/plugins/video_games/scanning/test_persistence.py) tests. Linux/macOS ran only the marked `test_changed_dependency_identity_invalidates_only_dependent_result` and fingerprint determinism/algorithm-distinction test; remaining validity/fingerprint tests ran on Windows. Exact-main release preflights also ran these portable scopes; PR-event required-check context did not execute at exact main ([evidence](../../.agents/current-state.md#deferred-verification)). [Approved amendment](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity). [#52 approved scheduling amendment](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing); Merged [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) runs `compare_source_evidence` in scheduled work over caller-supplied prior/current dependency maps; [scheduled integration tests](../../tests/integration/test_scheduled_source_verification.py) exercise changed/missing assets, changed associations, isolated asset failures and rejection after source context becomes unavailable. [accepted CI evidence](decision-coverage-evidence.md#issue-52-pr-59-accepted-evidence). Each VPK sound depends on the directory file and the one chunk it reads ([PR #268](https://github.com/heaje/muteinous/pull/268)); [shared evidence](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295). #272 / PR #330: per-sound reuse follows the recorded dependency set; a changed container rereads all its sounds and a changed VPK chunk rereads the sounds depending on it (same synthetic tests). #331: chunks of audio entries and banks the scan read that no successful sound uses are saved and re-checked; scans saved without that record are re-read in full once; A chunk holding only entries that are not recognized as audio or a bank is still not re-checked ([synthetic rescan tests](../../tests/integration/plugins/video_games/scanning/test_rescan_reuse.py)). Not verified: real data (synthetic tests only). Automatic rescan and historical cache remain unimplemented. |

## D12

[Canonical definition](decisions-native-boundaries.md#d12--plugins-identify-and-fingerprint-source-assets)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D12 | Initial / as applicable | In progress | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24); [#17](https://github.com/heaje/muteinous/issues/17) / [PR #38](https://github.com/heaje/muteinous/pull/38); [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#272](https://github.com/heaje/muteinous/issues/272) / [PR #330](https://github.com/heaje/muteinous/pull/330); [#331](https://github.com/heaje/muteinous/issues/331) / [PR #345](https://github.com/heaje/muteinous/pull/345) | Opaque asset IDs, fingerprint types and scan-scoped maps (#16), plus BLAKE3 `fingerprint_file` / `fingerprint_assets` over plugin-selected paths (#17); scheduled verification uses caller-selected paths and associations (#59). PR #67 supplies relative AST asset IDs, physical-file fingerprints and segment-to-asset associations; PR #80 registers WAV in that format-neutral scan path, with `wav:<relative path>` occurrences and the same fingerprint/metadata contract. [WAV reader](../../src/muteinous/plugins/video_games/formats/audio/wav.py), [scan tests](../../tests/integration/plugins/video_games/scanning/test_scan.py), [WAV speech-job test](../../tests/integration/plugins/video_games/scanning/test_speech.py). WAV scope is only standalone supported integer PCM; [real-installation evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence) does not verify all producers/codecs or atomic snapshots. Persistence of scan results is implemented by #55; automatic rescanning, historical cache, logical inner-asset boundaries and D15 original/backup resolution remain open. Existing evidence and limits: [M1 register](../../.agents/current-state.md#deferred-verification). Later readers fingerprint the physical containing file, or files for split VPK sets ([PR #263](https://github.com/heaje/muteinous/pull/263), [PR #264](https://github.com/heaje/muteinous/pull/264), [PR #268](https://github.com/heaje/muteinous/pull/268), [PR #280](https://github.com/heaje/muteinous/pull/280), [PR #283](https://github.com/heaje/muteinous/pull/283)). [PR #273](https://github.com/heaje/muteinous/pull/273) replaces the integer-PCM-only WAV scope above; [shared evidence](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295). #272 / PR #330: reused sounds keep the same fingerprints and segment-to-asset associations as a fresh scan (same synthetic tests compare them). No saved-result schema change. #331 adds optional `unused_chunks` to saved scans for chunks of audio entries and banks the scan read that no successful sound uses; scans saved without that record are re-read in full once. A chunk holding only entries that are not recognized as audio or a bank is still not re-checked. Not verified: real data; rescan tests specific to ISACT, SEAD, Unity or PCK containers or a bank inside a VPK. |

## D13

[Canonical definition](decisions-native-boundaries.md#d13--plugins-assign-stable-opaque-segment-ids)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D13 | Initial / as applicable | In progress | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Opaque Segment identity and content-scoped SegmentKey; standalone and read-only container occurrence IDs are implemented; broader native identity and cross-context compatibility remain open. PR #67 assigns IDs as `<format id>:<relative asset path>` from directory-entry spellings; WAV uses `wav:<relative path>` via the same scan implementation. Synthetic identity/scan evidence: [scan tests](../../tests/integration/plugins/video_games/scanning/test_scan.py), [WAV registration and reader tests](../../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py). Renames are not remapped; namespace compatibility across contexts remains open; #55 durably restores the provisional allocation for a caller-verified same context. [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence). Container IDs name the containing asset and then the media ID, entry name, bank and sound number, or bundle node and object, never a byte offset ([PR #263](https://github.com/heaje/muteinous/pull/263), [PR #264](https://github.com/heaje/muteinous/pull/264), [PR #265](https://github.com/heaje/muteinous/pull/265), [PR #268](https://github.com/heaje/muteinous/pull/268), [PR #280](https://github.com/heaje/muteinous/pull/280), [PR #283](https://github.com/heaje/muteinous/pull/283), [PR #295](https://github.com/heaje/muteinous/pull/295)); [shared evidence](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295). |

## D14

[Canonical definition](decisions-native-boundaries.md#d14--scan-original-content-not-installed-censored-replacements)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D14 | Initial / as applicable | In progress | [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#455](https://github.com/heaje/muteinous/issues/455) | [#52 approved scheduling amendment](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing); merged [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) provided only a caller-supplied read-only `OriginalCheck` precondition in [scheduled.py](../../src/muteinous/infrastructure/sources/scheduled.py); [the refusal test](../../tests/integration/test_scheduled_source_verification.py) confirms hashing is blocked when that callback rejects. It did not discover originals/backups or resolve provenance; verified-original and backup resolution remained deferred to M4. 2026-12-30 (#455): `OriginalView` now resolves reads to saved, fingerprint-verified originals and refuses incomplete, changed, missing or unverifiable active files. Synthetic scan, speech and preview integration is covered by [installation tests](../../tests/integration/installation/test_originals.py) and the workflow acceptance test. No real installation was verified; folder ownership is tracked by path, and no atomic filesystem snapshot is claimed. [accepted CI evidence](decision-coverage-evidence.md#issue-52-pr-59-accepted-evidence). |

## D15

[Canonical definition](decisions-native-boundaries.md#d15--shared-infrastructure-resolves-verified-originals-for-plugins)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D15 | Initial / as applicable | In progress | [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#455](https://github.com/heaje/muteinous/issues/455) | [#52 approved scheduling amendment](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing); merged [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) provided only a caller-supplied read-only `OriginalCheck` precondition in [scheduled.py](../../src/muteinous/infrastructure/sources/scheduled.py); [the refusal test](../../tests/integration/test_scheduled_source_verification.py) confirms hashing is blocked when that callback rejects. It did not discover originals/backups or resolve provenance; verified-original and backup resolution remained deferred to M4. 2026-12-30 (#455): the narrow read-only shared view is now wired to scan, speech, archive-key verification and preview readers, with synthetic state and workflow apply/rescan/preview comparisons ([originals.py](../../src/muteinous/infrastructure/installation/originals.py), [workflow tests](../../tests/integration/workflow/test_service.py)). No real or platform-specific installation was verified; selected-folder ownership is tracked by path and resolution does not establish an atomic snapshot. [accepted CI evidence](decision-coverage-evidence.md#issue-52-pr-59-accepted-evidence). |

## D16

[Canonical definition](decisions-native-boundaries.md#d16--one-video-game-content-plugin-with-internal-engine-adapters)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D16 | Initial / as applicable | In progress | [#20](https://github.com/heaje/muteinous/issues/20) / [retained branch checkpoint `ccaf315`](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80) | PR #67 implements internal AST format handling; merged PR #80 adds standalone PCM WAV as a second built-in audio reader in `formats/audio/`, selected by suffix/head evidence through the explicit `AUDIO_FORMATS` list. This is not a public plugin SDK or evidence for other formats. Synthetic tests: [WAV reader](../../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py), [scan integration](../../tests/integration/plugins/video_games/scanning/test_scan.py). Real-installation evidence covers WAV only and is bounded by [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence); loader acceptance, reconstruction and arbitrary variants remain unverified. |

## D17

[Canonical definition](decisions-native-boundaries.md#d17--plugins-propose-destinations-shared-installation-infrastructure-validates-and-writes)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D17 | Initial / as applicable | In progress | [#449](https://github.com/heaje/muteinous/issues/449); [#452](https://github.com/heaje/muteinous/issues/452) / [PR #480](https://github.com/heaje/muteinous/pull/480) | Shared installer validates declarative destinations and performs managed writes/restores, with synthetic [plan](../../tests/integration/installation/test_plan.py), [apply](../../tests/integration/installation/test_apply.py), and [restore](../../tests/integration/installation/test_restore.py) coverage. The plugin-side destination proposal/caller is not implemented; no real install/game run or command/UI caller. |

## D18

[Canonical definition](decisions-native-boundaries.md#d18--plugin-returns-small-declarative-installation-plan)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D18 | Initial / as applicable | In progress | [#449](https://github.com/heaje/muteinous/issues/449); [#452](https://github.com/heaje/muteinous/issues/452) / [PR #480](https://github.com/heaje/muteinous/pull/480) | `InstallPlan` is a small declarative input to shared apply/restore and is exercised by [plan tests](../../tests/integration/installation/test_plan.py) and [apply tests](../../tests/integration/installation/test_apply.py). No plugin constructs production plans or calls the installer yet; no real installation/game run. |

## D19

[Canonical definition](decisions-native-boundaries.md#d19--small-per-installation-manifest-for-ownership-and-recovery)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D19 | Initial / as applicable | In progress | [#449](https://github.com/heaje/muteinous/issues/449); [#452](https://github.com/heaje/muteinous/pull/480) | Versioned per-installation manifest records ownership, saved originals, replacements/additions and program-file stamps in [manifest.py](../../src/muteinous/infrastructure/installation/manifest.py); synthetic [manifest](../../tests/integration/installation/test_manifest.py), [apply](../../tests/integration/installation/test_apply.py), and [restore](../../tests/integration/installation/test_restore.py) tests cover it. Manifests/originals are retained (not deleted); no real install or power-loss test. |

## D20

[Canonical definition](decisions-native-boundaries.md#d20--keep-segment-content-neutral-store-source-dependencies-in-scanning-metadata)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D20 | Initial / as applicable | In progress | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24); [#17](https://github.com/heaje/muteinous/issues/17) / [PR #38](https://github.com/heaje/muteinous/pull/38); [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Identity-only Segment and separate dependency maps (#16), with targeted invalidation in scheduled verification (#17/#59). PR #67 adds separate dependency maps and physical-file fingerprints to scan results; PR #80 exercises the format-neutral path with WAV occurrences and speech analysis, retaining metadata/dependencies separately from Segment ([scan](../../tests/integration/plugins/video_games/scanning/test_scan.py), [speech job](../../tests/integration/plugins/video_games/scanning/test_speech.py)). #55 adds separate immutable scan/speech bundles and explicit inventory refresh plus actual content-hash verification before reuse in [scan job](../../src/muteinous/plugins/video_games/scanning/job.py) and [speech job](../../src/muteinous/plugins/video_games/scanning/speech.py); the scan worker checks singleton dependencies and fingerprints directly, while the speech worker uses `compare_source_evidence` followed by native source re-verification; missing or uncertain dependency evidence broadens invalidation. Synthetic speech-persistence evidence; no atomic source snapshot. Real-installation WAV evidence is not loader or edit-safety evidence; [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence). [PR #135](https://github.com/heaje/muteinous/pull/135) / [#103](https://github.com/heaje/muteinous/issues/103) verified scan-only restart/reuse on seven caller-asserted original Steam installs, on one Windows/NTFS machine; all unchanged successful assets were rehashed and no successful asset was decoded again. The bounded Windows real-speech restart/reuse run was accepted under [#159](https://github.com/heaje/muteinous/issues/159) (closed 2026-12-19; [evidence and limits](../verification-evidence.md#issue-159)). |

## D21

[Canonical definition](decisions-native-boundaries.md#d21--keep-asr-transcripts-and-word-timings-in-separate-scan-results)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D21 | Initial / as applicable | In progress | [#16](https://github.com/heaje/muteinous/issues/16) / [PR #24](https://github.com/heaje/muteinous/pull/24); [#18](https://github.com/heaje/muteinous/issues/18) / [PR #33](https://github.com/heaje/muteinous/pull/33); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Immutable recognition result distinct from source-backed text (#16 / [PR #24](https://github.com/heaje/muteinous/pull/24)); downstream filtering/annotation integration not established. [speech model](../../src/muteinous/models/speech.py); [speech tests](../../tests/unit/models/test_speech.py); [final independent re-review](https://github.com/heaje/muteinous/pull/33#issuecomment-7180968665). Reported locked Windows 559 full / 521 portable tests; independently reproduced 38 focused tests in an unlocked Linux subset. Current M1 CI evidence and limits: see note above; nonportable platform tests and downstream filtering integration remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification)). Separate scheduled ASR and immutable speech-bundle persistence are integrated; inferred text remains distinct from source-backed text. |

## D22

[Canonical definition](decisions-native-boundaries.md#d22--audio-instructions-use-time-ranges-shared-pcm-editor-resolves-sample-frames)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D22 | Initial / as applicable | In progress | [#19](https://github.com/heaje/muteinous/issues/19) / [PR #27](https://github.com/heaje/muteinous/pull/27); [#243](https://github.com/heaje/muteinous/issues/243); [PR #420](https://github.com/heaje/muteinous/pull/420) | Segment-relative ranges resolved by shared PCM editor; upstream instruction/segment integration remains open. [PCM tests](../../tests/unit/core/audio/), [scratch tests](../../tests/integration/test_audio_scratch.py); Earlier Windows/WSL results are historical. Current M1 CI evidence and limits: see note above; nonportable Linux/macOS tests remain unrun ([evidence and limits](../../.agents/current-state.md#deferred-verification)). 2026-12-28 (#243): core segment-relative `AudioInstruction`/`CensorSpan` planning is implemented in [audio_edits.py](../../src/muteinous/core/filtering/audio_edits.py), with PCM application in [pcm.py](../../src/muteinous/core/audio/pcm.py), tested by [audio edit unit tests](../../tests/unit/core/filtering/test_audio_edits.py), [planning integration tests](../../tests/integration/filtering/test_audio_edit_planning.py) and [PCM tests](../../tests/unit/core/audio/test_pcm.py). Synthetic tests only; no application caller, real audio or listening; native integration remains unimplemented. 2026-12-30 reconciliation: since [PR #420] the developer diagnostic command calls this planning; this supersedes "no application caller" above. Native integration remains unimplemented. |

## D23

[Canonical definition](decisions-native-boundaries.md#d23--text-edit-ranges-use-python-unicode-string-indices-into-exact-source-text)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D23 | Initial / as applicable | In progress | [#244](https://github.com/heaje/muteinous/issues/244) | —  2026-12-28 #244: code-point text ranges, cluster widening and edit rendering are implemented in [text_edits.py](../../src/muteinous/core/filtering/text_edits.py), tested in [test_text_edits.py](../../tests/unit/core/filtering/test_text_edits.py). Tests are synthetic. Unicode GraphemeBreakTest conformance, native-format constraints and reader integration are not verified.|

## D24

[Canonical definition](decisions-native-boundaries.md#d24--native-reconstruction-and-validation-must-all-succeed-before-installation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D24 | Initial / as applicable | In progress | [#20](https://github.com/heaje/muteinous/issues/20) / [retained branch checkpoint `ccaf315`](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda); [#450](https://github.com/heaje/muteinous/issues/450) / [PR #478](https://github.com/heaje/muteinous/pull/478) | In addition to the synthetic preparation evidence, `write_censored_wav` validates staged output before returning its fingerprint; synthetic failure/refusal/cleanup and byte-preservation cases are in [test_wav_writer.py](../../tests/unit/plugins/video_games/formats/audio/test_wav_writer.py). It has no caller yet; the all-files preparation gate and production Apply integration remain unimplemented, and no real game acceptance is verified. |

