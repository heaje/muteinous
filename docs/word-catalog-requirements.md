# Word-catalog data and identity requirements

Status: requirements derived from approved decisions; research input, not an interface/schema decision. The #94 configuration work is merged, but no catalog has been admitted; #95 matcher work remains separate.

## Purpose and traceability

This document records catalog data needs relevant to the merged #94 presets/configuration work and the still-outstanding #95 matcher work. It does not prescribe a storage format or implementation for the admitted catalog, and #94's merge does not constitute catalog adoption. The accepted [configuration contract](censorship-configuration.md) already defines lowercase stable entry IDs, the reserved custom-entry namespace, explicit preset membership and catalog ID plus version identity. The fuller catalog's content hash, variant IDs and migration/storage format are still research or design questions.

| Requirement area | Source decisions | Consumer |
| --- | --- | --- |
| Catalog source comparison, effective preferences, stable identities | D172, D183 | #94, #95 |
| Matching strategies, Unicode boundaries, deterministic behavior and contextual routing | D173 | #95 |
| Evidence versus target identity | D177 | #95 |
| Catalog identity/version in filtering-input validity | D180 | #94, #95 |
| Durable settings and stale overrides | D181 | #94, #98, #100 |
| Entry/occurrence identity distinctions | D175 | #95 |
| User override binding | D176 | #98 |

## Entry model needs

A catalog needs stable opaque entry IDs that are never derived from surface text. Catalog identity must be versioned and include a name, version and content hash suitable for the D180 filtering-input validity signature. It needs aliases, tombstones or renames for migration so persisted tri-state preferences continue to resolve, plus deterministic ordering.

Variants inside an entry need stable sub-IDs so variant-level differences can be represented, as permitted by D173. Per-entry data needs:

- Matching strategy: whole word, explicit stem or phrase; explicit variants/forms.
- Entry- and variant-scoped exclusions, plus global exclusion phrases, with precedence as specified in the [evaluation protocol](word-catalog-evaluation.md#task-contract-and-reference-matcher).
- Category, severity tier, and contextual versus unconditional classification (D173).
- Set of regions where objectionable, with optional per-region severity. Selectable regions are the direction under maintainer review for this research; this is not yet a D172 amendment.
- Target rule distinguishing an evidence phrase from a targeted word or whole phrase (D177).
- Language tag (English only for now), provenance/attribution reference per entry or source, and status (`active` or `deprecated`).

## Preset and preference needs

Built-in Light, Moderate and Strict presets need stable preset IDs and version identity. Two membership approaches have trade-offs:

- Rules over tiers are compact, but tier changes can silently change membership and must change the signature.
- Explicit membership is stable but verbose.

Recommendation for evaluation only: source rules could be evaluated at load, with resolved membership included in the catalog/preset version hash. This is not an approved design. The accepted configuration interface uses explicit resolved membership; the admitted catalog's source representation remains undecided.

Preference resolution follows D172: effective preset, then global explicit entry preferences, then per-content preferences. Each preference is tri-state (`inherit`, `enable`, `disable`). Custom user entries need a namespace that cannot collide with built-in IDs and the minimum same fields; text, strategy and contextual flag are required, with a documented default for contextual classification.

### Region selection (proposed)

Provide a global and per-content setting listing selected regions. The default is the user's own region; other regions can be enabled or disabled. Resolve the effective preset over the selected regions, then global explicit entry preferences, then per-content entry preferences (tri-state), so region selection and entry preferences are independent layers. An entry objectionable in no selected region is inactive for that user unless explicitly enabled. Changing selected regions changes the effective filtering and therefore the filtering-input validity signature (D180), triggering D181's inexpensive recalculation and pending-reevaluation behavior. Persist region identifiers, not surface text.

### Proposed D172 amendment (for maintainer decision; not recorded in the decision log)

Add selectable regions to effective filtering, defaulting to the user's region, with global and per-content region selection layered independently from global and per-content entry preferences. Preset evaluation uses selected regions before applying explicit entry preferences. Open questions for a separately approved region-selection change: how the user's region is determined (OS locale or explicit choice); initial region enumeration (US and UK/Commonwealth, and whether finer regions); per-content override semantics; how mixed-region content is handled; and how a missing entry region mapping behaves (treat as all regions, while reporting region data as absent).

Persist entry IDs and tri-state values, never surface text. When an entry is deprecated or removed, its stored choice becomes inactive and is reported, not silently dropped, consistent with D176 and D181.

## Matcher needs (#95)

The matcher needs Unicode normalization and boundary handling, exact mapping of spans to original code-point offsets, and deterministic precedence as specified by the [evaluation protocol](word-catalog-evaluation.md#task-contract-and-reference-matcher). The matcher must expose the entry and variant IDs so region data can be applied after matching, during entry selection, not inside matching. Automatic inflection must be qualified separately; prefer explicit variants over automatic suffix rules.

Represent the matched evidence span separately from the targeted span. Per-occurrence stable identity inputs include content ID, segment ID, span, entry ID and variant ID; repeated occurrences must not be conflated. Unresolved classification conflicts route to the judge, consistent with D173 and D175.

The matcher must not assume per-title data (D132–D133).

## Judge interface data needs

The judge receives the category label and exact occurrence identity used by [context-model evaluation](context-model-evaluation.md), whose categories are deity, profanity-mild, profanity-strong and slur-ambiguous. The mapping from catalog categories to those judge categories is a #95 requirement to settle, not a decision made here. Open mapping questions include how crude, sexual/anatomical and regional categories route, and how mixed or absent category information is represented without invention.

## Data hygiene

Catalogs are data-driven. Bundled data must not contain per-game/title rows, consistent with D132–D133. Keep generic reusable data separate from title-specific evidence.

## Open questions for catalog admission and matcher owners

Do not decide these here:

- Variant ID format and stable entry-ID assignment/migration within the accepted interface.
- Storage format (for example TOML or JSON).
- Content-hash definition and canonicalization.
- Alias/tombstone mechanism.
- How the user's region is determined (OS locale or explicit choice).
- Initial region enumeration (US and UK/Commonwealth, and whether finer regions).
- Per-content region override semantics and handling mixed-region content.
- How a missing entry region mapping behaves (treat as all regions, report region data as absent).
- Whether admitted catalog source data encodes presets as rules or explicit lists (the current interface consumes explicit membership).
