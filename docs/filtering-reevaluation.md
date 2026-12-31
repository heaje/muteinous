# Filtering edit-outcome reevaluation

The developer diagnostic compares and saves the last complete required-edit
basis using this contract, in addition to reporting current-run audio plans and
coverage through shared preview/reporting services. It does not perform an
installed-content workflow or mark installed content outdated (#101, #102, M4).

The core entry points are [`edit_basis`](../src/muteinous/core/filtering/reevaluation.py),
[`stale_reasons`](../src/muteinous/core/filtering/reevaluation.py),
[`language_reassessment_needed`](../src/muteinous/core/filtering/reevaluation.py),
and [`recalculate_filtering`](../src/muteinous/core/filtering/reevaluation.py).
The effective language fingerprint is in
[`language/outcome.py`](../src/muteinous/core/filtering/language/outcome.py).
Persistence uses [`edit_basis_payloads.py`](../src/muteinous/infrastructure/storage/edit_basis_payloads.py)
and [`ScanPersistence.publish_edit_basis` / `load_edit_basis`](../src/muteinous/infrastructure/storage/scan_persistence.py).

An edit basis records the content ID, audio-settings fingerprint, language
rules and effective language-outcome fingerprints, required-edit digest, and
verified source fingerprints. It records no dialogue, transcript, words, or
occurrence IDs. Stale reasons are source, audio-settings, language,
edits-changed, and edits-unknown. A changed evaluated source asset is stale;
extra current assets are not. Audio-setting changes are stale even when cuts
are identical while audio censorship is enabled; enabling or disabling audio
censorship is also detected (D42). Each planner's isolation skip affects only
its own modality: the other modality's returned edits remain in the digest.
Coverage is marked skipped when either modality skips, while audio and text
eligibility are fingerprinted independently.
This is the [2026-12-28 D55 clarification](architecture/decisions-amendments-december.md#amendment-2026-12-28-mixed-language-isolation-is-independent-per-modality-d55).
Different language-rules signatures request reassessment but are not themselves
a stale reason.

An otherwise-ready beep plan that cannot render at the segment sample rate
makes required edits unknown (`edits` is `None`). The beep tone is included in
the audio-settings fingerprint and edit digest only for the beep style; silence
and reversed fingerprints, and configurations with audio disabled, do not include the tone.

Inference-free recalculation reevaluates unconditional matches, reuses saved
decisions where their full identity still matches, applies bound user choices,
and returns unresolved contextual occurrences as pending. A word, preset, or
region change leaves contextual occurrences pending because of the #247
signature. Callers must provide `unevaluated` segment IDs, filter disabled
modalities through the planners, and serialize writers. D43's value snapshot
is not implemented. The [workflow service](workflow-service.md) provides
application composition for saved-result review and judging; no installed
content workflow exists. The diagnostic calls the pure core preview service
with the [verified-original provider](../src/muteinous/plugins/video_games/originals.py) (#102); there is no UI.
Tests are synthetic only. The persisted edit-basis record is not the D19
installation manifest; M4's manifest record is not implemented.
