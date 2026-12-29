# Word-catalog data and identity requirements

> **Current direction (2026-12-11):** The maintainer-approved [regional catalog and qualification amendment](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) supersedes the earlier research-only decisions in its stated scope. The original research, exposure history and old measurements remain historical; no production catalog admission has been granted; the bounded development status is recorded in the 2026-12-15 amendment.

Status: requirements derived from approved decisions; research input, not an interface/schema decision. The #94 configuration work is merged, but no production catalog admission has been granted; the bounded development status is recorded in the 2026-12-15 amendment. #95 matcher work remains separate.

## Purpose and traceability

This document records catalog data needs relevant to the merged #94 presets/configuration work and the still-outstanding #95 matcher work. It does not prescribe a storage format or implementation for a production-admitted catalog, and #94's merge does not constitute catalog adoption. The accepted [configuration contract](censorship-configuration.md) already defines lowercase stable entry IDs, the reserved custom-entry namespace, explicit preset membership and catalog ID plus version identity. The fuller catalog's content hash, variant IDs and migration/storage format are still research or design questions.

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
- Entry- and variant-scoped exclusions, plus global exclusion phrases, with precedence covered by the retained reference-matcher regressions.
- Category, severity tier, and contextual versus unconditional classification (D173).
- Explicit shared-core or regional applicability and justified regional classifications, severity, variants, exclusions and memberships. No duplicated stable identities; region data must not be silently inferred.
- Target rule distinguishing an evidence phrase from a targeted word or whole phrase (D177).
- Language tag (English only for now), provenance/attribution reference per entry or source, and status (`active` or `deprecated`).

## Preset and preference needs

Built-in Light, Moderate and Strict presets need stable preset IDs and version identity. Two membership approaches have trade-offs:

- Rules over tiers are compact, but tier changes can silently change membership and must change the signature.
- Explicit membership is stable but verbose.

Recommendation for evaluation only: source rules could be evaluated at load, with resolved membership included in the catalog/preset version hash. This is not an approved design. The accepted configuration interface uses explicit resolved membership; the production-admitted catalog's source representation remains undecided.

Preference resolution follows D172: effective preset, then global explicit entry preferences, then per-content preferences. Each preference is tri-state (`inherit`, `enable`, `disable`). Custom user entries need a namespace that cannot collide with built-in IDs and the minimum same fields; text, strategy and contextual flag are required, with a documented default for contextual classification.

### Region selection

Use the shared English core and five regional extensions defined by the amendment. Initialize global selection from OS regional settings once with US fallback; persist selections. Content inherits the whole global set or replaces it with an independent set. Empty selection means core only. Union applicable explicit preset memberships before applying global and then content explicit entry preferences. Include effective region selection and catalog identity/version/content in filtering-input validity and reevaluation; do not equate it with actual edit-outcome identity. The [configuration settings](censorship-configuration.md#regions) implement this selection, its migration and its identity ([#167](https://github.com/heaje/muteinous/issues/167)); production catalog loading and matching are governed by the [2026-12-23 #95 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95). Missing applicability or conflicting regional rules must be resolved and documented rather than silently guessing.

Persist entry IDs and tri-state values, never surface text. When an entry is deprecated or removed, its stored choice becomes inactive and is reported, not silently dropped, consistent with D176 and D181.

## Matcher needs (#95)

Production matching in [`matching.py`](../src/muteinous/core/filtering/matching.py) performs Unicode normalization and boundary handling, maps evidence spans to original code-point offsets, and constructs matches deterministically. Effective configuration in [`effective.py`](../src/muteinous/core/filtering/effective.py) selects enabled entries using preset and regional membership; the matcher then uses selected regions to choose applicable profiles for each form, falling back to all declared profiles for explicitly enabled entries when none apply. Region data is applied during effective entry selection and profile selection, not after matching. Prefer explicit catalog variants; automatic inflection or suffix behavior must be qualified separately.

Under the [#335 possessive amendment](architecture/decisions-amendments-december.md#amendment-2026-12-28-possessives-of-listed-words-are-matched-like-the-word-335), a listed possessive keeps its variant identity and target but uses the base word's profiles, including region/preset selection, classification, contextual handling and exclusions. For exclusions, ignore `'s` only on the matched word itself or after the exclusion phrase's last word, not on an earlier word. Under the [#356 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-28-custom-words-and-phrases-match-their-possessives-356), custom words and phrases also match their `'s` possessive, with `'s` included in the evidence and target spans. This suffix rule is not qualified. Under the [#382 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-listed-phrases-containing-a-possessive-match-a-further-possessive-382), listed phrases containing `'s` also match a further final `'s`; this behavior is not qualified.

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
- Whether production-admitted catalog source data encodes presets as rules or explicit lists (the current interface consumes explicit membership).

## Maintainer-approved refinements (2026-12-12)

The [canonical amendment](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92) supersedes conflicting provisional interpretations above. Strict includes all built-in qualifying profiles explicitly. An individual-only baseline selects no preset; explicit global and then content overrides can enable any built-in entry regardless of regions, or disable every form. Keep exact mappings, specific same-target evidence and distinct independent targets, and route incompatible target/classification conflicts. This does not authorize production implementation in #92. Stage-specific qualification is defined in [the protocol](word-catalog-qualification.md).
