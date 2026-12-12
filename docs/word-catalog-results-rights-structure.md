# Issue #92 word-catalog research results — rights structure

[Parent record and current limitations](word-catalog-results.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

## G1 rights inventory

This is a comparison of declared metadata and the [protocol's pinned table](word-catalog-evaluation-candidate-evidence.md#pinned-candidate-table-metadata-phase-evidence-2026-12-11), not legal review or clearance. “Stated provenance” reports what the source declares, not independently established item-level origin.

| Candidate | Declared licence and holder line | Stated provenance | Conflict / unresolved issue | G1 hypothesis on declared metadata |
|---|---|---|---|---|
| Hushpatch | Repository GPL-3.0; no data-file holder line recorded in the protocol | Maintainer predecessor; history shows ten commits by maintainer. Header names a monkeyplug BSD-3 starting point and words found in English text of three commercial games. | Consent and authority to relicense maintainer-owned additions are unresolved. Rights in game-text-derived words are unresolved. BSD-3 notice obligations may apply to derived portions. GPL-3.0 repository terms differ from the project's Apache-2.0 terms. | **Needs exception / additional rights verification.** No assumption of sole ownership or consent. |
| dsojevic | MIT; “Copyright (c) 2021 David Sojevic” | README says many severity values began with an unclassified default; word origin unstated. | Upstream provenance is unclear; one-commit history limits traceability. | **Likely fails** unless provenance is clarified or maintainer exception approved. |
| mod-tc | MIT; “Copyright (c) 2021 Surge AI” | Surviving host of an upstream repository that no longer resolves; word origin unstated. | Other mirrors reportedly declare MIT or CC0; origin and repository continuity remain unclear. | **Unknown/conflicting; exception or clarification needed.** |
| LDNOOBW | CC-BY-4.0; Creative Commons Attribution 4.0 International, README says (c) 2012–2020 Shutterstock, Inc. | Stated criterion describes terms not to suggest; item-level origin unstated. | Secondary sources reportedly call it public domain, conflicting with declared terms. Attribution and actual provenance need verification. | **Needs attribution/provenance verification.** |
| cuss | MIT; “Copyright (c) 2016 Titus Wormer” | README cites CMU lists, a Wikipedia ethnic-slur list, and contributions. | Wikipedia material is CC-BY-SA; that conflicts with MIT-only metadata. CMU status and item-level origins remain unresolved. | **Likely fails** absent resolution or explicit exception. |
| monkeyplug | BSD-3-Clause; “Copyright (c) 2021, SG” | Word origin unstated; available history shows maintenance edits since 2021-12-31. | Source/entry provenance is unknown; preserve BSD notice if any material is used. | **Unknown absent provenance verification; notice required.** |

LDNOOBW's stated CC-BY-4.0 requires attribution if used. Cuss's reported Wikipedia CC-BY-SA source creates a share-alike conflict with its top-level MIT declaration. Ofcom reuse terms for research-derived ratings remain unresolved. The [licensing guidance](licensing.md) requires actual rights and attribution review before adoption or distribution; metadata screening is not legal clearance.

## G7 structure and identity fit

The [requirements](word-catalog-requirements.md) call for stable opaque IDs not derived from surface text; catalog name, version and content hash; aliases/tombstones/renames for migration; deterministic ordering; stable variant sub-IDs; entry/variant/global exclusions; categories, severity and contextuality; per-entry regions with optional regional severity; target rule; language, provenance/attribution and active/deprecated status. The comparison has only a pinned commit version, supplied by the research adapter, and does not establish a content-hash validity signature.

| Catalog | Identity/version | Categories, severity, ambiguity | Variants/exclusions | Regional data | Fit summary |
|---|---|---|---|---|---|
| Hushpatch | File-order IDs, no stable opaque IDs; pinned commit only | Category, three severity levels, ambiguity flag; no severe level | Forms, idiom phrases, global innocent/allow structures | Absent | Best schema precedent, but lacks identity migration, regions, per-entry provenance and stable variant IDs |
| dsojevic | Native IDs, but duplicates observed; pinned commit only | Six categories, four severity levels; no ambiguity flag | Exceptions exist; unsupported wildcard exception semantics; no mapped explicit variants | Absent | Stronger metadata than flat lists, but no stable version/hash contract, context, or regions |
| mod-tc | IDs derived from row numbers; pinned commit only | Category and tier fields; no context flag | Canonical forms are not variants; exclusions absent | Absent | Some classification metadata, but derived identity and missing required fields |
| cuss | IDs derived from object keys / adapter handling; pinned commit only | Rating is not severity; contextuality ambiguous at rating 0 | No variants or exclusions recorded | Absent | Does not meet needed severity or identity model |
| LDNOOBW | IDs derived from line position; pinned commit only | No category, severity, or ambiguity fields | No variants or exclusions | Absent | Flat list; insufficient model and identity support |
| monkeyplug | IDs derived from line position; pinned commit only | No category, severity, or ambiguity fields | No variants or exclusions; pipe semantics undocumented | Absent | Flat list; insufficient model and identity support |

None fully meets the protocol's G7 test for stable or derivable machine-readable entry IDs and versioning together with the requirements' content-hash identity and migration support. Hushpatch is closest as a schema model because it separates categories, levels, ambiguity, idioms, innocent phrases and allow structures, but its IDs are not stable and it lacks regional fields, stable variant sub-IDs, catalog content-hash identity and migration aliases/tombstones.

