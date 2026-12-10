# Word-catalog data and identity requirements

Status: requirements derived from approved decisions; research input, not an interface/schema decision. No catalog has been admitted.

## Purpose and traceability

This document records data needs for #94 presets/configuration and #95 matcher work. It does not prescribe a storage format or implementation.

| Requirement area | Source decisions | Consumer |
| --- | --- | --- |
| Catalog source comparison, effective preferences, stable identities | D172, D183 | #94, #95 |
| Matching strategies, Unicode boundaries, deterministic behavior and contextual routing | D173 | #95 |
| Evidence versus target identity | D177 | #95 |
| Catalog identity/version in filtering-input validity | D180 | #94, #95 |
| Durable settings and stale overrides | D181 | #94 |
| Entry/occurrence identity distinctions | D175 | #95 |
| User override binding | D176 | #94, #95 |

## Entry model needs

A catalog needs stable opaque entry IDs that are never derived from surface text. Catalog identity must be versioned and include a name, version and content hash suitable for the D180 filtering-input validity signature. It needs aliases, tombstones or renames for migration so persisted tri-state preferences continue to resolve, plus deterministic ordering.

Variants inside an entry need stable sub-IDs so variant-level differences can be represented, as permitted by D173. Per-entry data needs:

- Matching strategy: whole word, explicit stem or phrase; explicit variants/forms.
- Entry- and variant-scoped exclusions, plus global exclusion phrases, with precedence as specified in the [evaluation protocol](word-catalog-evaluation.md#task-contract-and-reference-matcher).
- Category, severity tier, and contextual versus unconditional classification (D173).
- Region set where objectionable, with optional per-region severity. Region data is additive; union is the default evaluation assumption recorded in the [protocol](word-catalog-evaluation.md#label-guide-and-review).
- Target rule distinguishing an evidence phrase from a targeted word or whole phrase (D177).
- Language tag (English only for now), provenance/attribution reference per entry or source, and status (`active` or `deprecated`).

## Preset and preference needs

Built-in Light, Moderate and Strict presets need stable preset IDs and version identity. Two membership approaches have trade-offs:

- Rules over tiers are compact, but tier changes can silently change membership and must change the signature.
- Explicit membership is stable but verbose.

Recommendation for evaluation only: rules are evaluated at load, with resolved membership included in the catalog/preset version hash. This is a data need, not an approved design.

Preference resolution follows D172: effective preset, then global explicit entry preferences, then per-content preferences. Each preference is tri-state (`inherit`, `enable`, `disable`). Custom user entries need a namespace that cannot collide with built-in IDs and the minimum same fields; text, strategy and contextual flag are required, with a documented default for contextual classification.

Persist entry IDs and tri-state values, never surface text. When an entry is deprecated or removed, its stored choice becomes inactive and is reported, not silently dropped, consistent with D176 and D181.

## Matcher needs (#95)

The matcher needs Unicode normalization and boundary handling, exact mapping of spans to original code-point offsets, and deterministic precedence as specified by the [evaluation protocol](word-catalog-evaluation.md#task-contract-and-reference-matcher). Automatic inflection must be qualified separately; prefer explicit variants over automatic suffix rules.

Represent the matched evidence span separately from the targeted span. Per-occurrence stable identity inputs include content ID, segment ID, span, entry ID and variant ID; repeated occurrences must not be conflated. Unresolved classification conflicts route to the judge, consistent with D173 and D175.

The matcher must not assume a region setting or per-title data (D132–D133).

## Judge interface data needs

The judge receives the category label and exact occurrence identity used by [context-model evaluation](context-model-evaluation.md), whose categories are deity, profanity-mild, profanity-strong and slur-ambiguous. The mapping from catalog categories to those judge categories is a #95 requirement to settle, not a decision made here. Open mapping questions include how crude, sexual/anatomical and regional categories route, and how mixed or absent category information is represented without invention.

## Data hygiene

Catalogs are data-driven. Bundled data must not contain per-game/title rows, consistent with D132–D133. Keep generic reusable data separate from title-specific evidence.

## Open questions for #94/#95 owners

Do not decide these here:

- Entry and variant ID format.
- Storage format (for example TOML or JSON).
- Content-hash definition and canonicalization.
- Alias/tombstone mechanism.
- Region enumeration.
- Whether presets are rules or explicit lists.
