# Architecture decision log

<!-- decision-topic-index -->

Canonical navigation entry point, not a second decision definition. The detailed topic pages preserve the self-contained repository authority adopted by PR #1. [Original planning context and process rules](decisions-history.md) are historical. Follow [architecture governance](../development.md#architecture-documentation-governance) and [release scope](../release-scope.md).

## Topics

| Topic | Definitions | Coverage |
| --- | --- | --- |
| Native content, installation and source boundaries | [Decisions](decisions-native-boundaries.md) | [Coverage](decision-coverage-native-boundaries.md) |
| Technology, occurrence identity and analysis records | [Decisions](decisions-identity.md) | [Coverage](decision-coverage-identity.md) |
| Audio timing, censorship and settings | [Decisions](decisions-audio-editing.md) | [Coverage](decision-coverage-audio-editing.md) |
| Speech recognition, alignment and model lifecycle | [Decisions](decisions-speech.md) | [Coverage](decision-coverage-speech.md) |
| Language evidence and edit isolation | [Decisions](decisions-language.md) | [Coverage](decision-coverage-language.md) |
| Job execution, progress and cancellation | [Decisions](decisions-jobs.md) | [Coverage](decision-coverage-jobs.md) |
| Persistence, immutable results and cache validity | [Decisions](decisions-storage.md) | [Coverage](decision-coverage-storage.md) |
| Game discovery, capabilities and installation safeguards | [Decisions](decisions-discovery.md) | [Coverage](decision-coverage-discovery.md) |
| Preview, annotations and review actions | [Decisions](decisions-review.md) | [Coverage](decision-coverage-review.md) |
| Release, architecture, testing, tools and licensing | [Decisions](decisions-governance.md) | [Coverage](decision-coverage-governance.md) |
| M3 filtering, contextual judgment and coverage | [Decisions](decisions-filtering.md) | [Coverage](decision-coverage-filtering.md) |

## Reading the records

Follow the D-number heading to the full canonical definition and its coverage link to implementation and verification evidence. Read the original status, interpretation pointers, and applicable full amendments in chronology, including cross-topic records. Related-record links are navigation based on explicit references and controlling cross-topic relationships, not an exhaustive interpretation of scope. Later approved amendments control only what their text states; preserve unresolved gates.

The [2026-12-23 ONNX Runtime telemetry amendment](decisions-amendments-december.md#amendment-2026-12-23-turn-off-onnx-runtime-telemetry) adds a requirement without changing a D-number.

The [2026-12-29 aligner memory-arena amendment](decisions-amendments-december.md#amendment-2026-12-29-turn-off-the-word-aligners-cpu-memory-arena-289) adds a requirement without changing a D-number.

The [2026-12-29 speech and judge lifecycle amendment (#110)](decisions-amendments-december.md#amendment-2026-12-29-do-not-hold-speech-and-judge-models-together-110) adds a requirement without changing a D-number.

The [2026-12-29 context judge low-confidence amendment (#102)](decisions-amendments-december.md#amendment-2026-12-29-context-judge-low-confidence-limit-is-05-102) refines D175 by setting when a judge decision is flagged.

The [2026-12-30 long-clip in-flight amendment (#381)](decisions-amendments-december.md#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381) amends 286-D01 accounting only; 130-D01's limit formula is unchanged.

The [2026-12-30 first usable version amendment (#449)](decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449) refines D17, D19, D159 and D160 and adds requirements without new D-numbers. The [2026-12-30 game-file replacement amendment (#449)](decisions-amendments-december.md#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449) amends D135.

The [2026-12-30 desktop UI design amendment (#479)](decisions-amendments-december.md#amendment-2026-12-30-desktop-ui-design-479) grants limited prototype/design publication permission and settles presentation only; it changes no D-number text.

The [2026-12-31 Ogg Vorbis writing amendment (#470)](decisions-amendments-december.md#amendment-2026-12-31-censor-ogg-vorbis-by-silencing-packets-470) refines D05; packet-silencing details are implementation choices, and game acceptance remains unverified.

The [2026-12-31 compressed Wwise Vorbis amendment (#469)](decisions-amendments-december.md#amendment-2026-12-31-silence-compressed-wwise-vorbis-in-place-469) refines D05; implementation details and game acceptance remain unverified. D135 is unchanged.

The [2026-12-31 SEAD HCA amendment (#521)](decisions-amendments-december.md#amendment-2026-12-31-silence-sead-hca-frames-in-place-521) refines D05; game acceptance remains unverified.

The [2026-12-31 plan and Apply freshness amendment (#519)](decisions-amendments-december.md#amendment-2026-12-31-refuse-plan-and-apply-after-speech-relevant-game-changes-519) refines D142; implementation evidence is synthetic only.

The [2027-01-01 SEAD encrypted-index amendment (#521)](decisions-amendments-december.md#amendment-2027-01-01-write-an-unencrypted-sead-mod-pak-for-an-encrypted-index-pak-521) refines D134 for SEAD mod paks only.

The [2026-12-23 format-code reuse amendment](decisions-amendments-december.md#amendment-2026-12-23-reuse-general-format-code-from-hushpatch-under-apache-20-64) grants permission only and does not adopt a dependency or change a D-number.

The [2026-12-23 vgmstream r2168 amendment](decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64), as widened by the [2026-12-24 amendment](decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236), provisionally approves the pinned binary on demand for Wwise reading and, more widely, formats PyAV cannot read; accepted rights questions remain unresolved.

#### [Addendum 2026-12-23: confirm vgmstream r2168 decoder-rights scope (#232)](decisions-amendments-december.md#addendum-2026-12-23-confirm-vgmstream-r2168-decoder-rights-scope-232)

The [2026-12-23 ready-made LGPL FFmpeg amendment](decisions-amendments-december.md#amendment-2026-12-23-use-a-ready-made-lgpl-ffmpeg-build-64) is superseded for #228 by the [published PyAV wheel amendment](decisions-amendments-december.md#amendment-2026-12-23-use-the-published-pyav-wheel-for-ogg-and-wavc-228).

#### [Amendment 2026-12-23: use the published PyAV wheel for Ogg and WAVC (#228)](decisions-amendments-december.md#amendment-2026-12-23-use-the-published-pyav-wheel-for-ogg-and-wavc-228)

The residual licensing risk acceptance is recorded in the [2026-12-24 amendment](decisions-amendments-december.md#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140).

#### [Amendment 2026-12-24: user-supplied tool identity (#238)](decisions-amendments-december.md#amendment-2026-12-24-user-supplied-tool-identity-238)

The [2026-12-29 quiet-skip amendment](decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352) changes how two Unreal cases are reported without changing a D-number.

#### [Amendment 2026-12-29: quiet skipped notes for two expected Unreal cases (#352)](decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352)

The [#385 mostly-unread voice-file amendment](decisions-amendments-december.md#amendment-2026-12-29-report-a-voice-file-mostly-not-turned-into-clips-385) adds a scan-failure requirement without changing a D-number.

#### [Amendment 2026-12-29: report a voice file mostly not turned into clips (#385)](decisions-amendments-december.md#amendment-2026-12-29-report-a-voice-file-mostly-not-turned-into-clips-385)

#### [Amendment 2026-12-30: report intact pak data that is not its flagged compression as unsupported (#375)](decisions-amendments-december.md#amendment-2026-12-30-report-intact-pak-data-that-is-not-its-flagged-compression-as-unsupported-375)

#### [Amendment 2026-12-30: report a cut-off modified-engine Unreal package as damaged (#411)](decisions-amendments-december.md#amendment-2026-12-30-report-a-cut-off-modified-engine-unreal-package-as-damaged-411)

#### [Amendment 2026-12-30: log empty SEAD placeholder sounds at debug level (#374)](decisions-amendments-december.md#amendment-2026-12-30-log-empty-sead-placeholder-sounds-at-debug-level-374)

#### [Amendment 2026-12-30: keep short xWMA audio at its decoded length (#400)](decisions-amendments-december.md#amendment-2026-12-30-keep-short-xwma-audio-at-its-decoded-length-400)

#### [Amendment 2026-12-30: quiet skipped notes for YS7_SAI tables (#384)](decisions-amendments-december.md#amendment-2026-12-30-quiet-skipped-notes-for-ys7_sai-tables-384)

#### [Amendment 2026-12-31: censor Ogg Vorbis by silencing packets (#470)](decisions-amendments-december.md#amendment-2026-12-31-censor-ogg-vorbis-by-silencing-packets-470)

#### [Amendment 2026-12-31: read raw ACM sounds that end early as far as they go (#446)](decisions-amendments-december.md#amendment-2026-12-31-read-raw-acm-sounds-that-end-early-as-far-as-they-go-446)

The [#385 skipped-clip amendment](decisions-amendments-december.md#amendment-2026-12-31-report-skipped-clips-in-headerless-opus-files-385) adds reporting for unread headerless Opus clips without changing a D-number.

#### [Amendment 2026-12-31: report skipped clips in headerless Opus files (#385)](decisions-amendments-december.md#amendment-2026-12-31-report-skipped-clips-in-headerless-opus-files-385)

#### [Amendment 2026-12-31: silence compressed Wwise Vorbis in place (#469)](decisions-amendments-december.md#amendment-2026-12-31-silence-compressed-wwise-vorbis-in-place-469)

#### [Amendment 2026-12-31: silence SEAD HCA frames in place (#521)](decisions-amendments-december.md#amendment-2026-12-31-silence-sead-hca-frames-in-place-521)

#### [Amendment 2026-12-31: refuse plan and Apply after speech-relevant game changes (#519)](decisions-amendments-december.md#amendment-2026-12-31-refuse-plan-and-apply-after-speech-relevant-game-changes-519)

#### [Amendment 2027-01-01: report audio decoder failures as unsupported (#444)](decisions-amendments-december.md#amendment-2027-01-01-report-audio-decoder-failures-as-unsupported-444)

#### [Amendment 2027-01-01: write an unencrypted SEAD mod pak for an encrypted-index pak (#521)](decisions-amendments-december.md#amendment-2027-01-01-write-an-unencrypted-sead-mod-pak-for-an-encrypted-index-pak-521)

For chronological records, read the [M1/M2 amendments](decisions-amendments-m1-m2.md), [December amendments](decisions-amendments-december.md), and the embedded [November 24 encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding), [draft publication](decisions-governance.md#amendment-2026-11-24-draft-first-publication), [November 26 CI baseline](decisions-governance.md#amendment-2026-11-26-four-vcpu-windows-ci-baseline), [November 28 external-tool decisions](decisions-governance.md#approved-external-tool-architecture-2026-11-28), and [December 2 M3 decisions](decisions-filtering.md#approved-m2-exit-and-m3-filtering-decisions-2026-12-02) as applicable. For licensing admission and distribution decisions, also read the [December 17 per-artifact maintainer licensing amendment](decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). For first-release gating and U1-U4 ownership, read the [December 19 amendment](decisions-amendments-december.md#amendment-2026-12-19-first-release-gate-and-u1-u4-ownership-120-160) together with the [December 23 ownership-split amendment](decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210). For the current v1 catalog benign-set interpretation and #92 disposition, also read the [December 17 catalog clarification](decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92). For production word-matcher choices and shipped-catalog loading, read the [December 23 #95 amendment](decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95), implementing the [#108 phrase-level censoring unit amendment](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108).

For speech recognition, alignment, job execution and context judgment, read the [CPU-only amendment](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu), [audio limit and per-core worker default](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default), [2026-12-27 long-clip amendment](decisions-amendments-december.md#amendment-2026-12-27-long-clips-are-analyzed-in-pieces-286), [2026-12-28 configurable clip maximum (#307)](decisions-amendments-december.md#amendment-2026-12-28-the-maximum-clip-length-for-speech-analysis-is-a-limit-setting-307), and [2026-12-30 in-flight accounting amendment (#381)](decisions-amendments-december.md#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381). Historical GPU/Vulkan/Whisper/WebGPU provisions are not active obligations. See the [coverage index](decision-coverage.md) and [outstanding register](../../.agents/current-state.md#deferred-verification).

The linked headings below retain original heading text and order for old fragment links. Follow the heading to the relocated record. Pinned historical links remain unchanged; old unpinned line-number links cannot redirect.

## [Agreed decisions](decisions-history.md#agreed-decisions)

### [D01 — Simpler installation recovery](decisions-native-boundaries.md#d01--simpler-installation-recovery)

Coverage: [D01](decision-coverage-native-boundaries.md#d01).

### [D02 — Shared installation authority](decisions-native-boundaries.md#d02--shared-installation-authority)

Coverage: [D02](decision-coverage-native-boundaries.md#d02).


### [D03 — Minimal plugin contract with optional capabilities](decisions-native-boundaries.md#d03--minimal-plugin-contract-with-optional-capabilities)

Coverage: [D03](decision-coverage-native-boundaries.md#d03).

Related records: [11-26 Scan contract and first native format](decisions-amendments-m1-m2.md#amendment-2026-11-26-scan-contract-and-first-native-format) · [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 video-game plugin format and scanning layout](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout).

### [D04 — Content-neutral Segment](decisions-native-boundaries.md#d04--content-neutral-segment)

Coverage: [D04](decision-coverage-native-boundaries.md#d04).

### [D05 — Strict audio fidelity and engine compatibility](decisions-native-boundaries.md#d05--strict-audio-fidelity-and-engine-compatibility)

Coverage: [D05](decision-coverage-native-boundaries.md#d05).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [12-31 Ogg Vorbis (#470)](decisions-amendments-december.md#amendment-2026-12-31-censor-ogg-vorbis-by-silencing-packets-470) · [12-31 compressed Wwise Vorbis (#469)](decisions-amendments-december.md#amendment-2026-12-31-silence-compressed-wwise-vorbis-in-place-469) · [12-31 SEAD HCA (#521)](decisions-amendments-december.md#amendment-2026-12-31-silence-sead-hca-frames-in-place-521).

### [D06 — Bounded temporary WAV workflow](decisions-native-boundaries.md#d06--bounded-temporary-wav-workflow)

Coverage: [D06](decision-coverage-native-boundaries.md#d06).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

#### [Amendment (2026-11-24): replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding)

### [D07 — Plugin-owned native asset grouping](decisions-native-boundaries.md#d07--plugin-owned-native-asset-grouping)

Coverage: [D07](decision-coverage-native-boundaries.md#d07).

Related records: [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity).

### [D08 — Plugin coordinates reconstruction; shared audio functions perform censorship](decisions-native-boundaries.md#d08--plugin-coordinates-reconstruction-shared-audio-functions-perform-censorship)

Coverage: [D08](decision-coverage-native-boundaries.md#d08).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity).

## [Working boundaries (not independently finalized)](decisions-history.md#working-boundaries-not-independently-finalized)

## [D09 — Core passes concrete editing instructions](decisions-native-boundaries.md#d09--core-passes-concrete-editing-instructions)

Coverage: [D09](decision-coverage-native-boundaries.md#d09).

Related records: [12-02 D177](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets).

## [D10 — Reject edits when scanned source content changes](decisions-native-boundaries.md#d10--reject-edits-when-scanned-source-content-changes)

Coverage: [D10](decision-coverage-native-boundaries.md#d10).

Related records: [11-25 Source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity) · [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D11 — Invalidate scan results by affected source asset](decisions-native-boundaries.md#d11--invalidate-scan-results-by-affected-source-asset)

Coverage: [D11](decision-coverage-native-boundaries.md#d11).

Related records: [11-25 Source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity) · [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D12 — Plugins identify and fingerprint source assets](decisions-native-boundaries.md#d12--plugins-identify-and-fingerprint-source-assets)

Coverage: [D12](decision-coverage-native-boundaries.md#d12).

Related records: [11-25 Source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity) · [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D13 — Plugins assign stable opaque segment IDs](decisions-native-boundaries.md#d13--plugins-assign-stable-opaque-segment-ids)

Coverage: [D13](decision-coverage-native-boundaries.md#d13).

Related records: [11-25 Source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity) · [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D14 — Scan original content, not installed censored replacements](decisions-native-boundaries.md#d14--scan-original-content-not-installed-censored-replacements)

Coverage: [D14](decision-coverage-native-boundaries.md#d14).

Related records: [11-25 Source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity) · [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D15 — Shared infrastructure resolves verified originals for plugins](decisions-native-boundaries.md#d15--shared-infrastructure-resolves-verified-originals-for-plugins)

Coverage: [D15](decision-coverage-native-boundaries.md#d15).

Related records: [11-25 Source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity) · [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D16 — One video-game content plugin with internal engine adapters](decisions-native-boundaries.md#d16--one-video-game-content-plugin-with-internal-engine-adapters)

Coverage: [D16](decision-coverage-native-boundaries.md#d16).

Related records: [11-26 Scan contract and first native format](decisions-amendments-m1-m2.md#amendment-2026-11-26-scan-contract-and-first-native-format) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 video-game plugin format and scanning layout](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout) · [11-30 standalone PCM WAV as the next native audio format](decisions-amendments-m1-m2.md#amendment-2026-11-30-standalone-pcm-wav-as-the-next-native-audio-format).

## [D17 — Plugins propose destinations; shared installation infrastructure validates and writes](decisions-native-boundaries.md#d17--plugins-propose-destinations-shared-installation-infrastructure-validates-and-writes)

Coverage: [D17](decision-coverage-native-boundaries.md#d17).

Later amendment: [2026-12-30 first usable version choices (#449)](decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449).

Related records: [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28).

## [D18 — Plugin returns small declarative installation plan](decisions-native-boundaries.md#d18--plugin-returns-small-declarative-installation-plan)

Coverage: [D18](decision-coverage-native-boundaries.md#d18).

Later amendment: [2026-12-30 game-file replacement in an experimental installation (#449)](decisions-amendments-december.md#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449).

Related records: [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28).

## [D19 — Small per-installation manifest for ownership and recovery](decisions-native-boundaries.md#d19--small-per-installation-manifest-for-ownership-and-recovery)

Coverage: [D19](decision-coverage-native-boundaries.md#d19).

Later amendment: [2026-12-30 first usable version choices (#449)](decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449).

Related records: [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints).

## [D20 — Keep Segment content-neutral; store source dependencies in scanning metadata](decisions-native-boundaries.md#d20--keep-segment-content-neutral-store-source-dependencies-in-scanning-metadata)

Coverage: [D20](decision-coverage-native-boundaries.md#d20).

Related records: [11-25 Source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity) · [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01).

## [D21 — Keep ASR transcripts and word timings in separate scan results](decisions-native-boundaries.md#d21--keep-asr-transcripts-and-word-timings-in-separate-scan-results)

Coverage: [D21](decision-coverage-native-boundaries.md#d21).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results).

## [D22 — Audio instructions use time ranges; shared PCM editor resolves sample frames](decisions-native-boundaries.md#d22--audio-instructions-use-time-ranges-shared-pcm-editor-resolves-sample-frames)

Coverage: [D22](decision-coverage-native-boundaries.md#d22).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [12-02 D177](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets).

## [D23 — Text edit ranges use Python Unicode string indices into exact source text](decisions-native-boundaries.md#d23--text-edit-ranges-use-python-unicode-string-indices-into-exact-source-text)

Coverage: [D23](decision-coverage-native-boundaries.md#d23).

Related records: [12-02 D177](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets).

## [D24 — Native reconstruction and validation must all succeed before installation](decisions-native-boundaries.md#d24--native-reconstruction-and-validation-must-all-succeed-before-installation)

Coverage: [D24](decision-coverage-native-boundaries.md#d24).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28).

## [D25 — Python-first with replaceable compiled components](decisions-identity.md#d25--python-first-with-replaceable-compiled-components)

Coverage: [D25](decision-coverage-identity.md#d25).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [11-29 video-game plugin format and scanning layout](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout).

## [D26 — Segment represents any independently filterable occurrence](decisions-identity.md#d26--segment-represents-any-independently-filterable-occurrence)

Coverage: [D26](decision-coverage-identity.md#d26).

## [D27 — Keep Segment as an identity-only class](decisions-identity.md#d27--keep-segment-as-an-identity-only-class)

Coverage: [D27](decision-coverage-identity.md#d27).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D28 — Segment identifiers are scoped to a content item](decisions-identity.md#d28--segment-identifiers-are-scoped-to-a-content-item)

Coverage: [D28](decision-coverage-identity.md#d28).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D29 — Content IDs identify compatible occurrence namespaces](decisions-identity.md#d29--content-ids-identify-compatible-occurrence-namespaces)

Coverage: [D29](decision-coverage-identity.md#d29).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01).

## [D30 — Scan-scoped mapping for exact source-backed text](decisions-identity.md#d30--scan-scoped-mapping-for-exact-source-backed-text)

Coverage: [D30](decision-coverage-identity.md#d30).

Related records: [11-29 video-game plugin format and scanning layout](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout).

## [D31 — One immutable SpeechAnalysisResult per speech segment](decisions-identity.md#d31--one-immutable-speechanalysisresult-per-speech-segment)

Coverage: [D31](decision-coverage-identity.md#d31).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results).

## [D32 — Floating-point seconds for segment-relative word timings](decisions-audio-editing.md#d32--floating-point-seconds-for-segment-relative-word-timings)

Coverage: [D32](decision-coverage-audio-editing.md#d32).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [12-02 D177](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets).

## [D33 — Round audio censorship boundaries outward to whole sample frames](decisions-audio-editing.md#d33--round-audio-censorship-boundaries-outward-to-whole-sample-frames)

Coverage: [D33](decision-coverage-audio-editing.md#d33).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding).

## [D34 — User-configurable before/after censorship safety margins](decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins)

Coverage: [D34](decision-coverage-audio-editing.md#d34).

Related records: [12-02 D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-22 neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124).

## [D35 — Limit audio censorship safety margins to segment boundaries](decisions-audio-editing.md#d35--limit-audio-censorship-safety-margins-to-segment-boundaries)

Coverage: [D35](decision-coverage-audio-editing.md#d35).

Related records: [12-02 D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-22 neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124).

## [D36 — Merge overlapping or touching audio censorship intervals before PCM editing](decisions-audio-editing.md#d36--merge-overlapping-or-touching-audio-censorship-intervals-before-pcm-editing)

Coverage: [D36](decision-coverage-audio-editing.md#d36).

Related records: [12-02 D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124) · [12-28 #243 margins and targets](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243).

## [D37 — One user-configurable fade duration for audio censorship transitions](decisions-audio-editing.md#d37--one-user-configurable-fade-duration-for-audio-censorship-transitions)

Coverage: [D37](decision-coverage-audio-editing.md#d37).

Related records: [12-02 D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124).

## [D38 — Place censorship fades only within available safety-margin regions](decisions-audio-editing.md#d38--place-censorship-fades-only-within-available-safety-margin-regions)

Coverage: [D38](decision-coverage-audio-editing.md#d38).

Related records: [12-02 D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-22 neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124).

## [D39 — Three selectable fade curves, cosine by default](decisions-audio-editing.md#d39--three-selectable-fade-curves-cosine-by-default)

Coverage: [D39](decision-coverage-audio-editing.md#d39).

Related records: [12-02 D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124).

## [D40 — Global audio censorship defaults with optional per-content overrides](decisions-audio-editing.md#d40--global-audio-censorship-defaults-with-optional-per-content-overrides)

Coverage: [D40](decision-coverage-audio-editing.md#d40).

Related records: [12-02 D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities).

## [D41 — Per-setting inheritance for content-specific audio configuration](decisions-audio-editing.md#d41--per-setting-inheritance-for-content-specific-audio-configuration)

Coverage: [D41](decision-coverage-audio-editing.md#d41).

Related records: [12-02 D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities).

## [D42 — Explicit reapplication when effective audio censorship settings change](decisions-audio-editing.md#d42--explicit-reapplication-when-effective-audio-censorship-settings-change)

Coverage: [D42](decision-coverage-audio-editing.md#d42).

Related records: [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints) · [12-02 D181](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation).

## [D43 — Persist effective audio-settings snapshots in installation recovery metadata](decisions-audio-editing.md#d43--persist-effective-audio-settings-snapshots-in-installation-recovery-metadata)

Coverage: [D43](decision-coverage-audio-editing.md#d43).

## [D44 — Reject prepared filtered assets when effective audio settings become stale](decisions-audio-editing.md#d44--reject-prepared-filtered-assets-when-effective-audio-settings-become-stale)

Coverage: [D44](decision-coverage-audio-editing.md#d44).

Related records: [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints) · [12-02 D181](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation).

## [D45 — Reuse valid scan and speech-analysis results when censorship settings change](decisions-audio-editing.md#d45--reuse-valid-scan-and-speech-analysis-results-when-censorship-settings-change)

Coverage: [D45](decision-coverage-audio-editing.md#d45).

Related records: [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [12-02 D181](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation).

## [D46 — Track relevant speech-analysis inputs for cached-result validity](decisions-speech.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity)

Coverage: [D46](decision-coverage-speech.md#d46).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-27 Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device) · [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution) · [12-06 worker cap/resampler](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) · [12-08 audio limit/worker default](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default).

## [D47 — Application-managed speech-recognition model selection](decisions-speech.md#d47--application-managed-speech-recognition-model-selection)

Coverage: [D47](decision-coverage-speech.md#d47).

Related records: [11-26 Speech model/runtime comparison remains open](decisions-amendments-m1-m2.md#amendment-2026-11-26-speech-modelruntime-comparison-remains-open) · [11-26 Pin model artifact provenance in the repository](decisions-amendments-m1-m2.md#amendment-2026-11-26-pin-model-artifact-provenance-in-the-repository) · [11-27 Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device) · [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu).

## [D48 — Automatic GPU-preferred inference with explicit device overrides](decisions-speech.md#d48--automatic-gpu-preferred-inference-with-explicit-device-overrides)

Coverage: [D48](decision-coverage-speech.md#d48).

Related records: [11-26 Speech model/runtime comparison remains open](decisions-amendments-m1-m2.md#amendment-2026-11-26-speech-modelruntime-comparison-remains-open) · [11-27 Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu).

## [D49 — No silent fallback for explicitly selected GPU](decisions-speech.md#d49--no-silent-fallback-for-explicitly-selected-gpu)

Coverage: [D49](decision-coverage-speech.md#d49).

Related records: [11-26 Speech model/runtime comparison remains open](decisions-amendments-m1-m2.md#amendment-2026-11-26-speech-modelruntime-comparison-remains-open) · [11-27 Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu).

## [D50 — Reuse speech analysis across equivalent CPU/GPU execution](decisions-speech.md#d50--reuse-speech-analysis-across-equivalent-cpugpu-execution)

Coverage: [D50](decision-coverage-speech.md#d50).

Related records: [11-27 Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution) · [12-06 worker cap/resampler](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) · [12-08 audio limit/worker default](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default).

## [D51 — English-only initial filtering with language-extensible foundations](decisions-language.md#d51--english-only-initial-filtering-with-language-extensible-foundations)

Coverage: [D51](decision-coverage-language.md#d51).

Related records: [11-27 Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device) · [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) · [12-10 language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96).

## [D52 — Attempt English filtering for unknown-language content with coverage warning](decisions-language.md#d52--attempt-english-filtering-for-unknown-language-content-with-coverage-warning)

Coverage: [D52](decision-coverage-language.md#d52).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-10 language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96) · [12-28 independent per-modality isolation](decisions-amendments-december.md#amendment-2026-12-28-mixed-language-isolation-is-independent-per-modality-d55).

## [D53 — Mixed-language content: language handling per independently filterable occurrence](decisions-language.md#d53--mixed-language-content-language-handling-per-independently-filterable-occurrence)

Coverage: [D53](decision-coverage-language.md#d53).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation).

## [D54 — Establish content language from reliable metadata plus cautious heuristics](decisions-language.md#d54--establish-content-language-from-reliable-metadata-plus-cautious-heuristics)

Coverage: [D54](decision-coverage-language.md#d54).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-10 language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96) · [12-23 `jp` directory (#153)](decisions-amendments-december.md#amendment-2026-12-23-treat-a-jp-directory-as-japanese-153).

#### [Amendment 2026-12-23: treat a `jp` directory as Japanese (#153)](decisions-amendments-december.md#amendment-2026-12-23-treat-a-jp-directory-as-japanese-153)

## [D55 — Safely isolate English portions within a known mixed-language occurrence](decisions-language.md#d55--safely-isolate-english-portions-within-a-known-mixed-language-occurrence)

Coverage: [D55](decision-coverage-language.md#d55).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-10 language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96).

## [D56 — Per-content language-coverage summary with optional occurrence details](decisions-language.md#d56--per-content-language-coverage-summary-with-optional-occurrence-details)

Coverage: [D56](decision-coverage-language.md#d56).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation).

## [D57 — Language-coverage warnings do not block otherwise safe installation](decisions-language.md#d57--language-coverage-warnings-do-not-block-otherwise-safe-installation)

Coverage: [D57](decision-coverage-language.md#d57).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation).

## [D58 — Shared language interpretation with optional content-plugin evidence](decisions-language.md#d58--shared-language-interpretation-with-optional-content-plugin-evidence)

Coverage: [D58](decision-coverage-language.md#d58).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-10 language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96).

## [D59 — Outdate installed filtering when effective language assessment alters coverage or edits](decisions-language.md#d59--outdate-installed-filtering-when-effective-language-assessment-alters-coverage-or-edits)

Coverage: [D59](decision-coverage-language.md#d59).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-02 D181](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation).

## [D60 — Reject prepared installation outputs with stale effective language assessments](decisions-language.md#d60--reject-prepared-installation-outputs-with-stale-effective-language-assessments)

Coverage: [D60](decision-coverage-language.md#d60).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-02 D181](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation).

## [D61 — Existing scan metadata and compact effective language-outcome fingerprints](decisions-language.md#d61--existing-scan-metadata-and-compact-effective-language-outcome-fingerprints)

Coverage: [D61](decision-coverage-language.md#d61).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation).

## [D62 — Reassess affected language outcomes when evidence or interpretation rules change](decisions-language.md#d62--reassess-affected-language-outcomes-when-evidence-or-interpretation-rules-change)

Coverage: [D62](decision-coverage-language.md#d62).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation).

## [D63 — Small effective language-interpretation rules signature for reassessment](decisions-language.md#d63--small-effective-language-interpretation-rules-signature-for-reassessment)

Coverage: [D63](decision-coverage-language.md#d63).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation).

## [D64 — Optional language hints as small asset- or segment-scoped scan mappings](decisions-language.md#d64--optional-language-hints-as-small-asset--or-segment-scoped-scan-mappings)

Coverage: [D64](decision-coverage-language.md#d64).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-10 language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96).

## [D65 — Deterministic per-segment effective language-outcome fingerprints](decisions-language.md#d65--deterministic-per-segment-effective-language-outcome-fingerprints)

Coverage: [D65](decision-coverage-language.md#d65).

Related records: [12-02 D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) · [12-10 language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96).

## [D66 — Small immutable recognized word-timing objects](decisions-speech.md#d66--small-immutable-recognized-word-timing-objects)

Coverage: [D66](decision-coverage-speech.md#d66).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29).

## [D67 — Optional word-level alignment score; separate match-decision confidence](decisions-speech.md#d67--optional-word-level-alignment-score-separate-match-decision-confidence)

Coverage: [D67](decision-coverage-speech.md#d67).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-02 D173](decisions-filtering.md#d173--deterministic-matching-and-contextual-classification-routing).

## [D68 — Validate word timings and speech results without imposing perfect alignment](decisions-speech.md#d68--validate-word-timings-and-speech-results-without-imposing-perfect-alignment)

Coverage: [D68](decision-coverage-speech.md#d68).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

## [D69 — Preserve partial speech analysis and track unaligned words without unsafe edits](decisions-speech.md#d69--preserve-partial-speech-analysis-and-track-unaligned-words-without-unsafe-edits)

Coverage: [D69](decision-coverage-speech.md#d69).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

## [D70 — Store unaligned words as a small mapping within SpeechAnalysisResult](decisions-speech.md#d70--store-unaligned-words-as-a-small-mapping-within-speechanalysisresult)

Coverage: [D70](decision-coverage-speech.md#d70).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

## [D71 — Use one ordered recognized-word sequence with paired optional timestamps](decisions-speech.md#d71--use-one-ordered-recognized-word-sequence-with-paired-optional-timestamps)

Coverage: [D71](decision-coverage-speech.md#d71).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

## [D72 — Explicit whole-segment fallback for required unaligned audio censorship](decisions-speech.md#d72--explicit-whole-segment-fallback-for-required-unaligned-audio-censorship)

Coverage: [D72](decision-coverage-speech.md#d72).

Related records: [11-25 Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D73 — Bind whole-segment censorship approval to source audio and scope](decisions-speech.md#d73--bind-whole-segment-censorship-approval-to-source-audio-and-scope)

Coverage: [D73](decision-coverage-speech.md#d73).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D74 — Present unresolved required censorship edits in normal review](decisions-speech.md#d74--present-unresolved-required-censorship-edits-in-normal-review)

Coverage: [D74](decision-coverage-speech.md#d74).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D75 — Prefer validated precise word-level censorship over whole-segment fallback](decisions-speech.md#d75--prefer-validated-precise-word-level-censorship-over-whole-segment-fallback)

Coverage: [D75](decision-coverage-speech.md#d75).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D76 — Consolidate required unaligned words into one segment-level fallback](decisions-speech.md#d76--consolidate-required-unaligned-words-into-one-segment-level-fallback)

Coverage: [D76](decision-coverage-speech.md#d76).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D77 — Permit one bounded optional speech-alignment retry](decisions-speech.md#d77--permit-one-bounded-optional-speech-alignment-retry)

Coverage: [D77](decision-coverage-speech.md#d77).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery).

## [D78 — Preserve valid initial word timings and fill only reliable gaps](decisions-speech.md#d78--preserve-valid-initial-word-timings-and-fill-only-reliable-gaps)

Coverage: [D78](decision-coverage-speech.md#d78).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery).

## [D79 — Trigger alignment retry only for required unaligned censorship edits](decisions-speech.md#d79--trigger-alignment-retry-only-for-required-unaligned-censorship-edits)

Coverage: [D79](decision-coverage-speech.md#d79).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery).

## [D80 — Cache alignment retry outcomes by source and effective configuration](decisions-speech.md#d80--cache-alignment-retry-outcomes-by-source-and-effective-configuration)

Coverage: [D80](decision-coverage-speech.md#d80).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery).

## [D81 — Bound optional alignment retries and preserve valid analysis on timeout](decisions-speech.md#d81--bound-optional-alignment-retries-and-preserve-valid-analysis-on-timeout)

Coverage: [D81](decision-coverage-speech.md#d81).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D82 — Allow explicit bounded manual alignment retry after timeout](decisions-speech.md#d82--allow-explicit-bounded-manual-alignment-retry-after-timeout)

Coverage: [D82](decision-coverage-speech.md#d82).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery).

## [D83 — Keep manual timeout retries user-driven and nonconcurrent without a count cap](decisions-speech.md#d83--keep-manual-timeout-retries-user-driven-and-nonconcurrent-without-a-count-cap)

Coverage: [D83](decision-coverage-speech.md#d83).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery).

## [D84 — Treat user cancellation of alignment retry as a distinct nonfailure outcome](decisions-speech.md#d84--treat-user-cancellation-of-alignment-retry-as-a-distinct-nonfailure-outcome)

Coverage: [D84](decision-coverage-speech.md#d84).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery).

## [D85 — Separate logical cancellation from physical provider concurrency](decisions-speech.md#d85--separate-logical-cancellation-from-physical-provider-concurrency)

Coverage: [D85](decision-coverage-speech.md#d85).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

## [D86 — Allow one cancellable pending explicit alignment retry while resources are unavailable](decisions-speech.md#d86--allow-one-cancellable-pending-explicit-alignment-retry-while-resources-are-unavailable)

Coverage: [D86](decision-coverage-speech.md#d86).

Related records: [12-02 D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D87 — Introduce a lightweight, persistence-ready shared in-process job queue](decisions-jobs.md#d87--introduce-a-lightweight-persistence-ready-shared-in-process-job-queue)

Coverage: [D87](decision-coverage-jobs.md#d87).

Related records: [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D88 — Use resource-aware FIFO scheduling without initial priority classes](decisions-jobs.md#d88--use-resource-aware-fifo-scheduling-without-initial-priority-classes)

Coverage: [D88](decision-coverage-jobs.md#d88).

Related records: [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D89 — Use named resource categories with configurable concurrency limits](decisions-jobs.md#d89--use-named-resource-categories-with-configurable-concurrency-limits)

Coverage: [D89](decision-coverage-jobs.md#d89).

Related records: [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution) · [12-06 worker cap/resampler](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-08 audio limit/worker default](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default).

## [D90 — Use one-time hardware-informed concurrency defaults with independent provider safety constraints](decisions-jobs.md#d90--use-one-time-hardware-informed-concurrency-defaults-with-independent-provider-safety-constraints)

Coverage: [D90](decision-coverage-jobs.md#d90).

Related records: [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution) · [12-06 worker cap/resampler](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) · [12-08 audio limit/worker default](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default).

## [D91 — Resolve each job's execution plan and resource requirements at submission](decisions-jobs.md#d91--resolve-each-jobs-execution-plan-and-resource-requirements-at-submission)

Coverage: [D91](decision-coverage-jobs.md#d91).

Related records: [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution) · [12-06 worker cap/resampler](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) · [12-08 audio limit/worker default](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default).

## [D92 — Preserve valid queued execution plans across user preference changes](decisions-jobs.md#d92--preserve-valid-queued-execution-plans-across-user-preference-changes)

Coverage: [D92](decision-coverage-jobs.md#d92).

Related records: [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu).

## [D93 — Keep queued and long-running scan jobs free of blanket wall-clock expiration](decisions-jobs.md#d93--keep-queued-and-long-running-scan-jobs-free-of-blanket-wall-clock-expiration)

Coverage: [D93](decision-coverage-jobs.md#d93).

Related records: [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution) · [12-06 worker cap/resampler](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation).

## [D94 — Report potential stalls without automatically terminating long-running jobs](decisions-jobs.md#d94--report-potential-stalls-without-automatically-terminating-long-running-jobs)

Coverage: [D94](decision-coverage-jobs.md#d94).

Related records: [11-27 Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D95 — Allow optional structured job progress and distinct activity signals](decisions-jobs.md#d95--allow-optional-structured-job-progress-and-distinct-activity-signals)

Coverage: [D95](decision-coverage-jobs.md#d95).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D96 — Use optional job-execution progress callbacks or event sinks](decisions-jobs.md#d96--use-optional-job-execution-progress-callbacks-or-event-sinks)

Coverage: [D96](decision-coverage-jobs.md#d96).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D97 — Show measurable per-stage progress and only defensible overall percentages](decisions-jobs.md#d97--show-measurable-per-stage-progress-and-only-defensible-overall-percentages)

Coverage: [D97](decision-coverage-jobs.md#d97).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D98 — Coalesce routine progress updates while promptly showing important status changes](decisions-jobs.md#d98--coalesce-routine-progress-updates-while-promptly-showing-important-status-changes)

Coverage: [D98](decision-coverage-jobs.md#d98).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D99 — Display counts without provisional percentages during dynamic work discovery](decisions-jobs.md#d99--display-counts-without-provisional-percentages-during-dynamic-work-discovery)

Coverage: [D99](decision-coverage-jobs.md#d99).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D100 — Keep job lifecycle states small and expose distinct status details](decisions-jobs.md#d100--keep-job-lifecycle-states-small-and-expose-distinct-status-details)

Coverage: [D100](decision-coverage-jobs.md#d100).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 speech throughput/preparation](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D101 — Do not automatically retry failed jobs in the shared queue](decisions-jobs.md#d101--do-not-automatically-retry-failed-jobs-in-the-shared-queue)

Coverage: [D101](decision-coverage-jobs.md#d101).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D102 — Give each authorized retry a new linked job identity](decisions-jobs.md#d102--give-each-authorized-retry-a-new-linked-job-identity)

Coverage: [D102](decision-coverage-jobs.md#d102).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D103 — Warn before intentional shutdown with active jobs and cancel orderly on confirmation](decisions-jobs.md#d103--warn-before-intentional-shutdown-with-active-jobs-and-cancel-orderly-on-confirmation)

Coverage: [D103](decision-coverage-jobs.md#d103).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D104 — Graceful shutdown with user-controlled waiting or force quit](decisions-jobs.md#d104--graceful-shutdown-with-user-controlled-waiting-or-force-quit)

Coverage: [D104](decision-coverage-jobs.md#d104).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D105 — Isolate uncommitted artifacts and recover only validated results after interruption](decisions-storage.md#d105--isolate-uncommitted-artifacts-and-recover-only-validated-results-after-interruption)

Coverage: [D105](decision-coverage-storage.md#d105).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D106 — Stage per job and atomically publish each independently validated result](decisions-storage.md#d106--stage-per-job-and-atomically-publish-each-independently-validated-result)

Coverage: [D106](decision-coverage-storage.md#d106).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints).

## [D107 — Identify abandoned staging by explicit ownership and conservative process checks](decisions-storage.md#d107--identify-abandoned-staging-by-explicit-ownership-and-conservative-process-checks)

Coverage: [D107](decision-coverage-storage.md#d107).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints).

## [D108 — Publish immutable validated result bundles atomically when supported](decisions-storage.md#d108--publish-immutable-validated-result-bundles-atomically-when-supported)

Coverage: [D108](decision-coverage-storage.md#d108).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints).

## [D109 — Stage on destination filesystem and fail safely without atomic publication](decisions-storage.md#d109--stage-on-destination-filesystem-and-fail-safely-without-atomic-publication)

Coverage: [D109](decision-coverage-storage.md#d109).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints).

## [D110 — Atomically select the current immutable result bundle via a small manifest](decisions-storage.md#d110--atomically-select-the-current-immutable-result-bundle-via-a-small-manifest)

Coverage: [D110](decision-coverage-storage.md#d110).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01) · [12-02 D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints).

## [D111 — Safely clean superseded bundles with optional bounded cache retention](decisions-storage.md#d111--safely-clean-superseded-bundles-with-optional-bounded-cache-retention)

Coverage: [D111](decision-coverage-storage.md#d111).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01).

## [D112 — Protect bundle readers with lightweight references and race-safe cleanup](decisions-storage.md#d112--protect-bundle-readers-with-lightweight-references-and-race-safe-cleanup)

Coverage: [D112](decision-coverage-storage.md#d112).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-01 Issue #55](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01).

## [D113 — Evict eligible reusable cached bundles using least-recently-used ordering](decisions-storage.md#d113--evict-eligible-reusable-cached-bundles-using-least-recently-used-ordering)

Coverage: [D113](decision-coverage-storage.md#d113).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice).

## [D114 — Fixed 5 GiB default budget for optional reusable result cache](decisions-storage.md#d114--fixed-5-gib-default-budget-for-optional-reusable-result-cache)

Coverage: [D114](decision-coverage-storage.md#d114).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice).

## [D115 — Store LRU reuse recency in a small persistent application-managed index](decisions-storage.md#d115--store-lru-reuse-recency-in-a-small-persistent-application-managed-index)

Coverage: [D115](decision-coverage-storage.md#d115).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice).

## [D116 — Coalesce LRU recency updates and atomically publish index snapshots where supported](decisions-storage.md#d116--coalesce-lru-recency-updates-and-atomically-publish-index-snapshots-where-supported)

Coverage: [D116](decision-coverage-storage.md#d116).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice).

## [D117 — Rank unknown cache-reuse recency as oldest among independently eligible eviction candidates](decisions-storage.md#d117--rank-unknown-cache-reuse-recency-as-oldest-among-independently-eligible-eviction-candidates)

Coverage: [D117](decision-coverage-storage.md#d117).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice).

## [D118 — Flush dirty LRU index snapshots approximately every 60 seconds](decisions-storage.md#d118--flush-dirty-lru-index-snapshots-approximately-every-60-seconds)

Coverage: [D118](decision-coverage-storage.md#d118).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice).

## [D119 — Account for optional cached result storage using logical file sizes](decisions-storage.md#d119--account-for-optional-cached-result-storage-using-logical-file-sizes)

Coverage: [D119](decision-coverage-storage.md#d119).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice).

## [D120 — Maintain optional cache usage with event-driven accounting and safe reconciliation](decisions-storage.md#d120--maintain-optional-cache-usage-with-event-driven-accounting-and-safe-reconciliation)

Coverage: [D120](decision-coverage-storage.md#d120).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice).

## [D121 — Run optional-cache eviction opportunistically without blocking ordinary work](decisions-storage.md#d121--run-optional-cache-eviction-opportunistically-without-blocking-ordinary-work)

Coverage: [D121](decision-coverage-storage.md#d121).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D122 — Respond to low filesystem space with expedited safe optional-cache cleanup](decisions-storage.md#d122--respond-to-low-filesystem-space-with-expedited-safe-optional-cache-cleanup)

Coverage: [D122](decision-coverage-storage.md#d122).

Related records: [11-26 Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice) · [12-05 serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution).

## [D123 — Use bounded preflight free-space estimates plus runtime failure safeguards](decisions-storage.md#d123--use-bounded-preflight-free-space-estimates-plus-runtime-failure-safeguards)

Coverage: [D123](decision-coverage-storage.md#d123).

Related amendment: [temporary disk space checks for scan and speech analysis (#282)](decisions-amendments-december.md#amendment-2026-12-27-temporary-disk-space-checks-for-scan-and-speech-analysis-282).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding).

## [D124 — Proceed cautiously when storage requirements cannot be bounded reliably](decisions-storage.md#d124--proceed-cautiously-when-storage-requirements-cannot-be-bounded-reliably)

Coverage: [D124](decision-coverage-storage.md#d124).

#### [Amendment 2026-12-27: temporary disk space checks for scan and speech analysis (#282)](decisions-amendments-december.md#amendment-2026-12-27-temporary-disk-space-checks-for-scan-and-speech-analysis-282)

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding).

## [D125 — Validate committed result manifests and bundles after power loss; do not guarantee durability](decisions-storage.md#d125--validate-committed-result-manifests-and-bundles-after-power-loss-do-not-guarantee-durability)

Coverage: [D125](decision-coverage-storage.md#d125).

## [D126 — Validate published result bundles on demand before first reuse after restart](decisions-storage.md#d126--validate-published-result-bundles-on-demand-before-first-reuse-after-restart)

Coverage: [D126](decision-coverage-storage.md#d126).

## [D127 — Reuse successful bundle validation within one session with explicit invalidation](decisions-storage.md#d127--reuse-successful-bundle-validation-within-one-session-with-explicit-invalidation)

Coverage: [D127](decision-coverage-storage.md#d127).

## [D128 — Detect unexpected changes to immutable published results without continuous monitoring](decisions-storage.md#d128--detect-unexpected-changes-to-immutable-published-results-without-continuous-monitoring)

Coverage: [D128](decision-coverage-storage.md#d128).

## [D129 — Verify immutable published bundles using deterministic per-file SHA-256 manifests](decisions-storage.md#d129--verify-immutable-published-bundles-using-deterministic-per-file-sha-256-manifests)

Coverage: [D129](decision-coverage-storage.md#d129).

## [D130 — Use deterministic versioned UTF-8 JSON for immutable bundle integrity metadata](decisions-storage.md#d130--use-deterministic-versioned-utf-8-json-for-immutable-bundle-integrity-metadata)

Coverage: [D130](decision-coverage-storage.md#d130).

## [D131 — Prefer basic controlled-root filesystem safety; defer advanced path-race defenses](decisions-storage.md#d131--prefer-basic-controlled-root-filesystem-safety-defer-advanced-path-race-defenses)

Coverage: [D131](decision-coverage-storage.md#d131).

## [D132 — Prohibit maintained game-specific knowledge in the codebase](decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase)

Coverage: [D132](decision-coverage-discovery.md#d132).

Related records: [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity) · [11-26 Scan contract and first native format](decisions-amendments-m1-m2.md#amendment-2026-11-26-scan-contract-and-first-native-format) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 video-game plugin format and scanning layout](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout) · [11-30 standalone PCM WAV as the next native audio format](decisions-amendments-m1-m2.md#amendment-2026-11-30-standalone-pcm-wav-as-the-next-native-audio-format).

Related record: [12-23 general format-code reuse permission](decisions-amendments-december.md#amendment-2026-12-23-reuse-general-format-code-from-hushpatch-under-apache-20-64).

## [D133 — Discover game capabilities from observed evidence; fail conservatively](decisions-discovery.md#d133--discover-game-capabilities-from-observed-evidence-fail-conservatively)

Coverage: [D133](decision-coverage-discovery.md#d133).

Related records: [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity) · [11-26 Scan contract and first native format](decisions-amendments-m1-m2.md#amendment-2026-11-26-scan-contract-and-first-native-format) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 video-game plugin format and scanning layout](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout) · [11-30 standalone PCM WAV as the next native audio format](decisions-amendments-m1-m2.md#amendment-2026-11-30-standalone-pcm-wav-as-the-next-native-audio-format).

Related record: [12-23 general format-code reuse permission](decisions-amendments-december.md#amendment-2026-12-23-reuse-general-format-code-from-hushpatch-under-apache-20-64).

## [D134 — Permit local user-supplied decryption keys for discovered encrypted content](decisions-discovery.md#d134--permit-local-user-supplied-decryption-keys-for-discovered-encrypted-content)

Coverage: [D134](decision-coverage-discovery.md#d134).

Related records: [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [2027-01-01 SEAD encrypted-index amendment (#521)](decisions-amendments-december.md#amendment-2027-01-01-write-an-unencrypted-sead-mod-pak-for-an-encrypted-index-pak-521).

## [D135 — Allow explicitly approved reversible experiments for unverified mod-loader acceptance](decisions-discovery.md#d135--allow-explicitly-approved-reversible-experiments-for-unverified-mod-loader-acceptance)

Coverage: [D135](decision-coverage-discovery.md#d135).

Later amendment: [2026-12-30 game-file replacement in an experimental installation (#449)](decisions-amendments-december.md#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449).

Related records: [11-25 Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D136 — Permit locally confirmed speech roles for uncertain scanned audio](decisions-discovery.md#d136--permit-locally-confirmed-speech-roles-for-uncertain-scanned-audio)

Coverage: [D136](decision-coverage-discovery.md#d136).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D137 — Discover installations generically from launcher/OS metadata and manual folder selection](decisions-discovery.md#d137--discover-installations-generically-from-launcheros-metadata-and-manual-folder-selection)

Coverage: [D137](decision-coverage-discovery.md#d137).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-10 automatic discovery does not use network locations](decisions-amendments-december.md#amendment-2026-12-10-automatic-discovery-does-not-use-network-locations).

## [D138 — Discover and lightly probe installations automatically; comprehensively scan only on request](decisions-discovery.md#d138--discover-and-lightly-probe-installations-automatically-comprehensively-scan-only-on-request)

Coverage: [D138](decision-coverage-discovery.md#d138).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29).

## [D139 — Automatically assess speech candidates during requested comprehensive scans](decisions-discovery.md#d139--automatically-assess-speech-candidates-during-requested-comprehensive-scans)

Coverage: [D139](decision-coverage-discovery.md#d139).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29).

## [D140 — Discover voice/subtitle relationships from generic evidence with local confirmation](decisions-discovery.md#d140--discover-voicesubtitle-relationships-from-generic-evidence-with-local-confirmation)

Coverage: [D140](decision-coverage-discovery.md#d140).

Related records: [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29).

## [D141 — Require game shutdown before managed mod writes when running state is established](decisions-discovery.md#d141--require-game-shutdown-before-managed-mod-writes-when-running-state-is-established)

Coverage: [D141](decision-coverage-discovery.md#d141).

## [D142 — Detect game updates and require user-initiated verified mod recovery](decisions-discovery.md#d142--detect-game-updates-and-require-user-initiated-verified-mod-recovery)

Coverage: [D142](decision-coverage-discovery.md#d142).

## [D143 — Allow user-selected partial censorship coverage without weakening required-edit completeness](decisions-discovery.md#d143--allow-user-selected-partial-censorship-coverage-without-weakening-required-edit-completeness)

Coverage: [D143](decision-coverage-discovery.md#d143).

## [D144 — Require approved, verified on-demand speech-model downloads with offline reuse](decisions-speech.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse)

Coverage: [D144](decision-coverage-speech.md#d144).

Related records: [11-26 Pin model artifact provenance in the repository](decisions-amendments-m1-m2.md#amendment-2026-11-26-pin-model-artifact-provenance-in-the-repository) · [11-27 Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device) · [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu).

## [D145 — Require explicit approval for speech-model updates and user-initiated reassessment](decisions-speech.md#d145--require-explicit-approval-for-speech-model-updates-and-user-initiated-reassessment)

Coverage: [D145](decision-coverage-speech.md#d145).

Related records: [11-26 Pin model artifact provenance in the repository](decisions-amendments-m1-m2.md#amendment-2026-11-26-pin-model-artifact-provenance-in-the-repository) · [11-27 Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device) · [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu).

## [D146 — Preview actual scanned game dialogue with suggested and user-selected censored examples](decisions-review.md#d146--preview-actual-scanned-game-dialogue-with-suggested-and-user-selected-censored-examples)

Coverage: [D146](decision-coverage-review.md#d146).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [12-02 D182](decisions-filtering.md#d182--safe-preview-service-and-multidimensional-coverage).

## [D147 — Permit user-confirmed source-bound manual audio censor ranges for missed speech](decisions-review.md#d147--permit-user-confirmed-source-bound-manual-audio-censor-ranges-for-missed-speech)

Coverage: [D147](decision-coverage-review.md#d147).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D148 — Support explicit local export/import of censorship preferences and source-valid review decisions](decisions-review.md#d148--support-explicit-local-exportimport-of-censorship-preferences-and-source-valid-review-decisions)

Coverage: [D148](decision-coverage-review.md#d148).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D149 — Preview imports and replace matching valid local choices only after confirmation](decisions-review.md#d149--preview-imports-and-replace-matching-valid-local-choices-only-after-confirmation)

Coverage: [D149](decision-coverage-review.md#d149).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D150 — Preserve bounded pre-import state and provide explicit, safely revalidated Undo](decisions-review.md#d150--preserve-bounded-pre-import-state-and-provide-explicit-safely-revalidated-undo)

Coverage: [D150](decision-coverage-review.md#d150).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D151 — Retain one durable most-recent-import Undo snapshot with replacement warning](decisions-review.md#d151--retain-one-durable-most-recent-import-undo-snapshot-with-replacement-warning)

Coverage: [D151](decision-coverage-review.md#d151).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D152 — Keep source-bound user transcript corrections as separate review annotations](decisions-review.md#d152--keep-source-bound-user-transcript-corrections-as-separate-review-annotations)

Coverage: [D152](decision-coverage-review.md#d152).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D153 — Flag possible censorship matches from user-corrected transcripts for review](decisions-review.md#d153--flag-possible-censorship-matches-from-user-corrected-transcripts-for-review)

Coverage: [D153](decision-coverage-review.md#d153).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D154 — Include source-bound user-corrected transcript annotations in explicit local exports/imports](decisions-review.md#d154--include-source-bound-user-corrected-transcript-annotations-in-explicit-local-exportsimports)

Coverage: [D154](decision-coverage-review.md#d154).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D155 — Preserve transcript corrections pending reconfirmation after materially changed reanalysis](decisions-review.md#d155--preserve-transcript-corrections-pending-reconfirmation-after-materially-changed-reanalysis)

Coverage: [D155](decision-coverage-review.md#d155).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D156 — Support bounded current-session Undo for ordinary review actions](decisions-review.md#d156--support-bounded-current-session-undo-for-ordinary-review-actions)

Coverage: [D156](decision-coverage-review.md#d156).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D157 — Permit explicit validated bulk changes to ordinary per-occurrence review decisions](decisions-review.md#d157--permit-explicit-validated-bulk-changes-to-ordinary-per-occurrence-review-decisions)

Coverage: [D157](decision-coverage-review.md#d157).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D158 — Support bounded current-session Undo and Redo of validated review actions](decisions-review.md#d158--support-bounded-current-session-undo-and-redo-of-validated-review-actions)

Coverage: [D158](decision-coverage-review.md#d158).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D159 — Phase initial release around automated censorship and basic review](decisions-governance.md#d159--phase-initial-release-around-automated-censorship-and-basic-review)

Coverage: [D159](decision-coverage-governance.md#d159).

Later amendment: [2026-12-30 first usable version choices (#449)](decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449).

Related records: [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D160 — Organize the Python implementation around models, core, plugins, infrastructure, and presentation](decisions-governance.md#d160--organize-the-python-implementation-around-models-core-plugins-infrastructure-and-presentation)

Coverage: [D160](decision-coverage-governance.md#d160).

Later amendment: [2026-12-30 first usable version choices (#449)](decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449).

Related records: [11-24 replaceable lossless intermediate encoding](decisions-native-boundaries.md#amendment-2026-11-24-replaceable-lossless-intermediate-encoding) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [11-29 video-game plugin format and scanning layout](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout).

Later amendment: [2026-12-26 native Windows and containerised Linux builds, and optional oozextract (#277, #276)](decisions-amendments-december.md#amendment-2026-12-26-native-windows-and-containerised-linux-builds-and-the-optional-oozextract-package-277-276).

## [D161 — Keep routine test execution fast with explicit CI budgets](decisions-governance.md#d161--keep-routine-test-execution-fast-with-explicit-ci-budgets)

Coverage: [D161](decision-coverage-governance.md#d161).

Related records: [11-26 four-vCPU Windows CI baseline](decisions-governance.md#amendment-2026-11-26-four-vcpu-windows-ci-baseline) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28).

## [D162 — Defer manual speech-role and voice/subtitle relationship confirmations from initial release](decisions-governance.md#d162--defer-manual-speech-role-and-voicesubtitle-relationship-confirmations-from-initial-release)

Coverage: [D162](decision-coverage-governance.md#d162).

Related records: [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [12-02 D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review).

## [D163 — Use Go Task as the cross-platform development command interface](decisions-governance.md#d163--use-go-task-as-the-cross-platform-development-command-interface)

Coverage: [D163](decision-coverage-governance.md#d163).

Related records: [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28).

## [D164 — Use the newest verified Python series and locked uv dependencies](decisions-governance.md#d164--use-the-newest-verified-python-series-and-locked-uv-dependencies)

Coverage: [D164](decision-coverage-governance.md#d164).

Related records: [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28).

Later amendment: [2026-12-26 native Windows and containerised Linux builds, and optional oozextract (#277, #276)](decisions-amendments-december.md#amendment-2026-12-26-native-windows-and-containerised-linux-builds-and-the-optional-oozextract-package-277-276).

## [D165 — Keep Windows comprehensive CI and require focused Linux/macOS portability checks](decisions-governance.md#d165--keep-windows-comprehensive-ci-and-require-focused-linuxmacos-portability-checks)

Coverage: [D165](decision-coverage-governance.md#d165).

Related records: [11-26 four-vCPU Windows CI baseline](decisions-governance.md#amendment-2026-11-26-four-vcpu-windows-ci-baseline) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28).

Later amendment: [2026-12-26 native Windows and containerised Linux builds, and optional oozextract (#277, #276)](decisions-amendments-december.md#amendment-2026-12-26-native-windows-and-containerised-linux-builds-and-the-optional-oozextract-package-277-276).
Later amendment: [2026-12-28 binding checks run only when the binding changes (#340)](decisions-amendments-december.md#amendment-2026-12-28-binding-checks-run-only-when-the-binding-changes-340).
Later amendment: [2026-12-29 binding checks cover every build and test input (#353)](decisions-amendments-december.md#amendment-2026-12-29-binding-checks-cover-every-build-and-test-input-353).

## [D166 — Version and publish intentionally through Git tags and draft GitHub Releases](decisions-governance.md#d166--version-and-publish-intentionally-through-git-tags-and-draft-github-releases)

Coverage: [D166](decision-coverage-governance.md#d166).

Related records: [11-24 draft-first publication](decisions-governance.md#amendment-2026-11-24-draft-first-publication) · [11-26 Pin model artifact provenance in the repository](decisions-amendments-m1-m2.md#amendment-2026-11-26-pin-model-artifact-provenance-in-the-repository) · [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [12-10 Windows code signing route (#141)](decisions-amendments-december.md#amendment-2026-12-10-windows-code-signing-route-141).

Later amendment: [2026-12-26 native Windows and containerised Linux builds, and optional oozextract (#277, #276)](decisions-amendments-december.md#amendment-2026-12-26-native-windows-and-containerised-linux-builds-and-the-optional-oozextract-package-277-276).

### [Amendment (2026-11-24): draft-first publication](decisions-governance.md#amendment-2026-11-24-draft-first-publication)

#### [Amendment (2026-11-26): four-vCPU Windows CI baseline](decisions-governance.md#amendment-2026-11-26-four-vcpu-windows-ci-baseline)

## [D167 — License Muteinous under Apache 2.0](decisions-governance.md#d167--license-muteinous-under-apache-20)

Coverage: [D167](decision-coverage-governance.md#d167).

Related record: [12-23 vgmstream r2168 exception](decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64).

Related records: [11-28 external-tool architecture](decisions-governance.md#approved-external-tool-architecture-2026-11-28) · [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [12-02 D172](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

Related record: [12-23 general format-code reuse permission](decisions-amendments-december.md#amendment-2026-12-23-reuse-general-format-code-from-hushpatch-under-apache-20-64).

## [Approved M1 refinements (2026-11-25)](decisions-amendments-m1-m2.md#approved-m1-refinements-2026-11-25)

### [Amendment 2026-11-25: Source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity)

### [Amendment 2026-11-25: Speech analysis results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results)

### [Amendment 2026-11-25: Native reconstruction fidelity](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity)

## [Approved M2 planning decisions (2026-11-26)](decisions-amendments-m1-m2.md#approved-m2-planning-decisions-2026-11-26)

### [Amendment 2026-11-26: Scan contract and first native format](decisions-amendments-m1-m2.md#amendment-2026-11-26-scan-contract-and-first-native-format)

Later amendment: [2026-12-30 first usable version choices (#449)](decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449).

### [Amendment 2026-11-26: Speech model/runtime comparison remains open](decisions-amendments-m1-m2.md#amendment-2026-11-26-speech-modelruntime-comparison-remains-open)

### [Amendment 2026-11-26: Pin model artifact provenance in the repository](decisions-amendments-m1-m2.md#amendment-2026-11-26-pin-model-artifact-provenance-in-the-repository)

### [Amendment 2026-11-26: Persist scan results as the last M2 slice](decisions-amendments-m1-m2.md#amendment-2026-11-26-persist-scan-results-as-the-last-m2-slice)

### [Amendment 2026-11-27: Speech-recognition engine selection by device](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device)

### [Amendment 2026-11-27: Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability)

### [Amendment 2026-11-27: Scheduled source verification and resource-aware hashing](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing)

## [Approved external-tool architecture (2026-11-28)](decisions-governance.md#approved-external-tool-architecture-2026-11-28)

### [D168 — Evidence-driven integration and dependency licensing](decisions-governance.md#d168--evidence-driven-integration-and-dependency-licensing)

Coverage: [D168](decision-coverage-governance.md#d168).

Related record: [12-23 vgmstream r2168 exception](decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-02 D172](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

Later amendment: [2026-12-26 native Windows and containerised Linux builds, and optional oozextract (#277, #276)](decisions-amendments-december.md#amendment-2026-12-26-native-windows-and-containerised-linux-builds-and-the-optional-oozextract-package-277-276).

### [D169 — Approved external-tool acquisition, selection and lifecycle](decisions-governance.md#d169--approved-external-tool-acquisition-selection-and-lifecycle)

Coverage: [D169](decision-coverage-governance.md#d169).

Later amendment: [2026-12-24 user-supplied tool identity (#238)](decisions-amendments-december.md#amendment-2026-12-24-user-supplied-tool-identity-238).

Related record: [12-23 vgmstream r2168 exception](decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-02 D172](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

### [D170 — Narrow external-tool wrappers and shared execution](decisions-governance.md#d170--narrow-external-tool-wrappers-and-shared-execution)

Coverage: [D170](decision-coverage-governance.md#d170).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-02 D172](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

### [D171 — Incremental adoption and early feasibility investigations](decisions-governance.md#d171--incremental-adoption-and-early-feasibility-investigations)

Coverage: [D171](decision-coverage-governance.md#d171).

Related record: [12-23 vgmstream r2168 exception](decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64).

Related records: [11-29 Issue #53](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29) · [11-29 Issue #54](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29) · [12-02 D172](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences) · [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

Later amendment: [2026-12-26 native Windows and containerised Linux builds, and optional oozextract (#277, #276)](decisions-amendments-december.md#amendment-2026-12-26-native-windows-and-containerised-linux-builds-and-the-optional-oozextract-package-277-276).

## [Approved Issue #53 implementation decisions (2026-11-29)](decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29)

## [Amendment 2026-11-29: video-game plugin format and scanning layout](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout)

## [Approved Issue #54 implementation decisions (2026-11-29)](decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29)

## [Amendment 2026-11-30: standalone PCM WAV as the next native audio format](decisions-amendments-m1-m2.md#amendment-2026-11-30-standalone-pcm-wav-as-the-next-native-audio-format)
Later amendment: [2026-12-25 read uncompressed WAV with PyAV (#269)](decisions-amendments-december.md#amendment-2026-12-25-read-uncompressed-wav-with-pyav-269).

## [Amendment 2026-12-25: read uncompressed WAV with PyAV (#269)](decisions-amendments-december.md#amendment-2026-12-25-read-uncompressed-wav-with-pyav-269)

## [Amendment 2026-12-26: native Windows and containerised Linux builds, and the optional oozextract package (#277, #276)](decisions-amendments-december.md#amendment-2026-12-26-native-windows-and-containerised-linux-builds-and-the-optional-oozextract-package-277-276)

## [Amendment 2026-12-26: one legacy release-history commit (#277)](decisions-amendments-december.md#amendment-2026-12-26-one-legacy-release-history-commit-277)

See the [build architecture plan](../build-architecture.md).

## [Amendment 2026-12-27: long clips are analyzed in pieces (#286)](decisions-amendments-december.md#amendment-2026-12-27-long-clips-are-analyzed-in-pieces-286)

## [Amendment 2026-12-28: the maximum clip length for speech analysis is a limit setting (#307)](decisions-amendments-december.md#amendment-2026-12-28-the-maximum-clip-length-for-speech-analysis-is-a-limit-setting-307)

## [Approved Issue #55 implementation decisions (2026-12-01)](decisions-amendments-m1-m2.md#approved-issue-55-implementation-decisions-2026-12-01)

## [Approved M2 exit and M3 filtering decisions (2026-12-02)](decisions-filtering.md#approved-m2-exit-and-m3-filtering-decisions-2026-12-02)

### [D172 — Data-driven word catalog and effective preferences](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences)

Coverage: [D172](decision-coverage-filtering.md#d172).

Current v1 benign-set interpretation: [2026-12-17 clarification](decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92).

Related amendments: [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) · [2026-12-12 catalog policy amendment](decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92) · [2026-12-15 bounded catalog status](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92) · [2026-12-16 v1 scope (WC-D20)](decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20) · [2026-12-23 production matcher choices (#95)](decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95).

### [D173 — Deterministic matching and contextual classification routing](decisions-filtering.md#d173--deterministic-matching-and-contextual-classification-routing)

Coverage: [D173](decision-coverage-filtering.md#d173).

Current v1 benign-set interpretation: [2026-12-17 clarification](decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92).

Related amendments: [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) · [2026-12-12 catalog policy amendment](decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92) · [2026-12-15 bounded catalog status](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92) · [2026-12-16 v1 scope (WC-D20)](decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20) · [2026-12-23 phrase-level censoring unit (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) · [2026-12-23 production matcher choices (#95)](decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95).

#### [Amendment 2026-12-23: production word matcher choices (#95)](decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95)

### [D174 — Language evidence and complete edit isolation](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation)

Coverage: [D174](decision-coverage-filtering.md#d174).

Related records: [12-10 language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96) · [12-23 `jp` directory (#153)](decisions-amendments-december.md#amendment-2026-12-23-treat-a-jp-directory-as-japanese-153).

### [D175 — Qualify contextual inference and retain valid uncertainty](decisions-filtering.md#d175--qualify-contextual-inference-and-retain-valid-uncertainty)

Coverage: [D175](decision-coverage-filtering.md#d175).

Related records: [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) · [2026-12-23 phrase-level censoring unit (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) · [12-28 provisional context model (#241)](decisions-amendments-december.md#amendment-2026-12-28-provisionally-adopt-phi-4-mini-as-the-context-judge-model-241) · [12-29 low-confidence limit (#102)](decisions-amendments-december.md#amendment-2026-12-29-context-judge-low-confidence-limit-is-05-102).

### [D176 — Required context model and narrow initial contextual review](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review)

Coverage: [D176](decision-coverage-filtering.md#d176).

Related records: [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) · [12-08 CPU-only](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) · [12-28 inactive contextual override reactivation](decisions-amendments-december.md#amendment-2026-12-28-inactive-contextual-overrides-apply-again-when-their-inputs-return-98) · [12-28 provisional context model (#241)](decisions-amendments-december.md#amendment-2026-12-28-provisionally-adopt-phi-4-mini-as-the-context-judge-model-241) · [12-29 contextual override provenance (#355)](decisions-amendments-december.md#amendment-2026-12-29-contextual-overrides-record-the-model-and-prompt-they-overrode-355).

#### [Amendment 2026-12-28: provisionally adopt Phi-4-mini as the context judge model (#241)](decisions-amendments-december.md#amendment-2026-12-28-provisionally-adopt-phi-4-mini-as-the-context-judge-model-241)

### [D177 — Separate matching evidence and concrete censorship targets](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets)

Coverage: [D177](decision-coverage-filtering.md#d177).

Historical bounded-status record: [2026-12-15](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92), superseded as specified by WC-D20.

Related records: [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124) · [2026-12-23 phrase-level censoring unit (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) · [12-28 #243 margins and targets](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243).

Related amendments: [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) · [2026-12-12 catalog policy amendment](decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92).

### [D178 — Detect required unaligned edits and qualify bounded recovery](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery)

Coverage: [D178](decision-coverage-filtering.md#d178).

Related records: [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124) · [12-28 #243 untimed phrase words](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243).

### [D179 — Censorship styles, defaults and independent modalities](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities)

Coverage: [D179](decision-coverage-filtering.md#d179).

Related records: [12-28 asterisk masking (#244)](decisions-amendments-december.md#amendment-2026-12-28-asterisk-masking-is-one-asterisk-per-letter-244) · [12-22 neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99) · [12-22 end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124) · [12-28 #243 margins and targets](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243) · [12-29 #354 unrenderable beep](decisions-amendments-december.md#amendment-2026-12-29-a-beep-that-cannot-be-rendered-is-reported-not-substituted-354).

Related records: [12-07 Replacement aligner (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

### [D180 — Immutable filtering results and distinct validity/outcome fingerprints](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints)

Coverage: [D180](decision-coverage-filtering.md#d180).

Historical bounded-status record: [2026-12-15](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92), superseded as specified by WC-D20.

Related records: [11-27 Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability).

Related amendments: [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) · [2026-12-12 catalog policy amendment](decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92).

### [D181 — Durable user decisions and selective reevaluation](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation)

Coverage: [D181](decision-coverage-filtering.md#d181).

Historical bounded-status record: [2026-12-15](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92), superseded as specified by WC-D20.

Related records: [12-06 worker cap/resampler](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation) · [12-29 contextual override provenance (#355)](decisions-amendments-december.md#amendment-2026-12-29-contextual-overrides-record-the-model-and-prompt-they-overrode-355).

Related amendments: [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) · [2026-12-12 catalog policy amendment](decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92).

### [D182 — Safe preview service and multidimensional coverage](decisions-filtering.md#d182--safe-preview-service-and-multidimensional-coverage)

Coverage: [D182](decision-coverage-filtering.md#d182).

### [D183 — M2 exit, M3 scope and separate adoption/acceptance gates](decisions-filtering.md#d183--m2-exit-m3-scope-and-separate-adoptionacceptance-gates)

Coverage: [D183](decision-coverage-filtering.md#d183).

Current v1 benign-set interpretation: [2026-12-17 clarification](decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92).

Related amendments: [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) · [2026-12-12 catalog policy amendment](decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92) · [2026-12-15 bounded catalog status](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92) · [2026-12-16 v1 scope (WC-D20)](decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20).

#### [Amendment 2026-12-30: first usable version choices (#449)](decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449)

#### [Amendment 2026-12-30: experimental installation may replace a game file (D135, #449)](decisions-amendments-december.md#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449)

#### [Amendment 2026-12-30: desktop UI design (#479)](decisions-amendments-december.md#amendment-2026-12-30-desktop-ui-design-479)

## [Amendment 2026-12-05: speech-analysis throughput resource declaration and preparation identity](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity)

## [Amendment 2026-12-05: serial application job execution](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution)

## [Amendment 2026-12-06: speech-analysis worker cap, performance settings and resampler activation](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation)

## [Amendment 2026-12-07: Replacement aligner maintainer interview (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120)

## [Amendment 2026-12-08: speech recognition and context judgment run on the CPU](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)

## [Amendment 2026-12-08: audio limit and per-core worker default](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default)

Later amendment: [2026-12-27 long clips are analyzed in pieces (#286)](decisions-amendments-december.md#amendment-2026-12-27-long-clips-are-analyzed-in-pieces-286); [2026-12-28 configurable maximum clip length (#307)](decisions-amendments-december.md#amendment-2026-12-28-the-maximum-clip-length-for-speech-analysis-is-a-limit-setting-307); [2026-12-30 one-piece in-flight accounting (#381)](decisions-amendments-december.md#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381).


## [Amendment 2026-12-10: language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96)

## [Amendment 2026-12-10: Windows code signing route (#141)](decisions-amendments-december.md#amendment-2026-12-10-windows-code-signing-route-141)

## [Amendment 2026-12-10: automatic discovery does not use network locations](decisions-amendments-december.md#amendment-2026-12-10-automatic-discovery-does-not-use-network-locations)

## [Amendment 2026-12-11: project-owned regional word catalog and qualification (#92)](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92)

## [Process rules](decisions-history.md#process-rules)

## [Amendment 2026-12-12: catalog policy and staged qualification (#92)](decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92)

## [Amendment 2026-12-15: bounded status for the regional word catalog (#92)](decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92)

## [Amendment 2026-12-16: ship catalog v1 scope (WC-D20)](decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20)

#### [Amendment 2026-12-17: per-artifact maintainer licensing decision](decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision)

#### [Amendment 2026-12-17: clarify catalog v1 benign-set gate and tracking status (#92)](decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92)

#### [Amendment 2026-12-19: first release gate and U1-U4 ownership (#120, #160)](decisions-amendments-december.md#amendment-2026-12-19-first-release-gate-and-u1-u4-ownership-120-160)

#### [Amendment 2026-12-22: neighbor-bounded tail rule for the censoring step (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99)

#### [Amendment 2026-12-22: end of censorship boundary research (#124)](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124)

#### [Amendment 2026-12-23: split of #160 ownership (#140, #209, #210)](decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210)

#### [Amendment 2026-12-23: wav2vec2 aligner artifact decision and FP32 label (#209)](decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209)

#### [Amendment 2026-12-23: phrase-level censoring unit (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108)

#### [Amendment 2026-12-23: turn off ONNX Runtime telemetry](decisions-amendments-december.md#amendment-2026-12-23-turn-off-onnx-runtime-telemetry)

#### [Amendment 2026-12-23: reuse general format code from Hushpatch under Apache-2.0 (#64)](decisions-amendments-december.md#amendment-2026-12-23-reuse-general-format-code-from-hushpatch-under-apache-20-64)

#### [Amendment 2026-12-23: use the official vgmstream r2168 release for Wwise reading (#64)](decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64)

#### [Amendment 2026-12-23: use a ready-made LGPL FFmpeg build (#64)](decisions-amendments-december.md#amendment-2026-12-23-use-a-ready-made-lgpl-ffmpeg-build-64)

#### [Amendment 2026-12-24: accept residual licensing risk of the bundled PyAV wheel (#140)](decisions-amendments-december.md#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140)

#### [Amendment 2026-12-24: extend vgmstream r2168 decoder approval (#236)](decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236)

#### [Amendment 2026-12-28: margins, sequence and multiword targets for the censoring step (#243)](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243)

#### [Amendment 2026-12-28: asterisk masking is one asterisk per letter (#244)](decisions-amendments-december.md#amendment-2026-12-28-asterisk-masking-is-one-asterisk-per-letter-244)

#### [Amendment 2026-12-28: inactive contextual overrides apply again when their inputs return (#98)](decisions-amendments-december.md#amendment-2026-12-28-inactive-contextual-overrides-apply-again-when-their-inputs-return-98)

#### [Amendment 2026-12-28: mixed-language isolation is independent per modality (D55)](decisions-amendments-december.md#amendment-2026-12-28-mixed-language-isolation-is-independent-per-modality-d55)

#### [Amendment 2026-12-28: binding checks run only when the binding changes (#340)](decisions-amendments-december.md#amendment-2026-12-28-binding-checks-run-only-when-the-binding-changes-340)

#### [Amendment 2026-12-28: possessives of listed words are matched like the word (#335)](decisions-amendments-december.md#amendment-2026-12-28-possessives-of-listed-words-are-matched-like-the-word-335)

#### [Amendment 2026-12-28: custom words and phrases match their possessives (#356)](decisions-amendments-december.md#amendment-2026-12-28-custom-words-and-phrases-match-their-possessives-356)

#### [Amendment 2026-12-29: a beep that cannot be rendered is reported, not substituted (#354)](decisions-amendments-december.md#amendment-2026-12-29-a-beep-that-cannot-be-rendered-is-reported-not-substituted-354)

#### [Amendment 2026-12-29: binding checks cover every build and test input (#353)](decisions-amendments-december.md#amendment-2026-12-29-binding-checks-cover-every-build-and-test-input-353)

#### [Amendment 2026-12-29: contextual overrides record the model and prompt they overrode (#355)](decisions-amendments-december.md#amendment-2026-12-29-contextual-overrides-record-the-model-and-prompt-they-overrode-355)

#### [Amendment 2026-12-29: turn off the word aligner's CPU memory arena (#289)](decisions-amendments-december.md#amendment-2026-12-29-turn-off-the-word-aligners-cpu-memory-arena-289)

#### [Amendment 2026-12-29: listed phrases containing a possessive match a further possessive (#382)](decisions-amendments-december.md#amendment-2026-12-29-listed-phrases-containing-a-possessive-match-a-further-possessive-382)

#### [Amendment 2026-12-29: do not hold speech and judge models together (#110)](decisions-amendments-december.md#amendment-2026-12-29-do-not-hold-speech-and-judge-models-together-110)

#### [Amendment 2026-12-29: context judge low-confidence limit is 0.5 (#102)](decisions-amendments-december.md#amendment-2026-12-29-context-judge-low-confidence-limit-is-05-102)

#### [Amendment 2026-12-30: a long clip counts one piece toward the in-flight limit (#381)](decisions-amendments-december.md#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381)
