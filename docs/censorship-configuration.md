# Effective censorship configuration (M3.3)

> **Regional follow-up:** [#167](https://github.com/heaje/muteinous/issues/167) implements region selection, the individual-only (no preset) choice and settings migration from the [2026-12-11](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) (WC-D04-D06) and [2026-12-12](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92) (F1b) amendments, verified with synthetic catalogs only. Loading the word catalog and matching, including which forms an explicitly enabled entry covers, belong to #95.

## Purpose and scope

This slice implements the durable user settings and effective configuration foundations in [D172](architecture/decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences), [D179](architecture/decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities), and [D181](architecture/decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation). It relates to the edit-padding and fidelity requirements in [D34–D41](architecture/decisions.md) and the distinct filtering-input identity in [D180](architecture/decisions-filtering.md#d180--immutable-filtering-results-and-distinct-validityoutcome-fingerprints).

This is not a catalog or word-data release, installed-content outdated-marking service, edit planner, style implementation beyond silence/asterisks, named-preset feature, Apply flow, or UI. The #248 core edit-outcome basis is documented in the [reevaluation guide](filtering-reevaluation.md); the developer diagnostic compares and saves a required-edit record, but does not mark installed content outdated.

The developer diagnostic command applies effective per-content settings when configured and prints a `Per-game settings:` line.

## Module map

- [`catalog.py`](../src/muteinous/core/filtering/catalog.py): stable catalog interface; no catalog is admitted.
- [`regions.py`](../src/muteinous/core/filtering/regions.py): selectable region IDs and the country-based first-setup default.
- [`region.py`](../src/muteinous/infrastructure/platform/region.py): read the OS regional setting.
- [`settings.py`](../src/muteinous/core/filtering/settings.py): validated immutable global and content settings.
- [`effective.py`](../src/muteinous/core/filtering/effective.py): effective resolution and fingerprints.
- [`censorship_settings.py`](../src/muteinous/infrastructure/persistence/censorship_settings.py): separate durable user-settings file.

## Resolution

The effective preset is the content preset when set, otherwise the global preset. The preset choice `none` selects no preset: no catalog entry is on unless a preference enables it. For catalog entries, explicit preset membership in the shared core or in any selected region supplies the base state (a union, one result per entry ID; a region never removes a membership); a global tri-state preference then overrides it, followed by a content tri-state preference. Custom entries are defined globally only, enabled by default, and then subject to global and per-content tri-state entry preferences just like catalog entries; content settings cannot define custom entries. Each audio field independently inherits from global settings unless overridden for that content. Audio and native-text enablement are independent and both default on. Unrelated global changes continue to propagate to content without overrides. Custom entries do not depend on the preset or region choice. Disabled entries are absent from the effective enabled-entry snapshot; unknown IDs remain inert because no catalog is consulted by persistence.

## Regions

The selectable regions are `us`, `ca`, `uk-ie`, `au-nz` and `za`; the shared core is always active and is not a region. There is one global selection. A content item either inherits the whole global set or replaces it with its own set; there is no per-region override. An empty set, global or per content, means core only.

The global selection is initialized once from the OS regional setting and then stored:

- Windows: the user's "Country or region" setting (`GetUserDefaultGeoName`).
- Linux and macOS: the territory of `LC_ALL`, otherwise `LANG` (for example `en_GB.UTF-8`). A process started without these variables, as macOS desktop applications can be, falls back to `us`; no native macOS region lookup is implemented.
- `US`, `CA`, `GB`/`IE`, `AU`/`NZ` and `ZA` map to their region. Any other, unknown or unavailable value gives `us`.

Later OS changes never overwrite a stored selection.

**Unknown and retired region IDs** follow the entry ID rule: a syntactically valid ID that is not one of the five is stored and preserved, but has no effect on resolution or fingerprints. It does not trigger the `us` fallback, so a selection containing only such IDs means core only.

For example, a global Moderate preset with `entry.alpha` disabled can be overridden to enabled for `content-a`, while only that content's `after_ms` changes; its other audio values still come from the global settings.

## Provisional values

Pending M3.8 qualification in [issue #99](https://github.com/heaje/muteinous/issues/99) (“M3.8 — Shared censorship styles and edit planning”), the settings model uses Strict as its default preset, 80/80/8 ms before/after/fade defaults with a cosine curve, silence and asterisks as selectable styles, 1000 ms margin and 500 ms fade ceilings, and integer milliseconds. Other D179 styles are modeled but currently rejected with a qualification reason. These are provisional configuration values, not qualified evidence.

**Dated note (2026-12-22):** The maintainer decided that the censoring step in [#99](https://github.com/heaje/muteinous/issues/99) will use the neighbor-bounded tail rule recorded in the [2026-12-22 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99). That is a design decision only. It is not implemented; the settings model, its 80/80/8 ms defaults and cosine curve are unchanged, and the rule's constants are not settings. The open #99 questions, including interaction with user-set after margins, are listed in the amendment. Further dated note (2026-12-22): the remaining #124 research ended by the [end of censorship boundary research amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124). The 80 ms start, 60 ms extra tail and 40 ms guard are accepted as the fixed expansion on development evidence; they are not settings, and the 80/80/8 ms defaults are unchanged.

**Dated note (2026-12-28):** The rule is implemented as a core contract under the [2026-12-28 amendment (#243)](architecture/decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243), but nothing in the application uses it. The settings model, defaults and ranges are unchanged; the 60 ms and 40 ms constants are not settings.

## Snapshots and fingerprints

The effective snapshot contains catalog identity, selected preset, effective region IDs (sorted, supported regions only), enabled catalog entry IDs (and, separately, those enabled by an explicit preference), custom entries, modality enablement, and effective audio/text values. Its audio fingerprint covers audio enablement and every audio value, even while audio is disabled; this can report a change that does not affect current output, but will not miss an audio-setting change. The text fingerprint covers text enablement and style. The policy fingerprint covers catalog ID/version, preset, effective region IDs, effective enabled IDs, explicitly enabled IDs, and custom entries. Regions and explicit enablement count even when the enabled IDs are unchanged, because both can change which forms matching applies (F1b). The combined fingerprint combines those three component fingerprints. These identities compare effective values rather than their source, consistent with [D42–D44](architecture/decisions.md).

The policy fingerprint is a D180 filtering-input identity ingredient, **not** the actual effective-edit-outcome fingerprint. #248 implements a separate core edit-basis comparison used by the developer diagnostic; its audio-settings comparison considers settings only while audio censorship is enabled. Installed-output comparison, including the D19 manifest record, is not implemented (M4).

## Persistence

`censorship-settings.json` is a single small schema-versioned JSON file (`schema_version: 2`) under a caller-provided root. Its shape is `{"schema_version":2,"global":{...},"content":{"<opaque content ID>":{...}}}`. Global values are complete, including `regions`; content values are sparse and contain only explicit overrides, so an absent `regions` inherits and `[]` means core only. Region lists are written sorted. Loading when no file exists writes the first-setup file, so loading is a write under the single-writer rule. Callers change settings by editing the loaded record; replacing global settings replaces the region selection too. Writes use a temporary file in the same directory, flush and fsync it, then atomically replace the destination. There is a single-writer assumption and no cross-process lock.

Unreadable, malformed, unknown-version, structurally invalid, or invalid-value files are refused, never silently repaired or rewritten. Unknown/retired entry IDs in preferences are retained without catalog validation. Custom entry text is user data and is not logged.

A valid schema-1 file is migrated on load: every stored value is kept, content records inherit regions, and the global selection comes from the OS as at first setup. The file is rewritten as schema 2 with atomic replacement; builds that only know schema 1 then refuse it. An invalid schema-1 file is refused and left unchanged. A later schema requires its own explicit migration; unknown versions are refused.

## Catalog interface for research #92 (M3.1)

Catalog entry IDs use stable lowercase ASCII syntax, are never reused, and reserve the `custom.` prefix. Each entry lists its preset membership explicitly for the shared core (`preset_ids`) and for each region that adds any (`regional`); membership does not imply nesting, and an entry may have none. The preset ID `none` is reserved for the settings choice. That every qualifying built-in profile includes Strict (F3a) is a rule for catalog data, not enforced by this interface. Entry aliases for retired IDs are not applied here. `catalog_id` plus `version` identifies the catalog for the policy fingerprint, so any entry-set or membership change requires a new version. Retired IDs remain unused. No catalog is admitted here, this interface establishes no word list, and adoption requires separate maintainer approval under [D172](architecture/decisions-filtering.md#d172--data-driven-word-catalog-and-effective-preferences) and [D183](architecture/decisions-filtering.md#d183--m2-exit-m3-scope-and-separate-adoptionacceptance-gates).

## Contextual override boundary

Source-bound contextual override records are implemented separately under [D176](architecture/decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review) and [D181](architecture/decisions-filtering.md#d181--durable-user-decisions-and-selective-reevaluation) in [#98](contextual-overrides.md); they are not part of this settings store. They are never keyed or reattached by entry settings. A disabled entry is never reactivated by a contextual override.

## Verification and limits

Verification in this slice is synthetic unit testing only. There is no real-game or real-catalog evidence, and provisional values have not been qualified.
