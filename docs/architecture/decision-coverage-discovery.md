# Game discovery, capabilities and installation safeguards — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-discovery.md) · [Shared evidence](decision-coverage-evidence.md)

## D132

[Canonical definition](decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D132 | Initial / as applicable | Implemented / unverified | [#51](https://github.com/heaje/muteinous/issues/51) / [PR #57](https://github.com/heaje/muteinous/pull/57); [#20](https://github.com/heaje/muteinous/issues/20) / [retained branch checkpoint `ccaf315`](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80); [#343](https://github.com/heaje/muteinous/issues/343) | Generic metadata/manual intake and bounded AST probing remain without title-specific catalogs or rules. PR #80 adds format-neutral standalone WAV suffix/head recognition and a read-only real-installation validation tool, without game-specific code; [format registration](../../src/muteinous/plugins/video_games/formats/audio/wav.py), [recognition tests](../../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py). Four local installations are partial evidence, not broad launcher/platform verification; [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence). #103 later recorded read-only Windows discovery/probe/cancellation and WAV scan coverage on 11 installs; PR #138 added current-launcher Epic metadata, PR #144 network-target refusal. See D137 and the deferred-verification register; no broader native-format, loader or UI claim. Later audio, archive and bundle readers are generic, with synthetic committed fixtures and no game assets ([PR #268](https://github.com/heaje/muteinous/pull/268), [PR #280](https://github.com/heaje/muteinous/pull/280), [PR #283](https://github.com/heaje/muteinous/pull/283), [PR #295](https://github.com/heaje/muteinous/pull/295)); [shared evidence](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295). Unreal pak and IoStore readers are generic and use synthetic fixtures (#342 and #343; [pak evidence](decision-coverage-evidence.md#unreal-pak-reading-342), [IoStore evidence](decision-coverage-evidence.md#unreal-iostore-reading-343)). |

## D133

[Canonical definition](decisions-discovery.md#d133--discover-game-capabilities-from-observed-evidence-fail-conservatively)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D133 | Initial / as applicable | In progress | [#51](https://github.com/heaje/muteinous/issues/51) / [PR #57](https://github.com/heaje/muteinous/pull/57); [#20](https://github.com/heaje/muteinous/issues/20) / [retained branch checkpoint `ccaf315`](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80); [#343](https://github.com/heaje/muteinous/issues/343) | AST signature remains provisional, not proof of loader support. PR #80 adds suffix/head recognition and strict WAV structure checks; only the two evidence-based RIFF padding variants in the amendment are accepted. [WAV tests](../../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py), [format limits](../wav-scanning.md#supported-native-structure). Four local installations do not establish other producers, reconstruction, or loader compatibility; [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence). #103 later recorded read-only Windows discovery/probe/cancellation and WAV scan coverage on 11 installs; PR #138 added current-launcher Epic metadata, PR #144 network-target refusal. See D137 and the deferred-verification register; no broader native-format, loader or UI claim. Later readers recognise audio by content before suffix and report unsupported or encrypted input instead of guessing ([PR #233](https://github.com/heaje/muteinous/pull/233), [PR #264](https://github.com/heaje/muteinous/pull/264), [PR #265](https://github.com/heaje/muteinous/pull/265), [PR #268](https://github.com/heaje/muteinous/pull/268)). The [2026-12-25 amendment](decisions-amendments-december.md#amendment-2026-12-25-read-uncompressed-wav-with-pyav-269) supersedes the strict WAV structure checks above ([PR #273](https://github.com/heaje/muteinous/pull/273)); [shared evidence](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295). Pak archives use footer content before suffix (#342); IoStore uses `.utoc` content and reports encrypted, newer, or nameless containers unsupported (#343). |

## D134

[Canonical definition](decisions-discovery.md#d134--permit-local-user-supplied-decryption-keys-for-discovered-encrypted-content)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D134 | Initial / as applicable | In progress | [#262](https://github.com/heaje/muteinous/issues/262); [#407](https://github.com/heaje/muteinous/issues/407) / [PR #412](https://github.com/heaje/muteinous/pull/412) | User-supplied keys support encrypted pak indexes and entries in all supported pak versions; key storage and hidden terminal prompt are described in the [diagnostic guide](../diagnostic-command.md#encrypted-pak-keys). IoStore encryption remains unsupported. Synthetic tests plus read-only real-key decryption evidence for v4: the encrypted index footer hash matched decrypted bytes, uncompressed entries decrypted and passed entry hashes, and compressed-entry ciphertext matched its hash with blocks decrypting to valid compressed-stream headers. No sound or compressed entry contents were decoded in real data; v10+ handling is inferred and untested on real data, as are other versions. 2026-12-30 reconciliation: with `muteinous-oozextract` installed, custom-flagged entries in pre-version-8 paks whose blocks start with an Oodle stream header are now read ([PR #412]). This supersedes the statement above that no sound or compressed entry contents were decoded in real data. The PR reports a read-only check of one installed game (version 4 paks with encrypted indexes, three paks sampled): 526 of 530 sampled custom-flagged entry reads decompressed to the declared size with matching entry hashes (the other 4 were over 8 MB and only their start was read; 21 of the reads were of encrypted entries), and one small pak listed 19 cooked sounds that all decoded. Entry hashes cover stored bytes, so they do not prove decoded output is correct. Only Kraken was seen; other Oodle decoder types, other games and other pak versions were not tried on real data, and the diagnostic command and speech analysis were not run. |

## D135

[Canonical definition](decisions-discovery.md#d135--allow-explicitly-approved-reversible-experiments-for-unverified-mod-loader-acceptance)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D135 | Initial / as applicable | In progress | [#20](https://github.com/heaje/muteinous/issues/20) / [retained branch checkpoint `ccaf315`](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda); [#449](https://github.com/heaje/muteinous/issues/449); [#453](https://github.com/heaje/muteinous/issues/453) / [PR #483](https://github.com/heaje/muteinous/pull/483) | The guarded installer exposes an explicit confirmation for unproven loader acceptance, implemented in [guards.py](../../src/muteinous/infrastructure/installation/guards.py) and covered by synthetic [guard tests](../../tests/integration/installation/test_guards.py). No loader experiment or real installation was performed; no command/UI caller exists, and the actual experiment/acceptance remains unverified. |

## D136

[Canonical definition](decisions-discovery.md#d136--permit-locally-confirmed-speech-roles-for-uncertain-scanned-audio)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D136 | Initial: automatic speech assessment/refusal; manual confirmation later (D162) | No implementation evidence | — | — |

## D137

[Canonical definition](decisions-discovery.md#d137--discover-installations-generically-from-launcheros-metadata-and-manual-folder-selection)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D137 | Initial / as applicable | Implemented / unverified | [#51](https://github.com/heaje/muteinous/issues/51) / [PR #57](https://github.com/heaje/muteinous/pull/57); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80); [#137](https://github.com/heaje/muteinous/issues/137) / [PR #138](https://github.com/heaje/muteinous/pull/138); [#139](https://github.com/heaje/muteinous/issues/139) / [PR #144](https://github.com/heaje/muteinous/pull/144) | Generic Windows Steam/Epic/GOG metadata and independent manual folder intake; deduplication by resolved directory and unavailable/invalid candidate reporting (a launcher that is not installed produces no discovery issue). Epic discovery resolves the launcher data folder from the registry `AppDataPath` (HKCU then HKLM, both views, falling back to the legacy ProgramData path) and reads both legacy `Manifests\*.item` files and the current per-user launcher's `installations.jsonl` (latest record per install, child installs skipped, folder-name label), covered by synthetic tests ([#137](https://github.com/heaje/muteinous/issues/137)). [Discovery tests](../../tests/unit/plugins/video_games/test_discovery.py). Revision-specific CI evidence and review history for the final reviewed head are recorded in [PR #57](https://github.com/heaje/muteinous/pull/57) and [issue #51](https://github.com/heaje/muteinous/issues/51). The former temporary HKCU test key was removed under the no-registry-write testing requirement. Tests now simulate registry views and native API responses; native registry reads were exercised read-only on one Windows machine (see the real-evidence sentence below); other machines and launcher versions remain unverified. Broader actual launcher integration and the user-facing workflow remain unverified or unimplemented; see the [outstanding register](../../.agents/current-state.md#deferred-verification). Real Windows evidence on one machine: four Steam original roots matched launcher records (0.02 s, #79); 2026-12-09 read-only discovery there found Steam (43), GOG (2, `HKLM` 32-bit registry view) and Epic (2, after #137) candidates with no issues, the bounded probe reached its entry and depth bounds with no AST signature, and cancellation worked ([Steam pass](https://github.com/heaje/muteinous/issues/103#issuecomment-7560702126), [GOG and Epic pass](https://github.com/heaje/muteinous/issues/103#issuecomment-7574858101), [scope note](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)). Other machines, launcher versions and layouts remain unverified. Automatic discovery refuses network-target access for UNC paths, mapped network drives, and links to network targets before accessing those targets; it does not avoid all filesystem access. This is best-effort: unreadable reparse points may hide a target, and check/open races are not eliminated. Synthetic tests cover refusal/no target I/O; manual selection is unchanged; the Windows drive-type result was checked read-only on one machine, 2026-12-10, without capturing network traffic (see the [2026-12-10 amendment](decisions-amendments-december.md#amendment-2026-12-10-automatic-discovery-does-not-use-network-locations)). |

## D138

[Canonical definition](decisions-discovery.md#d138--discover-and-lightly-probe-installations-automatically-comprehensively-scan-only-on-request)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D138 | Initial / as applicable | In progress | [#51](https://github.com/heaje/muteinous/issues/51) / [PR #57](https://github.com/heaje/muteinous/pull/57); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80) | Separate read-only shallow probe remains bounded and provisional; PR #80 adds a separate offline local driver performing discovery, enumeration, scan and CPU speech job after explicit invocation. It does not make discovery trigger comprehensive scanning. [Validation script](../../scripts/validate_installation.py), [scan tests](../../tests/integration/plugins/video_games/scanning/test_scan.py). Four installs/one Windows machine provide bounded evidence; [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence); UI and broad platform behavior remain unverified. #103 later recorded read-only Windows discovery/probe/cancellation and WAV scan coverage on 11 installs; PR #138 added current-launcher Epic metadata, PR #144 network-target refusal. See D137 and the deferred-verification register; no broader native-format, loader or UI claim. |

## D139

[Canonical definition](decisions-discovery.md#d139--automatically-assess-speech-candidates-during-requested-comprehensive-scans)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D139 | Initial / as applicable | In progress | [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#79](https://github.com/heaje/muteinous/issues/79) / [PR #80](https://github.com/heaje/muteinous/pull/80) | PR #76 implements explicitly submitted per-occurrence analysis/assessment; it is not an automatic candidate classifier or filtering workflow ([speech job](../../src/muteinous/plugins/video_games/scanning/speech.py), [tests](../../tests/integration/plugins/video_games/scanning/test_speech.py)). PR #80 exercises CPU analysis on WAV occurrences from three local installations; a fourth installation was a no-candidate scan control; transcripts/timings not human-verified; non-speech fillers and unsupported-language false positives remain. See [PR #76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence), [PR #80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence), [register](../../.agents/current-state.md#deferred-verification). [PR #136](https://github.com/heaje/muteinous/pull/136) merged offline human-reference qualification tooling/protocol, not completed qualification. #104 remains open; held-out qualification requires frozen criteria and separate authorization, and the private pilot remains provisional. |

## D140

[Canonical definition](decisions-discovery.md#d140--discover-voicesubtitle-relationships-from-generic-evidence-with-local-confirmation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D140 | Initial: automatic association/refusal; manual confirmation later (D162) | No implementation evidence | — | — |

## D141

[Canonical definition](decisions-discovery.md#d141--require-game-shutdown-before-managed-mod-writes-when-running-state-is-established)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D141 | Initial / as applicable | In progress | [#453](https://github.com/heaje/muteinous/issues/453) / [PR #483](https://github.com/heaje/muteinous/pull/483) | Shared apply and restore run generic running-state checks and block when running or unknown; synthetic/fake-system cases are covered in [guard tests](../../tests/integration/installation/test_guards.py), with Windows process/API behavior in [process tests](../../tests/unit/infrastructure/platform/test_windows_processes.py). No command/UI caller or real game-folder permission/run test; platform support is limited and non-Windows systems are refused. |

## D142

[Canonical definition](decisions-discovery.md#d142--detect-game-updates-and-require-user-initiated-verified-mod-recovery)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D142 | Initial / as applicable | In progress | [#453](https://github.com/heaje/muteinous/issues/453) / [PR #483](https://github.com/heaje/muteinous/pull/483); [#455](https://github.com/heaje/muteinous/issues/455) / [PR #484](https://github.com/heaje/muteinous/pull/484); [#454](https://github.com/heaje/muteinous/issues/454) | Guard code detects program/source changes and modified installed replacements, and only restores over bytes the installer wrote; verified-original read refusal and restoration cases are covered synthetically by [guard tests](../../tests/integration/installation/test_guards.py), [restore tests](../../tests/integration/installation/test_restore.py), and [originals tests](../../tests/integration/installation/test_originals.py). No real game/update run; recovery requires a user-initiated restore and there is no command/UI caller. 2026-12-30 (#454): `GameSession.prepare` and `check_prepared` compare the game with the scan-time stamp saved with the review, and refuse with `GAME_CHANGED` when a stamped source file changed or a program file was added (the tested cases); an unrestored installation refuses with `RESTORE_FIRST`. Loading a saved review does not refresh the stamp, and nothing rescans automatically ([prepare path](../../src/muteinous/workflow/service.py); [test_prepare.py](../../tests/integration/workflow/test_prepare.py) covers the source and program cases, a change after preparation, and restore-first; [test_service.py](../../tests/integration/workflow/test_service.py) covers stamp retention). Synthetic only. |

## D143

[Canonical definition](decisions-discovery.md#d143--allow-user-selected-partial-censorship-coverage-without-weakening-required-edit-completeness)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D143 | Initial / as applicable | In progress | [#454](https://github.com/heaje/muteinous/issues/454) | 2026-12-30 (#454): `GameSession.prepare` accepts user-excluded segment IDs, and unknown IDs are refused. Excluded lines are not planned or written, and their files stay unchanged ([test_prepare.py](../../tests/integration/workflow/test_prepare.py)). The exclusion is part of the edit basis, so `check_prepared` compares against the same scope. D24's all-or-nothing rule applies within the selected scope. Not implemented or verified: the excluded selection is kept on the prepared result but is not recorded in the installation manifest, so an installed partial scope is not labelled partial; there is no before-Apply presentation of counts or of the selected, unsupported, unverified and excluded categories; unsafe proposed scopes are refused only by existing checks; no command or UI; no real game run. Unselected content is not reported as censored, but no user-facing presentation of that is verified. |

