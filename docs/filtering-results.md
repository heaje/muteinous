# Filtering result bundles

Entry points are [`filtering_signature`](../src/muteinous/core/filtering/results.py), `evaluate_filtering`, and [`ScanPersistence.filtering_selection`](../src/muteinous/infrastructure/storage/scan_persistence.py), `load_filtering`, and `publish_filtering`. The workflow service composes these operations for the developer diagnostic (#102); persistence is used only when the app root is on a local fixed NTFS Windows drive.

The signature includes its schema number; every `JudgeIdentity` field (including `low_confidence_below`); `JUDGE_INPUT_IDENTITY`; `MATCH_RULES_IDENTITY` (bumped when code can change matched occurrences, targets, or classifications); catalog ID, version, and content hash; and `policy_fingerprint`. It excludes audio margins/styles and text enablement/style. Any included signature change—including a word preference, preset, or region change—re-judges all contextual occurrences.

Reuse requires all four: same content ID, same signature, identical source fingerprints for that segment, and identical judge-input hash. The required judge is still required on every evaluation, even when every decision could be reused. Unresolved outcomes are retried and unconditional outcomes are recomputed.

Bundles save occurrence identity, verified segment source fingerprints, outcome diagnostics, and a hash of each contextual judge input. They otherwise hold no dialogue text; an unresolved outcome's saved detail is the judge's error message, so judge providers must not put dialogue in that message. Each publication replaces the content item's whole filtering bundle.

The caller must build segments with the same effective configuration, remove language-excluded occurrences (D174), provide verified nonempty source fingerprints, evaluate the whole content item, serialize writers, capture the expected selection, and provide an authoritative `is_current` check. Failed or cancelled jobs do not publish; a refused publication leaves the earlier selection intact.

There is no real-model integration. Tests are synthetic only. Contextual overrides are applied by the diagnostic for the current run ([guide](contextual-overrides.md)). Edit-outcome fingerprints (#248) are used by the diagnostic to compare and save the last complete required-edit record; no installed-content outdated marking or installation step exists. The pure coverage-count service (#249) is used by the developer diagnostic to report the current run; it does not read saved bundles. The coverage service is documented in the [filtering coverage guide](filtering-coverage.md).
