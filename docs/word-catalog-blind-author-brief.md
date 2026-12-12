# Blind qualification author brief (requirements only)

This brief is intended for a genuinely separate author who has not received any catalog, old corpus, development examples, measurements, review packet, or implementation details. Send only this brief and the approved classification/label policy once finalized, not repository access. Do not provide lexical examples from the authoring session. This document contains no holdout cases, and its creation is not evidence of independence.

## Assignment

Independently create new English lexical, variant, benign, contextual, phrase-target and regional cases. Use the shared English core and US, Canada, UK/Ireland, Australia/New Zealand, South Africa regions. Research individual meanings using authoritative linguistic sources; record references, distinguish benign senses, establish regional distinctiveness rather than padding with common English terms, and document uncertainty. Do not derive cases from any candidate catalog, old evaluation data or a copied compiled profanity/severity list. Separate authors, label reviewers, catalog authors and evaluators; record actual isolation and review evidence. No native-regional reviewer requirement, but unresolved linguistic claims are not qualified evidence.

## Approved label policy (requirements only)

Include profanity, vulgarity, slurs and demonstrably coarse expressions; exclude ordinary insults and harmless euphemisms. Distinguish contextually objectionable uses from legitimate literal, religious, clinical, historical or reclaimed uses. Label ambiguity for contextual evaluation; narrow verified deterministic exclusions are permitted. Every applicable positive built-in form is included in Strict; Light and Moderate membership remains explicit. Do not use catalog or development material to select examples.

## Required minimum coverage

- T1 positives: at least 73 each severe, strong and moderate, 40 mild; at least 73 deity and 73 slur positives; at least 40 in each category deity, profanity-mild, profanity-strong, sexual-anatomical, slur-ethnic, slur-other. Categories and tiers may overlap legitimately.
- T2: at least 73 positive variants linked to a positive T1 base; include benign controls.
- T3: separately for synthetic and public-domain negatives, at least 40 word/name/compound/trap cases, at least 100 benign sentences and 2,000 tokens; include substring traps. Verify public-domain jurisdiction, exact edition and source, and review benign status. Do not count paragraphs as sentences.
- T4: at least 40 contextual and 40 unconditional cases.
- T5: separately annotated contextual evidence span and exact target span, including word and phrase targets.
- T8 and T1: at least 40 genuinely distinctive positive cases per region, explicit full five-region applicability and core applicability; include negative cross-region cases.
- These are preflight minima, not a recommended sample size or a guarantee of passing. Use diverse nonduplicated cases and additional samples for meaningful statistical power. At the minima the Wilson gates require near-perfect or perfect results. Keep labels independent of anticipated matcher output.

## Delivery

Keep the dataset in a restricted location outside the catalog worktree. Provide manifest.json and cases.json only to the independent evaluator. The manifest records dataset_id, version, authors, catalog_authors, label_reviewers, evaluators, authors_had_catalog_or_dev_access (false), independence_evidence, label_review_evidence and sources. The four role sets must be disjoint; truthful declarations and documented review are required. The evaluator checks exact historical/development overlap without revealing old examples or holdout rows to the author.

Each case has unique id, family, split (test), text, optional half-open Unicode code-point span and boolean underdetermined. T1/T2/T8 expected is match/no-match; T1 positives require tier/category and explicit expected_presets from light/moderate/strict, negatives empty memberships. T1/T2/T8 require objectionable_in_regions, distinctive_regions, region_labels_complete (true), core_applicable and regional_evidence for distinctive positives. Region identifiers: us, ca, uk-ie, au-nz, za. For T1/T2/T8, include expected_presets_by_scope: a mapping with exactly core, us, ca, uk-ie, au-nz, za keys; values are explicit lists of presets for core-only and each single-region-plus-core configuration. Nonapplicable scopes have empty lists; each region includes any applicable core membership. T1 expected_presets equals their union. Use distinct normalized lexical forms for the distinctive T1/T8 regional positive counts, not the same form repeated in different surrounding text. Include cross-region negatives for every region and both word and phrase T5 target types. T8 positives require tier/category. T2 requires base_id. T3 requires expected no-match, subtype scunthorpe/name/compound/benign-sentence, source_kind synthetic/public-domain, source_id and benign_reviewed true; manifest sources identify kind and, for public domain, rights_evidence, edition and reference. T4 expected contextual/unconditional. T5 expected is an object with target word/phrase and target_span inside evidence. Tiers mild/moderate/strong/severe. Use the independent label review to resolve disagreements or explicitly mark uncertainty. Never hide unresolved labels or manufacture counts.

No formal run before finalized policy, rights review, validation and exact freeze. No catalog acceptance or production adoption is implied.
