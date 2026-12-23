# Effective censorship configuration (M3.3)

> **Regional follow-up:** [WC-D01–WC-D18](https://github.com/heaje/muteinous/issues/92#issuecomment-7643096459) approves shared core, five selectable regions, OS initialization with US fallback, persisted whole-set global/content inheritance or replacement, union preset membership and existing explicit preference precedence. See [canonical amendment](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) and [#167](https://github.com/heaje/muteinous/issues/167). The accepted #94 implementation below is unchanged; region selection is not yet implemented or verified.

> **Approved December 12 follow-up (not implemented in production):** [F1b and F3a](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92) require explicit individual entry enable/disable to override both regions and presets, an individual-only (no preset) selection, and complete applicable built-in Strict membership. Preserve global/content precedence and unknown IDs. Issue #167 owns production configuration and migration; #95 owns matching integration. The existing production behavior below is unchanged.

## Purpose and scope

This slice implements the durable user settings and effective configuration foundations in [D172](architecture/decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences), [D179](architecture/decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities), and [D181](architecture/decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation). It relates to the edit-padding and fidelity requirements in [D34–D41](architecture/decisions.md) and the distinct filtering-input identity in [D180](architecture/decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints).

This is not a catalog or word-data release, matcher, contextual override store, reevaluation/outdated-marking service, edit planner, effective-edit-outcome fingerprint, style implementation beyond silence/asterisks, named-preset feature, Apply flow, or UI.

## Module map

- [`catalog.py`](../src/muteinous/core/filtering/catalog.py): stable catalog interface; no catalog is admitted.
- [`settings.py`](../src/muteinous/core/filtering/settings.py): validated immutable global and content settings.
- [`effective.py`](../src/muteinous/core/filtering/effective.py): effective resolution and fingerprints.
- [`censorship_settings.py`](../src/muteinous/infrastructure/persistence/censorship_settings.py): separate durable user-settings file.

## Resolution

The effective preset is the content preset when set, otherwise the global preset. For catalog entries, explicit preset membership supplies the base state; a global tri-state preference then overrides it, followed by a content tri-state preference. Custom entries are defined globally only, enabled by default, and then subject to global and per-content tri-state entry preferences just like catalog entries; content settings cannot define custom entries. Each audio field independently inherits from global settings unless overridden for that content. Audio and native-text enablement are independent and both default on. Unrelated global changes continue to propagate to content without overrides. Disabled entries are absent from the effective enabled-entry snapshot; unknown IDs remain inert because no catalog is consulted by persistence.

For example, a global Moderate preset with `entry.alpha` disabled can be overridden to enabled for `content-a`, while only that content's `after_ms` changes; its other audio values still come from the global settings.

## Provisional values

Pending M3.8 qualification in [issue #99](https://github.com/heaje/muteinous/issues/99) (“M3.8 — Shared censorship styles and edit planning”), the settings model uses Strict as its default preset, 80/80/8 ms before/after/fade defaults with a cosine curve, silence and asterisks as selectable styles, 1000 ms margin and 500 ms fade ceilings, and integer milliseconds. Other D179 styles are modeled but currently rejected with a qualification reason. These are provisional configuration values, not qualified evidence.

**Dated note (2026-12-22):** The maintainer decided that the censoring step in [#99](https://github.com/heaje/muteinous/issues/99) will use the neighbor-bounded tail rule recorded in the [2026-12-22 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99). That is a design decision only. It is not implemented; the settings model, its 80/80/8 ms defaults and cosine curve are unchanged, and the rule's constants are not settings. The open #99 questions, including interaction with user-set after margins, are listed in the amendment. Further dated note (2026-12-22): the remaining #124 research ended by the [end of censorship boundary research amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124). The 80 ms start, 60 ms extra tail and 40 ms guard are accepted as the fixed expansion on development evidence; they are not settings, and the 80/80/8 ms defaults are unchanged.

## Snapshots and fingerprints

The effective snapshot contains catalog identity, selected preset, enabled catalog entry IDs and custom entries, modality enablement, and effective audio/text values. Its audio fingerprint covers audio enablement and every audio value, even while audio is disabled; this can report a change that does not affect current output, but will not miss an audio-setting change. The text fingerprint covers text enablement and style. The policy fingerprint covers catalog ID/version, preset, effective enabled IDs, and custom entries. The combined fingerprint combines those three component fingerprints. These identities compare effective values rather than their source, consistent with [D42–D44](architecture/decisions.md).

The policy fingerprint is a D180 filtering-input identity ingredient, **not** the actual effective-edit-outcome fingerprint required for installed-content comparison. That later work belongs to [#100 M3.9 Filtering persistence and selective reevaluation](https://github.com/heaje/muteinous/issues/100).

## Persistence

`censorship-settings.json` is a single small schema-versioned JSON file (`schema_version: 1`) under a caller-provided root. Its shape is `{"schema_version":1,"global":{...},"content":{"<opaque content ID>":{...}}}`. Global values are complete; content values are sparse and contain only explicit overrides. Writes use a temporary file in the same directory, flush and fsync it, then atomically replace the destination. There is a single-writer assumption and no cross-process lock.

Unreadable, malformed, unknown-version, structurally invalid, or invalid-value files are refused, never silently repaired or rewritten. Unknown/retired entry IDs in preferences are retained without catalog validation. Custom entry text is user data and is not logged. A later schema requires an explicit migration; unknown versions are refused.

## Catalog interface for research #92 (M3.1)

Catalog entry IDs use stable lowercase ASCII syntax, are never reused, and reserve the `custom.` prefix. Each entry has explicit membership for Light, Moderate, and Strict; membership does not imply nesting. `catalog_id` plus `version` identifies the catalog for the policy fingerprint, so any entry-set or membership change requires a new version. Retired IDs remain unused. No catalog is admitted here, this interface establishes no word list, and adoption requires separate maintainer approval under [D172](architecture/decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences) and [D183](architecture/decisions-filtering.md#d183--m2-exit-m3-scope-and-separate-adoptionacceptance-gates).

## Contextual override boundary

Source-bound contextual override records under [D176](architecture/decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review) and [D181](architecture/decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation), including M3.7 #98 and M3.9 #100, require a separate store and are not implemented here. They are never keyed or reattached by entry settings. A disabled entry is never reactivated by a contextual override.

## Verification and limits

Verification in this slice is synthetic unit testing only. There is no real-game or real-catalog evidence, and provisional values have not been qualified.
