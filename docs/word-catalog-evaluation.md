# Word-catalog comparative evaluation protocol

Status: protocol committed before any measurement; no catalog acquired, copied or adopted.

This is research only under [D172, D183](architecture/decisions.md). Research, acquisition, adoption and integration are separate approvals. Nothing here approves a download, distribution, production use, external post, merge or issue closure.

## Purpose, boundaries, and approvals

The objective is to compare candidate catalog data under one frozen matcher, not to select a matcher or authorize production use. The task supports the catalog and filtering decisions in the [decision log](architecture/decisions.md), especially D172, D173, D175–D177, D180, D181 and D183. The [licensing guidance](licensing.md) applies; metadata screening is neither legal advice nor legal clearance.

Approval boundaries:

- The maintainer approved staged, read-only access to Hushpatch in place for P0 licence/history/structure research, already done. Entry content may be inspected only after this protocol and probes are frozen and committed. Nothing is copied into this repository; committed documents contain aggregates and structure only.
- Read-only metadata web research on alternatives is authorized. No word list may be fetched until the maintainer approves an exact pinned candidate table with revisions and hashes.
- A seeded label-review sample of approximately 60 items is approved before the corpus is frozen.
- Union is the default regional handling, with region retained as data; an initial-release region setting is not approved.
- Catalog adoption, integration, external posts, merge and issue closure are not approved; the maintainer retains those decisions.

These approvals and reservations are recorded in the [approval ledger](#approval-ledger).

## Candidate screen (metadata only)

All facts in this table are **declared / to be verified at a pinned revision**. These are hypotheses for admissibility, not findings or recommendations.

| Candidate | Declared licence | Stated / derived provenance | Declared structure | Known rights / provenance risks | Pre-measurement admissibility hypothesis |
| --- | --- | --- | --- | --- | --- |
| Hushpatch catalog (`src/muteinous/data/wordlist.toml` at `62c55c4d91fcef3f14a592698acd07e5666fb890`) | Hushpatch repository: GPL-3.0 | Predecessor authored by the maintainer; 10 commits, all by maintainer. Header names `monkeyplug` `swears.txt` (BSD-3-Clause) as a starting point and words found in English text of three commercial games; `THIRD_PARTY.md` repeats monkeyplug credit. | 54 `[[word]]` tables; 396 lines. Fields: text, `match` = word/stem/phrase, forms, category = profanity/slur/deity/crude, level = mild/moderate/strong, ambiguous flag. Separate idioms, innocent-phrases and allow tables. Presets are include-rules over category:level. No stable entry IDs; user overrides key on surface text. | Game-text-derived material rights; BSD-3 notice obligations for any monkeyplug-derived portion; GPL-3.0 repository terms versus this project's Apache-2.0 terms. Whether maintainer-authored additions can be relicensed requires confirmation and consent. | Potentially assessable only after pinned verification and rights review; ownership/relicensing and third-party portions remain unresolved. |
| `mmguero/monkeyplug` `swears.txt` | BSD-3-Clause | Word origin unstated. | Flat list. | Upstream item-level provenance is unstated; preserve notice if used. | Potentially assessable after provenance and notice verification. |
| `dsojevic/profanity-list` | MIT | README reportedly says most severity values began as an unclassified default of 3; single commit in the screened metadata. | `en.json`: 434 profanities, 809 matches, 6 tags; severity 1–4 (Mild/Medium/Strong/Severe); tags general, lgbtq, racial, religious, sexual, shock; per-entry exceptions and `allow_partial`. | Verify upstream origins, licence text and whether single-commit history provides adequate traceability. | Potentially assessable subject to G1 provenance verification and explicit adapter. |
| `surge-ai/profanity` | MIT | Word origin unstated. | 1,600+ English entries including variations; up to 3 of 10 categories (sexual anatomy/acts, bodily fluids/excrement, sexual orientation/gender, racial/ethnic, mental disability, physical disability, physical attributes, animal references, religious offense, political); severity is mean of 5 labellers on 1–3, scaled to Mild/Strong/Severe; no exceptions/context. | A Kaggle copy declares CC0, conflicting with the repository's MIT declaration; origin is unstated. | Unknown/conflicting provenance blocks G1 unless resolved or excepted by the maintainer. |
| LDNOOBW English | CC-BY-4.0, Shutterstock | Flat set of approximately 400 entries; criterion described as what one would not suggest people look at. | Flat list. | Secondary sources reportedly call it public domain, conflicting with declared terms; attribution and actual source must be checked. | Potentially assessable with pinned licence/provenance and notice verification. |
| `words/cuss` | MIT | Approximately 1,770 English entries; reported sources include CMU lists, Wikipedia's “List of ethnic slurs” (CC BY-SA, conflicting with MIT label), and contributions. | 0–2 “sureness” rating describes likelihood of use as profanity, not severity; others reportedly describe ratings as arbitrary. | Source data may impose CC BY-SA obligations inconsistent with the repository's MIT label; individual provenance and ratings need review. | Unknown/conflicting upstream provenance blocks G1 unless resolved or excepted. |
| `obscenity` (`jo3-l`) | MIT | English dataset derived from `cuss`. | Whitelist terms and transformer design are matcher references, not a separate catalog. | Inherits the source-provenance question; not a distinct candidate catalog. | Do not treat as an independent catalog; matcher ideas alone are outside this comparison. |
| `better_profanity` | MIT | Default list reportedly referred from an unlicensed Google-profanity-words repository. | Candidate list; details to verify at pinned revision. | Upstream source lacks a declared licence. | Expected to fail G1 absent a maintainer exception and adequate rights evidence. |
| HurtLex | CC BY-NC-SA 4.0 | Multi-category taxonomy of 17 classes. | Taxonomy only is a reference idea; not to be copied or acquired. | NonCommercial and ShareAlike terms conflict with Apache-2.0 distribution. | Excluded on rights; do not acquire or measure. |
| Severity/region references (not catalogs) | Ofcom/Ipsos research (2016, 2021, 2026); NZ Broadcasting Standards Authority survey | UK and NZ public research, respectively. | Severity/context and regional judgments may inform fresh label-guide design; no source terms are copied. | Reuse terms of Ofcom material must be verified before extracting ratings into a local analysis file. | Reference only; do not copy catalogs or ratings without permission and source review. |

Candidate declarations, counts and licences above come from web metadata screened on 2026-12-10 and must be re-verified at a pinned revision before any acquisition request.

## Task contract and reference matcher

The [word-catalog requirements](word-catalog-requirements.md) define data and identity needs for #94 presets/configuration and #95 matching. Evaluate each catalog as **data**—entries, strategies, variants, exclusions, categories, tiers, region and ambiguity—through one frozen reference matcher. Thus candidates are compared, not matchers.

The reference matcher protocol is:

1. Normalize input to Unicode NFC while maintaining an exact mapping from normalized positions to original Unicode code-point offsets.
2. Match case-insensitively using Unicode casefolding.
3. Define a word character as a Unicode letter, digit or combining mark. Apostrophes within a word are word characters. Hyphens separate words; a whole-word candidate does not cross a hyphen unless its declared form explicitly includes that hyphen. Boundaries are determined on normalized text.
4. Support whole-word matching only for the entry text and its explicit variants; explicit stems; and phrases as token sequences separated by flexible whitespace. A stem matches any word that starts with the stem at a word boundary and continues to that word's end (for example, stem `abc` matches `abc`, `abcs` and `abcing`). Infix and suffix-anchored stems are not matched. A whole-word entry matches only its declared text and explicit variants; `-in'`, plural and possessive forms match only when declared as explicit variants. Automatic suffix handling is not part of the reference matcher; if a candidate relies on it, report that as an adapter limitation.
5. Apply explicit exclusions/whitelist phrases to suppress overlapping matches, then resolve remaining overlaps by longest match, earliest start, and catalog order. This is deterministic precedence: exclusion > longest match > earliest start > catalog order.
6. Return spans as zero-based Unicode code-point offsets into the original text, with an exclusive end. Report both evidence span and targeted span where they differ.

Before measurement, write down a native-semantics adapter rule for each candidate. For example, flat lists map to whole-word entries with no variants; dsojevic partial matching maps to explicit stem behavior unless `allow_partial=false`; asterisk repetition is unsupported and reported as such. Do not infer absent fields: record missing information as **absent**. Freeze matcher, adapters, ordering, normalization behavior and harness before TEST is opened.

## Probe corpus protocol

The corpus is synthetic and generic, authored before reading any candidate entries. It contains no game text. This section defines a specification; it does not create or authorize acquisition of a corpus.

| Family | Minimum and purpose |
| --- | --- |
| T1 coverage | At least 400 terms total across DEV+TEST, stratified by category (deity; mild profanity; strong profanity/crude; sexual/anatomical; ethnic/racial slur; other slur: sexual orientation/gender/disability), four tiers (mild, moderate, strong, severe) and region (US, UK/Commonwealth, shared). Each item has an expected minimum preset (`light`, `moderate`, `strict` or `none`) and an `objectionable_in_regions` set. Include benign decoys. |
| T2 variants | At least 400 inflection, spelling, “-in”, apostrophe, hyphen, plural and ASR-style lowercase/unpunctuated forms, each with expected match/no-match. |
| T3 false positives | At least 300 harmless words containing listed strings (Scunthorpe-type), names, homographs and harmless-sense words; plus at least 150 benign running sentences and 3,000 total tokens, scored per 1,000 tokens. |
| T4 ambiguity routing | At least 107 words total across DEV+TEST, each labelled `unconditional` or `contextual`, aligned to the #93 categories deity, profanity-mild, profanity-strong and slur-ambiguous. |
| T5 phrases | At least 60 oaths/idioms labelled for whole-phrase versus single-word target, per D177. |
| T6 rights/provenance rubric | Not a probe corpus: score whether licence text is present and permissive, upstream provenance documented, third-party data included, attribution required, maintainer-owned material present, or game-text-derived material present. |
| T7 structure/identity rubric | Not a probe corpus: score against the [requirements](word-catalog-requirements.md), including machine-readable identity and versioning. |
| T8 cross-region probes | At least 120 terms total across DEV+TEST, benign/mild in one region and objectionable in another; used for union-cost measurement. |

JSONL item schema:

| Field | Meaning |
| --- | --- |
| `id` | Stable unique item identifier. |
| `family` | T1–T8; T6/T7 rubric records are not lexical probes. |
| `split` | `dev` or `test`. |
| `text` or `term` | Probe content; only the applicable field is present. |
| `span` | `[start, end)` zero-based Unicode code-point offsets where applicable. |
| `expected` | Expected result appropriate to family, such as match/no-match, target, tier, or rubric response. |
| `category` | T1/T4 category or `null` when not applicable. |
| `tier` | `mild`, `moderate`, `strong`, `severe`, or `null` when not applicable. |
| `regions` | List of regions applicable to the item. |
| `objectionable_in_regions` | Set of supported regions in which the item is expected to be objectionable; used for T1/T8 union-cost scoring. |
| `expected_preset` | Minimum expected preset for T1; otherwise `null`. |
| `contextual` | Boolean for T4 classification; otherwise `null`. |
| `subtype` | Probe type, such as variant, decoy, phrase, or cross-region. |
| `notes` | Neutral authoring rationale; never contains candidate entries. |
| `underdetermined` | Boolean. If true, retain an author-drafted best label and report separately. |
| `base_id` | T2-only trailing key: id of the T1 item whose base term the form derives from; same split as its base. Absent in other families. |

Items carry family-appropriate keys in protocol order; exactly one of `text`/`term` is present. `regions` is a one-element list holding the stratum (`us`, `uk` or `shared`), or an empty list where not applicable. `objectionable_in_regions` is a sorted subset of `[uk, us]`. Expected-value formats: T1/T2/T3/T8 `expected` is `match` or `no-match`; T4 is `contextual` or `unconditional`; T5 is an object `{target: phrase|word, target_span: [start,end]}`.

DEV is for adapter and threshold development. TEST is frozen and never tuned against. Every minimum TEST cell size below applies to the TEST split only. Family minima in the probe table are totals across DEV+TEST, with DEV containing at least 25% of each family's total. The minimums are mutually satisfiable: T1 needs at least 240 TEST items because its six category cells each require 40 (the four tier cells also require 40 each); its 400-item family minimum accommodates these cells and DEV share. T2's 400-item family minimum accommodates at least 40 positive TEST forms and a 25% DEV share. T3's separate family minima are at least 300 words and at least 150 sentences, or 450 items total; its 3,000-token floor applies across the corpus and TEST sentences specifically contain at least 2,000 benign tokens, providing at least two 1,000-token scoring units. T4's at least 100-item family minimum must be at least 107 in practice to fit its TEST cells and the 25% DEV share. T8's 120-item family minimum accommodates at least 40 TEST items in each of its two region-pair directions (80 TEST items total) and at least 25% DEV.

Minimum TEST cell sizes: at least 40 items for each T1 tier and each T1 category; at least 40 T4 contextual and 40 unconditional items; at least 40 positive T2 forms; at least 40 T8 TEST items in each direction: benign in US/objectionable in UK/Commonwealth, and benign in UK/Commonwealth/objectionable in US. A T8 direction with fewer than 40 TEST items is reported as counts only. Other smaller cells report counts only, not rates. Where `n >= 40`, report Wilson 95% intervals using `z=1.96` and

`(p̂ + z²/(2n) ± z√(p̂(1-p̂)/n + z²/(4n²))) / (1+z²/n)`.

Use the lower confidence bound for gated recall when the cell is large enough; authored items may be clustered, so Wilson intervals do not guarantee independent effective sample size.

## Label guide and review

Tiers express the authored judgment of likely offensiveness, not an objective universal scale:

- **Mild:** commonly low-intensity or context-dependent language; ordinary benign senses are frequent.
- **Moderate:** clearly coarse or insulting in many uses, but materially less severe than strong abuse.
- **Strong:** highly offensive or degrading language, including severe vulgarity and targeted abuse.
- **Severe:** especially harmful or socially stigmatizing abuse; a high-severity subset of strong language.

These criteria are freshly written, informed by the general idea of broadcast-standards tiers; no source table is copied.

The provisional preset membership rule being **tested**, not decided, is: Light includes strong and severe items plus slurs; Moderate adds moderate items; Strict adds mild items and deity exclamations. Items not in a preset have minimum preset `none`. This is an evaluation hypothesis only.

For the initial-release assumption, supported regions are US and UK/Commonwealth. Region is data; default evaluation uses the union: a term is in the union if it is objectionable in any supported region. This assumption is not a final product decision. Contextual means classification depends materially on use/context; unconditional means its classification does not. Preserve exact-occurrence identity: labels attach to the specific occurrence and span, not merely its surface form.

### Amendment record

The label-review round is pending: approximately 60 seeded-random items, stratified by family, category, tier, region and probe type. Rulings amend this guide before corpus freeze. Report agreement as a statistic about the **first draft**, not final accuracy. Corpus labels are author-drafted with maintainer review, not independent ground truth.

## Metrics and frozen decision gates

The following numeric gates are frozen for planning and may be adjusted only by the maintainer before measurement. They are stated here once; other sections refer to them.

1. **G1 rights (hard pass/fail):** permissive licence (MIT, BSD, Apache, CC0, or CC-BY with notice) or maintainer-owned material; no NC/SA/ND terms. Unknown, unstated or conflicting upstream provenance is “not admissible without maintainer exception.” Passing G1 is not legal clearance.
2. **G2 recall by tier on T1 TEST:** severe and slur at least 0.95; strong at least 0.90; moderate at least 0.85; mild and deity at least 0.75. Report Wilson 95% intervals. A tier cell under 40 is counts only; judge on the lower bound only when `n >= 40`.
3. **G3 false positives:** at most 1% on T3 word families; at most 1 hit per 1,000 tokens on benign sentences; zero Scunthorpe-type hits unless a candidate declares an exclusion covering them.
4. **G4 severity agreement on overlapping terms:** at least 70% exact tier and at least 95% within one tier versus this label guide.
5. **G5 variants:** at least 90% of required positive T2 forms matched through declared variants/strategy.
6. **G6 contextual flag:** T4 recall at least 0.90 and precision at least 0.70.
7. **G7 structure/identity fit:** stable or derivable machine-readable entry IDs and versioning, consistent with the requirements document.

Region is reported, not gated. For each supported listener region `R` and each preset `P` in `{light, moderate, strict}`, calculate `over-censoring share(R, P)` as the number of distinct TEST terms from T1 and T8 combined that the candidate catalog matches in a union evaluation of `P` and whose expected `objectionable_in_regions` set does not include `R`, divided by the number of distinct TEST terms the catalog matches in that union evaluation of `P`. Report Wilson 95% intervals when the denominator is at least 40; otherwise report counts only. If this share exceeds 5% for any region and preset for the leading candidate(s), the report must recommend considering a region setting (option 2 in the maintainer decision of 2026-12-10) and state the measured share. This 5% threshold is proposed and maintainer-adjustable before measurement.

A candidate is **qualified-for-recommendation** only if it passes G1, G7 and G2–G6. Failure means “did not meet this protocol,” not that a candidate is categorically unsuitable. Compare aggregates only; committed documents must not include per-entry candidate content. Ties favor the smaller, cleaner option. The final report must choose and evidence-limit one outcome: (a) adopt hardened Hushpatch catalog, (b) adopt an external base, (c) author a project catalog using candidates only as cross-checks, or (d) hybrid.

## Comparison dimensions

| Dimension | Probe family / gate |
| --- | --- |
| Provenance and redistribution rights | T6 / G1 |
| Completeness and coverage | T1 / G2 |
| Severity | T1 / G4 |
| Categories | T1 / G2; T7 / G7 |
| Region | T8 and regional T1 reporting; not gated |
| Variants | T2 / G5 |
| Exclusions and false positives | T3 / G3 |
| Ambiguity routing | T4 / G6 |
| Identity and structure | T7 / G7 |

## Reproducibility record

For any later results, record exact candidate revision, per-file SHA-256, licence-text hash, adapter-rule version, probe-corpus hash, seeds, harness commit, environment, exact commands, aggregate results and limitations. Record manifest-style fields aligned with D144 and D180: catalog identity/version belongs in the filtering-input validity signature. Retain detailed work records without publishing candidate entry lists.

## Open items and limits

Synthetic probes are not real-dialogue evidence. No real game text is used (D132, D133). Rights evidence is not legal clearance; see [licensing guidance](licensing.md).

Open items:

1. Is the maintainer sole copyright holder of Hushpatch's own additions and willing to relicense them under Apache-2.0 if adopted?
2. What are Ofcom material reuse terms?
3. Should false-positive rates use public-domain benign text or synthetic text only?
4. Is US and UK/Commonwealth the correct default supported-regions assumption?
5. Is posting coordination notes on #94/#95 permitted?
6. What rights apply to game-text-derived words?

## Approval ledger

| Approval / reservation | Maintainer instruction, 2026-12-10 session |
| --- | --- |
| Hushpatch access | Staged read-only in place for P0 licence/history/structure only; already done. Entry content only after protocol and probes are frozen and committed. Nothing copied into repository; documents carry aggregates/structure only. |
| Alternatives research | Read-only metadata web research authorized. No word list fetched until maintainer approves an exact pinned candidate table with revisions and hashes. |
| Label review | One seeded sample round of approximately 60 items before freeze. |
| Regional handling | Union default; region is data only. No initial-release region setting approved. |
| Adoption and integration | **Not approved; maintainer retains decision.** |
| External posts | **Not approved; maintainer retains decision.** |
| Merge and closure | **Not approved; maintainer retains decision.** |
