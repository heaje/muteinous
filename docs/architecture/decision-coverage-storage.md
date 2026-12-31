# Persistence, immutable results and cache validity — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-storage.md) · [Shared evidence](decision-coverage-evidence.md)

## D105

[Canonical definition](decisions-storage.md#d105--isolate-uncommitted-artifacts-and-recover-only-validated-results-after-interruption)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D105 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#103](https://github.com/heaje/muteinous/issues/103) / [PR #135](https://github.com/heaje/muteinous/pull/135); [#294](https://github.com/heaje/muteinous/issues/294) / [PR #317](https://github.com/heaje/muteinous/pull/317); [#247](https://github.com/heaje/muteinous/issues/247); [#454](https://github.com/heaje/muteinous/issues/454) | Private stages and validated publication; #55 provides immutable scan/speech bundles with caller-invoked startup cleanup (not automatic cleanup in `InstallationPersistence`) and reuses only independently verified results ([composition](../../src/muteinous/plugins/video_games/scanning/persistence.py), [tests](../../tests/integration/plugins/video_games/scanning/test_persistence.py)). No automatic job resumption. [Storage foundation](../storage-foundation.md); scan-only restart/reuse was verified on seven Steam originals with the store on local NTFS (one Windows machine, 2026-12-09; [harness](../../scripts/verify_scan_persistence.py), [#103 evidence](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)), which also observed exclusive-lease release shortly after a hard process kill; the bounded Windows real-speech restart/reuse run was accepted under [#159](https://github.com/heaje/muteinous/issues/159) (closed 2026-12-19; [evidence and limits](../verification-evidence.md#issue-159)). Other filesystems and machines, and power-loss durability remain unverified/not claimed. [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). [PR #317](https://github.com/heaje/muteinous/pull/317) ([#294](https://github.com/heaje/muteinous/issues/294)) later changed that harness: it counts reads on the shared reader path ([readers.py](../../src/muteinous/plugins/video_games/scanning/readers.py)), including decoder-indexed banks and banks inside ZIP, accepts `--tools-root` in real mode, and no longer counts an asset with a failed sound as decoded; counts are not comparable with earlier output. The change is covered only with synthetic files and a stand-in decoder ([harness tests](../../tests/integration/plugins/video_games/scanning/test_verify_scan_persistence.py)). Neither a real installation nor a real vgmstream was used, so the Steam result above comes from the earlier harness. Windows and Linux checks passed on the PR head `4c2e2f7`; the macOS job got no runner. 2026-12-28 #247: filtering bundles publish through the same ResultStore path ([test_filtering_persistence.py](../../tests/integration/test_filtering_persistence.py): failed and cancelled jobs publish nothing and the earlier bundle stays). Nothing in the application calls it; no new filesystem or platform evidence. 2026-12-30 (#454): the prepare step stages validated native outputs awaiting installation in an application-owned `prepared/staging` area, using the existing `Staging` ownership marker and lease, separate from published result bundles. Failed, cancelled and closed preparations remove their staged files, and each preparation removes abandoned stages at its start (code; not tested across a killed process here) ([prepare](../../src/muteinous/workflow/prepare.py); [test_prepare.py](../../tests/integration/workflow/test_prepare.py)). Synthetic only; no real installation or other filesystem is verified. |

## D106

[Canonical definition](decisions-storage.md#d106--stage-per-job-and-atomically-publish-each-independently-validated-result)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D106 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#247](https://github.com/heaje/muteinous/issues/247); [#454](https://github.com/heaje/muteinous/issues/454) | Per-job staging, validation and atomic manifest commit; #55 stages and publishes independent immutable scan/speech bundles after accepted queue completion, preserving the previous selection if interruption occurs before manifest replacement completes; if replacement completed before an interruption, the new selection may be authoritative even if the call raised, so reread selection when ambiguous ([storage](../../src/muteinous/infrastructure/storage/scan_persistence.py), [tests](../../tests/integration/plugins/video_games/scanning/test_persistence.py)). Broader real-installation and platform filesystem capability remain unverified; no power-loss durability claim. [Storage foundation](../storage-foundation.md); [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). PR #135 verified ordinary scan publication/restart/reuse on one local NTFS store. This is not a cross-filesystem, power-loss, or real speech-persistence qualification. 2026-12-28 #247: filtering bundles publish through the same ResultStore path ([test_filtering_persistence.py](../../tests/integration/test_filtering_persistence.py): a completed job result publishes and reloads after restart). Nothing in the application calls it; no new filesystem or platform evidence. 2026-12-30 (#454): prepared installation outputs are validated by `write_censored_wav` before their fingerprints are used, stay in staging until the prepared plan is closed, and are not published as result bundles; the canonical text keeps reconstructed installation artifacts outside immutable bundle publication. Tests check removal on close, failure and cancellation. No power-loss or other-filesystem evidence is claimed. |

## D107

[Canonical definition](decisions-storage.md#d107--identify-abandoned-staging-by-explicit-ownership-and-conservative-process-checks)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D107 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#103](https://github.com/heaje/muteinous/issues/103) / [PR #135](https://github.com/heaje/muteinous/pull/135); [#294](https://github.com/heaje/muteinous/issues/294) / [PR #317](https://github.com/heaje/muteinous/pull/317); [#454](https://github.com/heaje/muteinous/issues/454) | Explicit marker plus live lease, conservative abandoned-stage cleanup; #55 leaves existing cleanup to the storage owner and keeps independent durable namespace allocation apart from scan publication. Reader-reference/reclamation remains deferred. [Storage foundation](../storage-foundation.md); synthetic persistence and storage tests plus real scan-only restart/reuse on seven Steam originals (one Windows machine, local NTFS), with the lease of a hard-killed staged process released shortly after the kill (Windows releases a terminated process's lock after a short delay; [harness](../../scripts/verify_scan_persistence.py), [#103 evidence](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)); the bounded Windows real-speech restart/reuse run was accepted under [#159](https://github.com/heaje/muteinous/issues/159) (closed 2026-12-19; [evidence and limits](../verification-evidence.md#issue-159)). Other filesystems and machines remain unverified. [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). [PR #317](https://github.com/heaje/muteinous/pull/317) ([#294](https://github.com/heaje/muteinous/issues/294)) later changed that harness's read counting and real-mode options (see the [D105 row](#d105)). It did not change the harness's hard-kill scenario or staging cleanup, adds no ownership or process-check evidence, and was not rerun on a real installation. 2026-12-30 (#454): prepare writes an ownership marker and lease for each preparation stage through the existing `Staging`, and removes its own stage on failure, cancellation and close (in-process tests only). The abandoned-stage process checks are unchanged by this step, and handling of ambiguous files is the existing `Staging` behaviour, not re-verified here. |

## D108

[Canonical definition](decisions-storage.md#d108--publish-immutable-validated-result-bundles-atomically-when-supported)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D108 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#247](https://github.com/heaje/muteinous/issues/247) | Unique immutable bundle rename and manifest switch, fail closed; #55 uses separate current scan and speech bundles through ResultStore and validates persisted domain payloads before reuse ([bundles and `current_identity`](../../src/muteinous/infrastructure/storage/bundles.py), [payloads](../../src/muteinous/infrastructure/storage/scan_payloads.py)). Caller-established filesystem capability and broader real-platform behavior remain unverified; no power-loss durability claim. [Storage foundation](../storage-foundation.md); [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). PR #135 verified ordinary scan publication/restart/reuse on one local NTFS store. This is not a cross-filesystem, power-loss, or real speech-persistence qualification. 2026-12-28 #247: filtering bundles publish through the same ResultStore path ([test_filtering_persistence.py](../../tests/integration/test_filtering_persistence.py): the reloaded bundle equals the published one and a wrong payload is refused by the decoder). Nothing in the application calls it; no new filesystem or platform evidence.  2026-12-31 (#473): adds cross-platform volume-rule evidence; real Linux/macOS systems, removable/network/LUKS disks, power loss, and real installations remain unverified, see [evidence](decision-coverage-evidence.md#saved-results-on-linux-and-macos-473).|

## D109

[Canonical definition](decisions-storage.md#d109--stage-on-destination-filesystem-and-fail-safely-without-atomic-publication)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D109 | Initial / as applicable | Implemented / unverified | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Same-device staging and refusal without atomic support, reused by #55 for scan/speech publication ([storage](../../src/muteinous/infrastructure/storage/bundles.py), [filesystem refusal tests](../../tests/integration/test_result_storage_space.py)). Synthetic/portable tests plus limited Windows NTFS scan evidence; broader supported filesystem capabilities and installations remain unverified. [Storage foundation](../storage-foundation.md); [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). PR #135 verified ordinary scan publication/restart/reuse on one local NTFS store. This is not a cross-filesystem, power-loss, or real speech-persistence qualification.  2026-12-31 (#473): adds cross-platform volume-rule evidence; real Linux/macOS systems, removable/network/LUKS disks, power loss, and real installations remain unverified, see [evidence](decision-coverage-evidence.md#saved-results-on-linux-and-macos-473).|

## D110

[Canonical definition](decisions-storage.md#d110--atomically-select-the-current-immutable-result-bundle-via-a-small-manifest)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D110 | Initial / as applicable | Implemented / unverified | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28); [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85); [#247](https://github.com/heaje/muteinous/issues/247) | Small atomic manifest selection and stale-producer refusal; interruption before manifest replacement leaves the prior selection, while ambiguous post-replacement interruption requires rereading it. This is composed by #55 with captured expected selection and generation/current-freshness checks before publication ([persistence](../../src/muteinous/plugins/video_games/scanning/persistence.py), [integration tests](../../tests/integration/plugins/video_games/scanning/test_persistence.py)). Synthetic/portable tests plus limited Windows NTFS scan evidence; no power-loss durability claim. [Storage foundation](../storage-foundation.md); [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). PR #135 verified ordinary scan publication/restart/reuse on one local NTFS store. This is not a cross-filesystem, power-loss, or real speech-persistence qualification. 2026-12-28 #247: filtering bundles publish through the same ResultStore path ([test_filtering_persistence.py](../../tests/integration/test_filtering_persistence.py): a superseded expected selection and failed freshness check are refused). Nothing in the application calls it; no new filesystem or platform evidence. 2026-12-30 (#102): the developer diagnostic is now the first application caller of ResultStore for filtering bundles, on supported local fixed NTFS Windows roots ([diagnostic](../../src/muteinous/cli/diagnose.py), [guide](../diagnostic-command.md)). This supersedes “Nothing in the application calls it” in this and the D105, D106 and D108 evidence rows; no new filesystem/platform verification, power-loss guarantee, or other-filesystem support is claimed. |

## D111

[Canonical definition](decisions-storage.md#d111--safely-clean-superseded-bundles-with-optional-bounded-cache-retention)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D111 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | Published bundles retained; superseded-bundle reclamation and cache policy not implemented. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)).  Maintainer-approved M2 planning decision (2026-11-26): scan persistence is the last M2 slice; reader-reference/reclamation and cache policy remain separately deferred, with no implementation or verification evidence. [Decision](decisions-amendments-m1-m2.md#approved-m2-planning-decisions-2026-11-26). |

## D112

[Canonical definition](decisions-storage.md#d112--protect-bundle-readers-with-lightweight-references-and-race-safe-cleanup)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D112 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | No reader reference tracking; retaining all published bundles avoids deletion risk; reader lifetime policy remains open. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)).  Maintainer-approved M2 planning decision (2026-11-26): scan persistence is the last M2 slice; reader-reference/reclamation and cache policy remain separately deferred, with no implementation or verification evidence. [Decision](decisions-amendments-m1-m2.md#approved-m2-planning-decisions-2026-11-26). |

## D113

[Canonical definition](decisions-storage.md#d113--evict-eligible-reusable-cached-bundles-using-least-recently-used-ordering)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D113 | Initial / as applicable | No implementation evidence | — | — |

## D114

[Canonical definition](decisions-storage.md#d114--fixed-5-gib-default-budget-for-optional-reusable-result-cache)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D114 | Initial / as applicable | No implementation evidence | — | — |

## D115

[Canonical definition](decisions-storage.md#d115--store-lru-reuse-recency-in-a-small-persistent-application-managed-index)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D115 | Initial / as applicable | No implementation evidence | — | — |

## D116

[Canonical definition](decisions-storage.md#d116--coalesce-lru-recency-updates-and-atomically-publish-index-snapshots-where-supported)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D116 | Initial / as applicable | No implementation evidence | — | — |

## D117

[Canonical definition](decisions-storage.md#d117--rank-unknown-cache-reuse-recency-as-oldest-among-independently-eligible-eviction-candidates)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D117 | Initial / as applicable | No implementation evidence | — | — |

## D118

[Canonical definition](decisions-storage.md#d118--flush-dirty-lru-index-snapshots-approximately-every-60-seconds)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D118 | Initial / as applicable | No implementation evidence | — | — |

## D119

[Canonical definition](decisions-storage.md#d119--account-for-optional-cached-result-storage-using-logical-file-sizes)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D119 | Initial / as applicable | No implementation evidence | — | — |

## D120

[Canonical definition](decisions-storage.md#d120--maintain-optional-cache-usage-with-event-driven-accounting-and-safe-reconciliation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D120 | Initial / as applicable | No implementation evidence | — | — |

## D121

[Canonical definition](decisions-storage.md#d121--run-optional-cache-eviction-opportunistically-without-blocking-ordinary-work)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D121 | Initial / as applicable | No implementation evidence | — | — [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. |

## D122

[Canonical definition](decisions-storage.md#d122--respond-to-low-filesystem-space-with-expedited-safe-optional-cache-cleanup)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D122 | Initial / as applicable | No implementation evidence | — | — |

## D123

[Canonical definition](decisions-storage.md#d123--use-bounded-preflight-free-space-estimates-plus-runtime-failure-safeguards)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D123 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28); [#282](https://github.com/heaje/muteinous/issues/282) / [PR #323](https://github.com/heaje/muteinous/pull/323); [#320](https://github.com/heaje/muteinous/issues/320) / [PR #322](https://github.com/heaje/muteinous/pull/322); [#454](https://github.com/heaje/muteinous/issues/454) | Known minima per filesystem and runtime shortage handling; application estimates/composition remain open. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). Temporary bank, archive entry and unpacked bundle copies (added by [PR #265](https://github.com/heaje/muteinous/pull/265), [PR #280](https://github.com/heaje/muteinous/pull/280), [PR #293](https://github.com/heaje/muteinous/pull/293) and [PR #295](https://github.com/heaje/muteinous/pull/295)) and decoded audio now check free space before writing ([#282](https://github.com/heaje/muteinous/issues/282)); [shared evidence](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295). Scan reports a known minimum copy size, and speech analysis a known minimum and a worker-based estimate; estimates and composition for later Apply work remain open. The new checks reserve nothing; real decoder/full-disk behavior, third-party temporary-file use and displayed-figure accuracy remain unverified. Synthetic/stand-in and simulated disk-full evidence: [temporary-space tests](../../tests/unit/core/test_temporary_space.py), [ZIP speech tests](../../tests/integration/plugins/video_games/scanning/test_zip.py), and [staged-bank tests](../../tests/integration/plugins/video_games/scanning/test_staged_banks.py). For sound banks inside archive entries, speech analysis now closes each inner bank's staged copy after that bank's last sound instead of keeping it until the whole entry is done; the entry copy still lasts until then ([#320](https://github.com/heaje/muteinous/issues/320), [PR #322](https://github.com/heaje/muteinous/pull/322)). Committed [ZIP speech tests](../../tests/integration/plugins/video_games/scanning/test_zip.py) with synthetic fixtures and a stand-in decoder cover release of a finished bank and a bank still needed by a second worker; all three checks passed on the PR head `f457eea`. Disk use was not measured, no real vgmstream or game files were used, and release timing for Unity clips inside VPK entries was not probed. 2026-12-30 (#454): prepare runs a preflight on the application data filesystem for the staged copies of its changing lines (each source's size) and refuses with `NOT_ENOUGH_SPACE` before writing when space is short (a simulated-shortage test in [test_prepare.py](../../tests/integration/workflow/test_prepare.py)). Original-file backups are not counted here, since Apply handles them. Runtime out-of-space errors while writing map to the same refusal in code but are not tested here. Free space is advisory; no real full-disk run. |

## D124

[Canonical definition](decisions-storage.md#d124--proceed-cautiously-when-storage-requirements-cannot-be-bounded-reliably)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D124 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28); [#282](https://github.com/heaje/muteinous/issues/282) / [PR #323](https://github.com/heaje/muteinous/pull/323) | Unknown estimates remain advisory, known shortage and failed measurement refuse. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). For scan and speech temporary space (#282), this differs for up-front reporting: if free space cannot be measured, the jobs continue without a warning. A failed measurement in a per-item write check raises `StorageError`, which fails the job (by code inspection; no committed job-level test). Unknown sizes proceed, a known per-item shortfall skips that item, and write-time exhaustion fails the job. Checks reserve nothing. Synthetic/stand-in and simulated disk-full evidence: [temporary-space tests](../../tests/unit/core/test_temporary_space.py), [ZIP speech tests](../../tests/integration/plugins/video_games/scanning/test_zip.py), and [staged-bank tests](../../tests/integration/plugins/video_games/scanning/test_staged_banks.py). Real full-disk behavior, third-party temporary-file use and actual figure accuracy remain unverified. |

## D125

[Canonical definition](decisions-storage.md#d125--validate-committed-result-manifests-and-bundles-after-power-loss-do-not-guarantee-durability)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D125 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | Manifest/bundle revalidation rejects corruption; no power-loss durability guarantee. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

## D126

[Canonical definition](decisions-storage.md#d126--validate-published-result-bundles-on-demand-before-first-reuse-after-restart)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D126 | Initial / as applicable | Implemented / unverified | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | Revalidate every read, including after restart. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). PR #135 verified ordinary scan publication/restart/reuse on one local NTFS store. This is not a cross-filesystem, power-loss, or real speech-persistence qualification. |

## D127

[Canonical definition](decisions-storage.md#d127--reuse-successful-bundle-validation-within-one-session-with-explicit-invalidation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D127 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | No cached validation verdict; session caching/invalidation not implemented. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

## D128

[Canonical definition](decisions-storage.md#d128--detect-unexpected-changes-to-immutable-published-results-without-continuous-monitoring)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D128 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | Rehash each access; detects missing/extra/altered members; no continuous monitoring. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

## D129

[Canonical definition](decisions-storage.md#d129--verify-immutable-published-bundles-using-deterministic-per-file-sha-256-manifests)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D129 | Initial / as applicable | Implemented / unverified | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | Deterministic per-file SHA-256 manifest with external digest binding. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

## D130

[Canonical definition](decisions-storage.md#d130--use-deterministic-versioned-utf-8-json-for-immutable-bundle-integrity-metadata)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D130 | Initial / as applicable | Implemented / unverified | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | Versioned canonical UTF-8 JSON and inventory validation. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

## D131

[Canonical definition](decisions-storage.md#d131--prefer-basic-controlled-root-filesystem-safety-defer-advanced-path-race-defenses)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D131 | Initial / as applicable | In progress | [#22](https://github.com/heaje/muteinous/issues/22) / [PR #28](https://github.com/heaje/muteinous/pull/28) | Controlled-root path/link/device checks; advanced path-race defenses deferred by decision. [Storage foundation](../storage-foundation.md); Current M1 CI evidence and limits: see note above; POSIX/nonportable platform cases remain unverified ([evidence and limits](../../.agents/current-state.md#deferred-verification)). |

