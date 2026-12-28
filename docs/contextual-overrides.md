# Contextual overrides (#98)

The core entry points are `contextual_override` and `apply_overrides`; the latter returns effective classifications through `.classified` and unmatched same-content records through `.inactive`. Persistence entry points are `load_overrides`, `set_override`, and `reset_override` in [`contextual_overrides.py`](../src/muteinous/infrastructure/persistence/contextual_overrides.py). This is a core/persistence contract only; no application caller or UI exists (#101, #102).

An override binds a Censor/Keep choice to the verified content ID, segment ID, that segment's source fingerprints, and the exact `SavedOccurrence.input_sha256` judge-input identity defined by [results.py](../src/muteinous/core/filtering/results.py) (#247). The model decision remains separate from the user's effective choice and from the derived filtering bundle. The effective decision's `confidence` and `low_confidence` always describe the model's original answer. Decisions of either confidence are eligible; unconditional and unresolved occurrences cannot receive a new choice. A previously saved choice still applies if reevaluation of its identical binding is unresolved.

Records with changed source, wording/context, match identity, position, or overlapping match identity are inactive and remain stored pending reset. This follows from the judge-input hash and source binding. Returning to identical source and context makes the record active again. A disabled catalog entry yields no occurrence and is not activated by a record. Choices do not propagate between occurrences or modalities.

The store is a schema-versioned JSON file with atomic replacement and a single-writer assumption. Callers must supply verified original fingerprints and a whole-content evaluation. Reset removes active or inactive records.

Verification is synthetic only: no real model or game data, no application caller or UI, and the audio edit planner is not integrated. Edit-outcome fingerprints and stale-preview invalidation are not implemented (#248); effective overrides change required edits, so #248 must account for them. D14/D15 original resolution is not implemented here.
