# Architecture decision implementation and verification coverage

<!-- coverage-topic-index -->

Navigate to the detailed coverage row; canonical decision text and amendments remain the authority.

**Source:** [architecture decision log](decisions.md). This is an implementation-and-verification evidence ledger, **not** a second copy of the requirements or a task board. The rows below reflect the decisions recorded when this ledger was created; whenever the decision log changes, reconcile the row set and affected statuses against the current source. Documentation alone is **not implementation or verification**.

**Phase:** `Initial / as applicable` covers the applicable release and its mandatory safety constraints **when their capability/path applies**, not every optional/conditional mechanism. `Later` denotes an approved deferral and `Superseded` a historical decision. Phase labels are tracking metadata; validate them against the [current scope](../release-scope.md) and decision log rather than treating these initial labels as permanent policy. A qualified label marks a decision whose safety/refusal obligations apply now while its user-approval or override features are deferred under D159.

**Implementation status:** `No implementation evidence`, `In progress`, `Implemented / unverified`, `Verified`, `Deferred` or `Superseded`. Change a row only with linked Issue/PR and relevant test/inspection proof; do not treat PR merge alone as safety verification. For multi-requirement decisions, retain clear partial evidence rather than declaring them wholly verified.

**Update ownership:** Each implementation PR records affected D-numbers and evidence in its own description. The merging agent/coordinator reconciles this shared table from accepted evidence at merge time or promptly afterward, rather than having concurrent feature branches edit the same rows.

## Topics

| Topic | Detailed ledger | Definitions |
| --- | --- | --- |
| Native content, installation and source boundaries | [Coverage](decision-coverage-native-boundaries.md) | [Decisions](decisions-native-boundaries.md) |
| Technology, occurrence identity and analysis records | [Coverage](decision-coverage-identity.md) | [Decisions](decisions-identity.md) |
| Audio timing, censorship and settings | [Coverage](decision-coverage-audio-editing.md) | [Decisions](decisions-audio-editing.md) |
| Speech recognition, alignment and model lifecycle | [Coverage](decision-coverage-speech.md) | [Decisions](decisions-speech.md) |
| Language evidence and edit isolation | [Coverage](decision-coverage-language.md) | [Decisions](decisions-language.md) |
| Job execution, progress and cancellation | [Coverage](decision-coverage-jobs.md) | [Decisions](decisions-jobs.md) |
| Persistence, immutable results and cache validity | [Coverage](decision-coverage-storage.md) | [Decisions](decisions-storage.md) |
| Game discovery, capabilities and installation safeguards | [Coverage](decision-coverage-discovery.md) | [Decisions](decisions-discovery.md) |
| Preview, annotations and review actions | [Coverage](decision-coverage-review.md) | [Decisions](decisions-review.md) |
| Release, architecture, testing, tools and licensing | [Coverage](decision-coverage-governance.md) | [Decisions](decisions-governance.md) |
| M3 filtering, contextual judgment and coverage | [Coverage](decision-coverage-filtering.md) | [Decisions](decisions-filtering.md) |

## D-number lookup

| Coverage entry | Decision definition |
| --- | --- |
| [D01](decision-coverage-native-boundaries.md#d01) | [D01](decisions-native-boundaries.md#d01--simpler-installation-recovery) |
| [D02](decision-coverage-native-boundaries.md#d02) | [D02](decisions-native-boundaries.md#d02--shared-installation-authority) |
| [D03](decision-coverage-native-boundaries.md#d03) | [D03](decisions-native-boundaries.md#d03--minimal-plugin-contract-with-optional-capabilities) |
| [D04](decision-coverage-native-boundaries.md#d04) | [D04](decisions-native-boundaries.md#d04--content-neutral-segment) |
| [D05](decision-coverage-native-boundaries.md#d05) | [D05](decisions-native-boundaries.md#d05--strict-audio-fidelity-and-engine-compatibility) |
| [D06](decision-coverage-native-boundaries.md#d06) | [D06](decisions-native-boundaries.md#d06--bounded-temporary-wav-workflow) |
| [D07](decision-coverage-native-boundaries.md#d07) | [D07](decisions-native-boundaries.md#d07--plugin-owned-native-asset-grouping) |
| [D08](decision-coverage-native-boundaries.md#d08) | [D08](decisions-native-boundaries.md#d08--plugin-coordinates-reconstruction-shared-audio-functions-perform-censorship) |
| [D09](decision-coverage-native-boundaries.md#d09) | [D09](decisions-native-boundaries.md#d09--core-passes-concrete-editing-instructions) |
| [D10](decision-coverage-native-boundaries.md#d10) | [D10](decisions-native-boundaries.md#d10--reject-edits-when-scanned-source-content-changes) |
| [D11](decision-coverage-native-boundaries.md#d11) | [D11](decisions-native-boundaries.md#d11--invalidate-scan-results-by-affected-source-asset) |
| [D12](decision-coverage-native-boundaries.md#d12) | [D12](decisions-native-boundaries.md#d12--plugins-identify-and-fingerprint-source-assets) |
| [D13](decision-coverage-native-boundaries.md#d13) | [D13](decisions-native-boundaries.md#d13--plugins-assign-stable-opaque-segment-ids) |
| [D14](decision-coverage-native-boundaries.md#d14) | [D14](decisions-native-boundaries.md#d14--scan-original-content-not-installed-censored-replacements) |
| [D15](decision-coverage-native-boundaries.md#d15) | [D15](decisions-native-boundaries.md#d15--shared-infrastructure-resolves-verified-originals-for-plugins) |
| [D16](decision-coverage-native-boundaries.md#d16) | [D16](decisions-native-boundaries.md#d16--one-video-game-content-plugin-with-internal-engine-adapters) |
| [D17](decision-coverage-native-boundaries.md#d17) | [D17](decisions-native-boundaries.md#d17--plugins-propose-destinations-shared-installation-infrastructure-validates-and-writes) |
| [D18](decision-coverage-native-boundaries.md#d18) | [D18](decisions-native-boundaries.md#d18--plugin-returns-small-declarative-installation-plan) |
| [D19](decision-coverage-native-boundaries.md#d19) | [D19](decisions-native-boundaries.md#d19--small-per-installation-manifest-for-ownership-and-recovery) |
| [D20](decision-coverage-native-boundaries.md#d20) | [D20](decisions-native-boundaries.md#d20--keep-segment-content-neutral-store-source-dependencies-in-scanning-metadata) |
| [D21](decision-coverage-native-boundaries.md#d21) | [D21](decisions-native-boundaries.md#d21--keep-asr-transcripts-and-word-timings-in-separate-scan-results) |
| [D22](decision-coverage-native-boundaries.md#d22) | [D22](decisions-native-boundaries.md#d22--audio-instructions-use-time-ranges-shared-pcm-editor-resolves-sample-frames) |
| [D23](decision-coverage-native-boundaries.md#d23) | [D23](decisions-native-boundaries.md#d23--text-edit-ranges-use-python-unicode-string-indices-into-exact-source-text) |
| [D24](decision-coverage-native-boundaries.md#d24) | [D24](decisions-native-boundaries.md#d24--native-reconstruction-and-validation-must-all-succeed-before-installation) |
| [D25](decision-coverage-identity.md#d25) | [D25](decisions-identity.md#d25--python-first-with-replaceable-compiled-components) |
| [D26](decision-coverage-identity.md#d26) | [D26](decisions-identity.md#d26--segment-represents-any-independently-filterable-occurrence) |
| [D27](decision-coverage-identity.md#d27) | [D27](decisions-identity.md#d27--keep-segment-as-an-identity-only-class) |
| [D28](decision-coverage-identity.md#d28) | [D28](decisions-identity.md#d28--segment-identifiers-are-scoped-to-a-content-item) |
| [D29](decision-coverage-identity.md#d29) | [D29](decisions-identity.md#d29--content-ids-identify-compatible-occurrence-namespaces) |
| [D30](decision-coverage-identity.md#d30) | [D30](decisions-identity.md#d30--scan-scoped-mapping-for-exact-source-backed-text) |
| [D31](decision-coverage-identity.md#d31) | [D31](decisions-identity.md#d31--one-immutable-speechanalysisresult-per-speech-segment) |
| [D32](decision-coverage-audio-editing.md#d32) | [D32](decisions-audio-editing.md#d32--floating-point-seconds-for-segment-relative-word-timings) |
| [D33](decision-coverage-audio-editing.md#d33) | [D33](decisions-audio-editing.md#d33--round-audio-censorship-boundaries-outward-to-whole-sample-frames) |
| [D34](decision-coverage-audio-editing.md#d34) | [D34](decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins) |
| [D35](decision-coverage-audio-editing.md#d35) | [D35](decisions-audio-editing.md#d35--limit-audio-censorship-safety-margins-to-segment-boundaries) |
| [D36](decision-coverage-audio-editing.md#d36) | [D36](decisions-audio-editing.md#d36--merge-overlapping-or-touching-audio-censorship-intervals-before-pcm-editing) |
| [D37](decision-coverage-audio-editing.md#d37) | [D37](decisions-audio-editing.md#d37--one-user-configurable-fade-duration-for-audio-censorship-transitions) |
| [D38](decision-coverage-audio-editing.md#d38) | [D38](decisions-audio-editing.md#d38--place-censorship-fades-only-within-available-safety-margin-regions) |
| [D39](decision-coverage-audio-editing.md#d39) | [D39](decisions-audio-editing.md#d39--three-selectable-fade-curves-cosine-by-default) |
| [D40](decision-coverage-audio-editing.md#d40) | [D40](decisions-audio-editing.md#d40--global-audio-censorship-defaults-with-optional-per-content-overrides) |
| [D41](decision-coverage-audio-editing.md#d41) | [D41](decisions-audio-editing.md#d41--per-setting-inheritance-for-content-specific-audio-configuration) |
| [D42](decision-coverage-audio-editing.md#d42) | [D42](decisions-audio-editing.md#d42--explicit-reapplication-when-effective-audio-censorship-settings-change) |
| [D43](decision-coverage-audio-editing.md#d43) | [D43](decisions-audio-editing.md#d43--persist-effective-audio-settings-snapshots-in-installation-recovery-metadata) |
| [D44](decision-coverage-audio-editing.md#d44) | [D44](decisions-audio-editing.md#d44--reject-prepared-filtered-assets-when-effective-audio-settings-become-stale) |
| [D45](decision-coverage-audio-editing.md#d45) | [D45](decisions-audio-editing.md#d45--reuse-valid-scan-and-speech-analysis-results-when-censorship-settings-change) |
| [D46](decision-coverage-speech.md#d46) | [D46](decisions-speech.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity) |
| [D47](decision-coverage-speech.md#d47) | [D47](decisions-speech.md#d47--application-managed-speech-recognition-model-selection) |
| [D48](decision-coverage-speech.md#d48) | [D48](decisions-speech.md#d48--automatic-gpu-preferred-inference-with-explicit-device-overrides) |
| [D49](decision-coverage-speech.md#d49) | [D49](decisions-speech.md#d49--no-silent-fallback-for-explicitly-selected-gpu) |
| [D50](decision-coverage-speech.md#d50) | [D50](decisions-speech.md#d50--reuse-speech-analysis-across-equivalent-cpugpu-execution) |
| [D51](decision-coverage-language.md#d51) | [D51](decisions-language.md#d51--english-only-initial-filtering-with-language-extensible-foundations) |
| [D52](decision-coverage-language.md#d52) | [D52](decisions-language.md#d52--attempt-english-filtering-for-unknown-language-content-with-coverage-warning) |
| [D53](decision-coverage-language.md#d53) | [D53](decisions-language.md#d53--mixed-language-content-language-handling-per-independently-filterable-occurrence) |
| [D54](decision-coverage-language.md#d54) | [D54](decisions-language.md#d54--establish-content-language-from-reliable-metadata-plus-cautious-heuristics) |
| [D55](decision-coverage-language.md#d55) | [D55](decisions-language.md#d55--safely-isolate-english-portions-within-a-known-mixed-language-occurrence) |
| [D56](decision-coverage-language.md#d56) | [D56](decisions-language.md#d56--per-content-language-coverage-summary-with-optional-occurrence-details) |
| [D57](decision-coverage-language.md#d57) | [D57](decisions-language.md#d57--language-coverage-warnings-do-not-block-otherwise-safe-installation) |
| [D58](decision-coverage-language.md#d58) | [D58](decisions-language.md#d58--shared-language-interpretation-with-optional-content-plugin-evidence) |
| [D59](decision-coverage-language.md#d59) | [D59](decisions-language.md#d59--outdate-installed-filtering-when-effective-language-assessment-alters-coverage-or-edits) |
| [D60](decision-coverage-language.md#d60) | [D60](decisions-language.md#d60--reject-prepared-installation-outputs-with-stale-effective-language-assessments) |
| [D61](decision-coverage-language.md#d61) | [D61](decisions-language.md#d61--existing-scan-metadata-and-compact-effective-language-outcome-fingerprints) |
| [D62](decision-coverage-language.md#d62) | [D62](decisions-language.md#d62--reassess-affected-language-outcomes-when-evidence-or-interpretation-rules-change) |
| [D63](decision-coverage-language.md#d63) | [D63](decisions-language.md#d63--small-effective-language-interpretation-rules-signature-for-reassessment) |
| [D64](decision-coverage-language.md#d64) | [D64](decisions-language.md#d64--optional-language-hints-as-small-asset--or-segment-scoped-scan-mappings) |
| [D65](decision-coverage-language.md#d65) | [D65](decisions-language.md#d65--deterministic-per-segment-effective-language-outcome-fingerprints) |
| [D66](decision-coverage-speech.md#d66) | [D66](decisions-speech.md#d66--small-immutable-recognized-word-timing-objects) |
| [D67](decision-coverage-speech.md#d67) | [D67](decisions-speech.md#d67--optional-word-level-alignment-score-separate-match-decision-confidence) |
| [D68](decision-coverage-speech.md#d68) | [D68](decisions-speech.md#d68--validate-word-timings-and-speech-results-without-imposing-perfect-alignment) |
| [D69](decision-coverage-speech.md#d69) | [D69](decisions-speech.md#d69--preserve-partial-speech-analysis-and-track-unaligned-words-without-unsafe-edits) |
| [D70](decision-coverage-speech.md#d70) | [D70](decisions-speech.md#d70--store-unaligned-words-as-a-small-mapping-within-speechanalysisresult) |
| [D71](decision-coverage-speech.md#d71) | [D71](decisions-speech.md#d71--use-one-ordered-recognized-word-sequence-with-paired-optional-timestamps) |
| [D72](decision-coverage-speech.md#d72) | [D72](decisions-speech.md#d72--explicit-whole-segment-fallback-for-required-unaligned-audio-censorship) |
| [D73](decision-coverage-speech.md#d73) | [D73](decisions-speech.md#d73--bind-whole-segment-censorship-approval-to-source-audio-and-scope) |
| [D74](decision-coverage-speech.md#d74) | [D74](decisions-speech.md#d74--present-unresolved-required-censorship-edits-in-normal-review) |
| [D75](decision-coverage-speech.md#d75) | [D75](decisions-speech.md#d75--prefer-validated-precise-word-level-censorship-over-whole-segment-fallback) |
| [D76](decision-coverage-speech.md#d76) | [D76](decisions-speech.md#d76--consolidate-required-unaligned-words-into-one-segment-level-fallback) |
| [D77](decision-coverage-speech.md#d77) | [D77](decisions-speech.md#d77--permit-one-bounded-optional-speech-alignment-retry) |
| [D78](decision-coverage-speech.md#d78) | [D78](decisions-speech.md#d78--preserve-valid-initial-word-timings-and-fill-only-reliable-gaps) |
| [D79](decision-coverage-speech.md#d79) | [D79](decisions-speech.md#d79--trigger-alignment-retry-only-for-required-unaligned-censorship-edits) |
| [D80](decision-coverage-speech.md#d80) | [D80](decisions-speech.md#d80--cache-alignment-retry-outcomes-by-source-and-effective-configuration) |
| [D81](decision-coverage-speech.md#d81) | [D81](decisions-speech.md#d81--bound-optional-alignment-retries-and-preserve-valid-analysis-on-timeout) |
| [D82](decision-coverage-speech.md#d82) | [D82](decisions-speech.md#d82--allow-explicit-bounded-manual-alignment-retry-after-timeout) |
| [D83](decision-coverage-speech.md#d83) | [D83](decisions-speech.md#d83--keep-manual-timeout-retries-user-driven-and-nonconcurrent-without-a-count-cap) |
| [D84](decision-coverage-speech.md#d84) | [D84](decisions-speech.md#d84--treat-user-cancellation-of-alignment-retry-as-a-distinct-nonfailure-outcome) |
| [D85](decision-coverage-speech.md#d85) | [D85](decisions-speech.md#d85--separate-logical-cancellation-from-physical-provider-concurrency) |
| [D86](decision-coverage-speech.md#d86) | [D86](decisions-speech.md#d86--allow-one-cancellable-pending-explicit-alignment-retry-while-resources-are-unavailable) |
| [D87](decision-coverage-jobs.md#d87) | [D87](decisions-jobs.md#d87--introduce-a-lightweight-persistence-ready-shared-in-process-job-queue) |
| [D88](decision-coverage-jobs.md#d88) | [D88](decisions-jobs.md#d88--use-resource-aware-fifo-scheduling-without-initial-priority-classes) |
| [D89](decision-coverage-jobs.md#d89) | [D89](decisions-jobs.md#d89--use-named-resource-categories-with-configurable-concurrency-limits) |
| [D90](decision-coverage-jobs.md#d90) | [D90](decisions-jobs.md#d90--use-one-time-hardware-informed-concurrency-defaults-with-independent-provider-safety-constraints) |
| [D91](decision-coverage-jobs.md#d91) | [D91](decisions-jobs.md#d91--resolve-each-jobs-execution-plan-and-resource-requirements-at-submission) |
| [D92](decision-coverage-jobs.md#d92) | [D92](decisions-jobs.md#d92--preserve-valid-queued-execution-plans-across-user-preference-changes) |
| [D93](decision-coverage-jobs.md#d93) | [D93](decisions-jobs.md#d93--keep-queued-and-long-running-scan-jobs-free-of-blanket-wall-clock-expiration) |
| [D94](decision-coverage-jobs.md#d94) | [D94](decisions-jobs.md#d94--report-potential-stalls-without-automatically-terminating-long-running-jobs) |
| [D95](decision-coverage-jobs.md#d95) | [D95](decisions-jobs.md#d95--allow-optional-structured-job-progress-and-distinct-activity-signals) |
| [D96](decision-coverage-jobs.md#d96) | [D96](decisions-jobs.md#d96--use-optional-job-execution-progress-callbacks-or-event-sinks) |
| [D97](decision-coverage-jobs.md#d97) | [D97](decisions-jobs.md#d97--show-measurable-per-stage-progress-and-only-defensible-overall-percentages) |
| [D98](decision-coverage-jobs.md#d98) | [D98](decisions-jobs.md#d98--coalesce-routine-progress-updates-while-promptly-showing-important-status-changes) |
| [D99](decision-coverage-jobs.md#d99) | [D99](decisions-jobs.md#d99--display-counts-without-provisional-percentages-during-dynamic-work-discovery) |
| [D100](decision-coverage-jobs.md#d100) | [D100](decisions-jobs.md#d100--keep-job-lifecycle-states-small-and-expose-distinct-status-details) |
| [D101](decision-coverage-jobs.md#d101) | [D101](decisions-jobs.md#d101--do-not-automatically-retry-failed-jobs-in-the-shared-queue) |
| [D102](decision-coverage-jobs.md#d102) | [D102](decisions-jobs.md#d102--give-each-authorized-retry-a-new-linked-job-identity) |
| [D103](decision-coverage-jobs.md#d103) | [D103](decisions-jobs.md#d103--warn-before-intentional-shutdown-with-active-jobs-and-cancel-orderly-on-confirmation) |
| [D104](decision-coverage-jobs.md#d104) | [D104](decisions-jobs.md#d104--graceful-shutdown-with-user-controlled-waiting-or-force-quit) |
| [D105](decision-coverage-storage.md#d105) | [D105](decisions-storage.md#d105--isolate-uncommitted-artifacts-and-recover-only-validated-results-after-interruption) |
| [D106](decision-coverage-storage.md#d106) | [D106](decisions-storage.md#d106--stage-per-job-and-atomically-publish-each-independently-validated-result) |
| [D107](decision-coverage-storage.md#d107) | [D107](decisions-storage.md#d107--identify-abandoned-staging-by-explicit-ownership-and-conservative-process-checks) |
| [D108](decision-coverage-storage.md#d108) | [D108](decisions-storage.md#d108--publish-immutable-validated-result-bundles-atomically-when-supported) |
| [D109](decision-coverage-storage.md#d109) | [D109](decisions-storage.md#d109--stage-on-destination-filesystem-and-fail-safely-without-atomic-publication) |
| [D110](decision-coverage-storage.md#d110) | [D110](decisions-storage.md#d110--atomically-select-the-current-immutable-result-bundle-via-a-small-manifest) |
| [D111](decision-coverage-storage.md#d111) | [D111](decisions-storage.md#d111--safely-clean-superseded-bundles-with-optional-bounded-cache-retention) |
| [D112](decision-coverage-storage.md#d112) | [D112](decisions-storage.md#d112--protect-bundle-readers-with-lightweight-references-and-race-safe-cleanup) |
| [D113](decision-coverage-storage.md#d113) | [D113](decisions-storage.md#d113--evict-eligible-reusable-cached-bundles-using-least-recently-used-ordering) |
| [D114](decision-coverage-storage.md#d114) | [D114](decisions-storage.md#d114--fixed-5-gib-default-budget-for-optional-reusable-result-cache) |
| [D115](decision-coverage-storage.md#d115) | [D115](decisions-storage.md#d115--store-lru-reuse-recency-in-a-small-persistent-application-managed-index) |
| [D116](decision-coverage-storage.md#d116) | [D116](decisions-storage.md#d116--coalesce-lru-recency-updates-and-atomically-publish-index-snapshots-where-supported) |
| [D117](decision-coverage-storage.md#d117) | [D117](decisions-storage.md#d117--rank-unknown-cache-reuse-recency-as-oldest-among-independently-eligible-eviction-candidates) |
| [D118](decision-coverage-storage.md#d118) | [D118](decisions-storage.md#d118--flush-dirty-lru-index-snapshots-approximately-every-60-seconds) |
| [D119](decision-coverage-storage.md#d119) | [D119](decisions-storage.md#d119--account-for-optional-cached-result-storage-using-logical-file-sizes) |
| [D120](decision-coverage-storage.md#d120) | [D120](decisions-storage.md#d120--maintain-optional-cache-usage-with-event-driven-accounting-and-safe-reconciliation) |
| [D121](decision-coverage-storage.md#d121) | [D121](decisions-storage.md#d121--run-optional-cache-eviction-opportunistically-without-blocking-ordinary-work) |
| [D122](decision-coverage-storage.md#d122) | [D122](decisions-storage.md#d122--respond-to-low-filesystem-space-with-expedited-safe-optional-cache-cleanup) |
| [D123](decision-coverage-storage.md#d123) | [D123](decisions-storage.md#d123--use-bounded-preflight-free-space-estimates-plus-runtime-failure-safeguards) |
| [D124](decision-coverage-storage.md#d124) | [D124](decisions-storage.md#d124--proceed-cautiously-when-storage-requirements-cannot-be-bounded-reliably) |
| [D125](decision-coverage-storage.md#d125) | [D125](decisions-storage.md#d125--validate-committed-result-manifests-and-bundles-after-power-loss-do-not-guarantee-durability) |
| [D126](decision-coverage-storage.md#d126) | [D126](decisions-storage.md#d126--validate-published-result-bundles-on-demand-before-first-reuse-after-restart) |
| [D127](decision-coverage-storage.md#d127) | [D127](decisions-storage.md#d127--reuse-successful-bundle-validation-within-one-session-with-explicit-invalidation) |
| [D128](decision-coverage-storage.md#d128) | [D128](decisions-storage.md#d128--detect-unexpected-changes-to-immutable-published-results-without-continuous-monitoring) |
| [D129](decision-coverage-storage.md#d129) | [D129](decisions-storage.md#d129--verify-immutable-published-bundles-using-deterministic-per-file-sha-256-manifests) |
| [D130](decision-coverage-storage.md#d130) | [D130](decisions-storage.md#d130--use-deterministic-versioned-utf-8-json-for-immutable-bundle-integrity-metadata) |
| [D131](decision-coverage-storage.md#d131) | [D131](decisions-storage.md#d131--prefer-basic-controlled-root-filesystem-safety-defer-advanced-path-race-defenses) |
| [D132](decision-coverage-discovery.md#d132) | [D132](decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase) |
| [D133](decision-coverage-discovery.md#d133) | [D133](decisions-discovery.md#d133--discover-game-capabilities-from-observed-evidence-fail-conservatively) |
| [D134](decision-coverage-discovery.md#d134) | [D134](decisions-discovery.md#d134--permit-local-user-supplied-decryption-keys-for-discovered-encrypted-content) |
| [D135](decision-coverage-discovery.md#d135) | [D135](decisions-discovery.md#d135--allow-explicitly-approved-reversible-experiments-for-unverified-mod-loader-acceptance) |
| [D136](decision-coverage-discovery.md#d136) | [D136](decisions-discovery.md#d136--permit-locally-confirmed-speech-roles-for-uncertain-scanned-audio) |
| [D137](decision-coverage-discovery.md#d137) | [D137](decisions-discovery.md#d137--discover-installations-generically-from-launcheros-metadata-and-manual-folder-selection) |
| [D138](decision-coverage-discovery.md#d138) | [D138](decisions-discovery.md#d138--discover-and-lightly-probe-installations-automatically-comprehensively-scan-only-on-request) |
| [D139](decision-coverage-discovery.md#d139) | [D139](decisions-discovery.md#d139--automatically-assess-speech-candidates-during-requested-comprehensive-scans) |
| [D140](decision-coverage-discovery.md#d140) | [D140](decisions-discovery.md#d140--discover-voicesubtitle-relationships-from-generic-evidence-with-local-confirmation) |
| [D141](decision-coverage-discovery.md#d141) | [D141](decisions-discovery.md#d141--require-game-shutdown-before-managed-mod-writes-when-running-state-is-established) |
| [D142](decision-coverage-discovery.md#d142) | [D142](decisions-discovery.md#d142--detect-game-updates-and-require-user-initiated-verified-mod-recovery) |
| [D143](decision-coverage-discovery.md#d143) | [D143](decisions-discovery.md#d143--allow-user-selected-partial-censorship-coverage-without-weakening-required-edit-completeness) |
| [D144](decision-coverage-speech.md#d144) | [D144](decisions-speech.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse) |
| [D145](decision-coverage-speech.md#d145) | [D145](decisions-speech.md#d145--require-explicit-approval-for-speech-model-updates-and-user-initiated-reassessment) |
| [D146](decision-coverage-review.md#d146) | [D146](decisions-review.md#d146--preview-actual-scanned-game-dialogue-with-suggested-and-user-selected-censored-examples) |
| [D147](decision-coverage-review.md#d147) | [D147](decisions-review.md#d147--permit-user-confirmed-source-bound-manual-audio-censor-ranges-for-missed-speech) |
| [D148](decision-coverage-review.md#d148) | [D148](decisions-review.md#d148--support-explicit-local-exportimport-of-censorship-preferences-and-source-valid-review-decisions) |
| [D149](decision-coverage-review.md#d149) | [D149](decisions-review.md#d149--preview-imports-and-replace-matching-valid-local-choices-only-after-confirmation) |
| [D150](decision-coverage-review.md#d150) | [D150](decisions-review.md#d150--preserve-bounded-pre-import-state-and-provide-explicit-safely-revalidated-undo) |
| [D151](decision-coverage-review.md#d151) | [D151](decisions-review.md#d151--retain-one-durable-most-recent-import-undo-snapshot-with-replacement-warning) |
| [D152](decision-coverage-review.md#d152) | [D152](decisions-review.md#d152--keep-source-bound-user-transcript-corrections-as-separate-review-annotations) |
| [D153](decision-coverage-review.md#d153) | [D153](decisions-review.md#d153--flag-possible-censorship-matches-from-user-corrected-transcripts-for-review) |
| [D154](decision-coverage-review.md#d154) | [D154](decisions-review.md#d154--include-source-bound-user-corrected-transcript-annotations-in-explicit-local-exportsimports) |
| [D155](decision-coverage-review.md#d155) | [D155](decisions-review.md#d155--preserve-transcript-corrections-pending-reconfirmation-after-materially-changed-reanalysis) |
| [D156](decision-coverage-review.md#d156) | [D156](decisions-review.md#d156--support-bounded-current-session-undo-for-ordinary-review-actions) |
| [D157](decision-coverage-review.md#d157) | [D157](decisions-review.md#d157--permit-explicit-validated-bulk-changes-to-ordinary-per-occurrence-review-decisions) |
| [D158](decision-coverage-review.md#d158) | [D158](decisions-review.md#d158--support-bounded-current-session-undo-and-redo-of-validated-review-actions) |
| [D159](decision-coverage-governance.md#d159) | [D159](decisions-governance.md#d159--phase-initial-release-around-automated-censorship-and-basic-review) |
| [D160](decision-coverage-governance.md#d160) | [D160](decisions-governance.md#d160--organize-the-python-implementation-around-models-core-plugins-infrastructure-and-presentation) |
| [D161](decision-coverage-governance.md#d161) | [D161](decisions-governance.md#d161--keep-routine-test-execution-fast-with-explicit-ci-budgets) |
| [D162](decision-coverage-governance.md#d162) | [D162](decisions-governance.md#d162--defer-manual-speech-role-and-voicesubtitle-relationship-confirmations-from-initial-release) |
| [D163](decision-coverage-governance.md#d163) | [D163](decisions-governance.md#d163--use-go-task-as-the-cross-platform-development-command-interface) |
| [D164](decision-coverage-governance.md#d164) | [D164](decisions-governance.md#d164--use-the-newest-verified-python-series-and-locked-uv-dependencies) |
| [D165](decision-coverage-governance.md#d165) | [D165](decisions-governance.md#d165--keep-windows-comprehensive-ci-and-require-focused-linuxmacos-portability-checks) |
| [D166](decision-coverage-governance.md#d166) | [D166](decisions-governance.md#d166--version-and-publish-intentionally-through-git-tags-and-draft-github-releases) |
| [D167](decision-coverage-governance.md#d167) | [D167](decisions-governance.md#d167--license-muteinous-under-apache-20) |
| [D168](decision-coverage-governance.md#d168) | [D168](decisions-governance.md#d168--evidence-driven-integration-and-dependency-licensing) |
| [D169](decision-coverage-governance.md#d169) | [D169](decisions-governance.md#d169--approved-external-tool-acquisition-selection-and-lifecycle) |
| [D170](decision-coverage-governance.md#d170) | [D170](decisions-governance.md#d170--narrow-external-tool-wrappers-and-shared-execution) |
| [D171](decision-coverage-governance.md#d171) | [D171](decisions-governance.md#d171--incremental-adoption-and-early-feasibility-investigations) |
| [D172](decision-coverage-filtering.md#d172) | [D172](decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences) |
| [D173](decision-coverage-filtering.md#d173) | [D173](decisions-filtering.md#d173--deterministic-matching-and-contextual-classification-routing) |
| [D174](decision-coverage-filtering.md#d174) | [D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) |
| [D175](decision-coverage-filtering.md#d175) | [D175](decisions-filtering.md#d175--qualify-contextual-inference-and-retain-valid-uncertainty) |
| [D176](decision-coverage-filtering.md#d176) | [D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review) |
| [D177](decision-coverage-filtering.md#d177) | [D177](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets) |
| [D178](decision-coverage-filtering.md#d178) | [D178](decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery) |
| [D179](decision-coverage-filtering.md#d179) | [D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities) |
| [D180](decision-coverage-filtering.md#d180) | [D180](decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints) |
| [D181](decision-coverage-filtering.md#d181) | [D181](decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation) |
| [D182](decision-coverage-filtering.md#d182) | [D182](decisions-filtering.md#d182--safe-preview-service-and-multidimensional-coverage) |
| [D183](decision-coverage-filtering.md#d183) | [D183](decisions-filtering.md#d183--m2-exit-m3-scope-and-separate-adoptionacceptance-gates) |

## [Current M1 CI evidence and limits](decision-coverage-evidence.md#current-m1-ci-evidence-and-limits)

## [Issue 52 PR 59 accepted evidence](decision-coverage-evidence.md#issue-52-pr-59-accepted-evidence)

## [Issue 53 PR 67 evidence](decision-coverage-evidence.md#issue-53-pr-67-evidence)

## [Issue 54 PR 76 evidence](decision-coverage-evidence.md#issue-54-pr-76-evidence)

## [Issue 79 PR 80 evidence](decision-coverage-evidence.md#issue-79-pr-80-evidence)

## [Issue 55 PR 85 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence)

## [Issues 276/277 and PRs 278, 281, 284, 285 evidence](decision-coverage-evidence.md#issues-276277-and-prs-278-281-284-285-evidence)

## [Game-audio reading evidence (PRs 233 to 295)](decision-coverage-evidence.md#game-audio-reading-evidence-prs-233-to-295)

## [Unreal pak reading (#342)](decision-coverage-evidence.md#unreal-pak-reading-342)

## [Unreal IoStore reading (#343)](decision-coverage-evidence.md#unreal-iostore-reading-343)

## [Encrypted Unreal IoStore containers (#404)](decision-coverage-evidence.md#encrypted-unreal-iostore-containers-404)

## [Cooked Unreal SoundWave reading (#254)](decision-coverage-evidence.md#cooked-unreal-soundwave-reading-254)

## [Unreal quiet skips and listing cost (#352)](decision-coverage-evidence.md#unreal-quiet-skips-and-listing-cost-352)

## [Infinity Engine BIF and raw ACM reading (#258)](decision-coverage-evidence.md#infinity-engine-bif-and-raw-acm-reading-258)

## [Infinity Engine KEY resource names (#387)](decision-coverage-evidence.md#infinity-engine-key-resource-names-387)

## [Infinity Engine compressed BIF reading (#387)](decision-coverage-evidence.md#infinity-engine-compressed-bif-reading-387)

## [P3A archive reading (#259)](decision-coverage-evidence.md#p3a-archive-reading-259)

## [SEAD header variant survey (#266)](decision-coverage-evidence.md#sead-header-variant-survey-266)

## [Non-SEAD `.sab` files (#384)](decision-coverage-evidence.md#non-sead-sab-files-384)

## [CRAF SEAD reading (#270)](decision-coverage-evidence.md#craf-sead-reading-270)

## [Empty SEAD placeholder sounds logged, not noted (#374)](decision-coverage-evidence.md#empty-sead-placeholder-sounds-logged-not-noted-374)

## [SEAD banks in cooked pak assets (#408)](decision-coverage-evidence.md#sead-banks-in-cooked-pak-assets-408)

## [SEAD banks in IoStore assets (#408)](decision-coverage-evidence.md#sead-banks-in-iostore-assets-408)

## [FBQ archive reading (#260)](decision-coverage-evidence.md#fbq-archive-reading-260)

## [Headerless Opus packet reading (#271)](decision-coverage-evidence.md#headerless-opus-packet-reading-271)

## [Unreal Engine 3 packages and chained Wwise streams (#255)](decision-coverage-evidence.md#unreal-engine-3-packages-and-chained-wwise-streams-255)

## [Saved results on Linux and macOS (#473)](decision-coverage-evidence.md#saved-results-on-linux-and-macos-473)

## [Shared archive verification (#440)](decision-coverage-evidence.md#shared-archive-verification-440)

## Updating this tracker

The [deferred verification register](../../.agents/current-state.md#deferred-verification) is the cross-task home for outstanding checks transferred from closed implementation issues; issue closure does not change verification status. Experimental branch-only evidence is not main-branch implementation.

For each implementation PR, report affected decision IDs, Issue/PR references, and test/inspection results (including remaining unverified requirements) in the PR description. Once accepted, the merger/coordinator updates affected rows as a single merge-time reconciliation or prompt follow-up, rather than maintaining competing ledger edits across active branches. Keep **exactly one row for every numbered decision in the current decision log**, including historical/superseded decisions; add new rows and reconcile statuses or phases when approved decisions change. Preserve partial-evidence limits instead of treating all safeguards as verified. When CI exists, add a deterministic check comparing the **sets of decision IDs in the log and ledger**, rejecting missing, extra or duplicate IDs. Do not hardcode a maximum decision number or freeze historical phase classifications in the check; substantive status changes require review against the source.
