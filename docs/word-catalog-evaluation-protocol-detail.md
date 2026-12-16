# Word-catalog comparative evaluation protocol — protocol detail

> **Current direction (2026-12-11):** The maintainer-approved [regional catalog and qualification amendment](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) supersedes the earlier research-only decisions in its stated scope. The original research, exposure history and old measurements remain historical; no formal qualification or catalog admission has occurred.

**Historical protocol:** for new qualification follow [the revised protocol](word-catalog-qualification.md). The numeric thresholds and sample rules below document PR #149's historical evaluation; superseded directions are retained for audit, not reused as gates.

[Parent record and current limitations](word-catalog-evaluation.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

## Task contract and reference matcher

The [word-catalog requirements](word-catalog-requirements.md) define data and identity needs relevant to the merged #94 configuration work and the still-outstanding #95 matcher work; #94's merge does not select or adopt a catalog. Evaluate each catalog as **data**—entries, strategies, variants, exclusions, categories, tiers, region and ambiguity—through a reference matcher to be frozen before valid final evaluation. Thus candidates are compared, not matchers.

The reference matcher protocol is:

1. Normalize input to Unicode NFC while maintaining an exact mapping from normalized positions to original Unicode code-point offsets.
2. Match case-insensitively using Unicode casefolding.
3. Define a word character as a Unicode letter, digit or combining mark. Apostrophes within a word are word characters. Hyphens separate words; a whole-word candidate does not cross a hyphen unless its declared form explicitly includes that hyphen. Boundaries are determined on normalized text.
4. Support whole-word matching only for the entry text and its explicit variants; explicit stems; and phrases as token sequences separated by flexible whitespace. A stem matches any word that starts with the stem at a word boundary and continues to that word's end (for example, stem `abc` matches `abc`, `abcs` and `abcing`). Infix and suffix-anchored stems are not matched. A whole-word entry matches only its declared text and explicit variants; `-in'`, plural and possessive forms match only when declared as explicit variants. Automatic suffix handling is not part of the reference matcher; if a candidate relies on it, report that as an adapter limitation.
5. Apply explicit exclusions/whitelist phrases to suppress overlapping matches, then resolve remaining overlaps by longest match, earliest start, and catalog order. This is deterministic precedence: exclusion > longest match > earliest start > catalog order.
6. Return spans as zero-based Unicode code-point offsets into the original text, with an exclusive end. Report both evidence span and targeted span where they differ.

Before measurement, write down a native-semantics adapter rule for each candidate. For example, flat lists map to whole-word entries with no variants; dsojevic partial matching maps to explicit stem behavior unless `allow_partial=false`; asterisk repetition is unsupported and reported as such. Do not infer absent fields: record missing information as **absent**. Freeze matcher, adapters, ordering, normalization behavior and harness before TEST is opened.

## Probe corpus protocol

The original v1 probes were synthetically authored and reviewed before candidate entries were consulted; no candidate files were consulted during that authorship or either label-review round. The corpus contains no game text or copied candidate entries. The later approved candidate loading and TEST exposure are recorded below; the original authorship chronology does not imply that the current v2 draft has a clean held-out T1 TEST split.

| Family | Minimum and purpose |
| --- | --- |
| T1 coverage | At least 400 terms total across DEV+TEST, stratified by category (deity; mild profanity; strong profanity/crude; sexual/anatomical; ethnic/racial slur; other slur: sexual orientation/gender/disability), four tiers (mild, moderate, strong, severe) and region (US, UK/Commonwealth, shared). Each item has an expected minimum preset (`light`, `moderate`, `strict` or `none`) and an `objectionable_in_regions` set. Include benign decoys. |
| T2 variants | At least 400 inflection, spelling, “-in”, apostrophe, hyphen, plural and ASR-style lowercase/unpunctuated forms, each with expected match/no-match. |
| T3 false positives | At least 300 harmless words containing listed strings (Scunthorpe-type), names, homographs and harmless-sense words; plus at least 150 benign running sentences and 3,000 total tokens, scored per 1,000 tokens. |
| T4 ambiguity routing | At least 107 words total across DEV+TEST, each labelled `unconditional` or `contextual`, aligned to the #93 categories deity, profanity-mild, profanity-strong and slur-ambiguous. The 107 minimum is derived from 40 TEST items in each of the two cells plus DEV at least 25% of the total. |
| T5 phrases | At least 60 oaths/idioms labelled for whole-phrase versus single-word target, per D177. |
| T6 rights/provenance rubric | Not a probe corpus: score whether licence text is present and permissive, upstream provenance documented, third-party data included, attribution required, maintainer-owned material present, or game-text-derived material present. |
| T7 structure/identity rubric | Not a probe corpus: score against the [requirements](word-catalog-requirements.md), including machine-readable identity and versioning. |
| T8 cross-region probes | Target: at least 120 terms total across DEV+TEST and at least 40 TEST items per direction, benign/mild in one region and objectionable in another. Region analysis pools T1 and T8 and partitions items by `objectionable_in_regions` into uk-only, us-only and both; see Known deviations. |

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
| `objectionable_in_regions` | Set of supported regions in which the item is expected to be objectionable; used for T1/T8 regional reporting. |
| `expected_preset` | Minimum expected preset for T1; otherwise `null`. |
| `contextual` | Boolean for T4 classification; otherwise `null`. |
| `subtype` | Probe type, such as variant, decoy, phrase, or cross-region. |
| `notes` | Neutral authoring rationale; never contains candidate entries. |
| `underdetermined` | Boolean. If true, retain an author-drafted best label and report separately. |
| `base_id` | T2-only trailing key: id of the T1 item whose base term the form derives from; same split as its base. Absent in other families. |

Items carry family-appropriate keys in protocol order; exactly one of `text`/`term` is present. `regions` is a one-element list holding the stratum (`us`, `uk` or `shared`), or an empty list where not applicable. `objectionable_in_regions` is a sorted subset of `[uk, us]`. Expected-value formats: T1/T2/T3/T8 `expected` is `match` or `no-match`; T4 is `contextual` or `unconditional`; T5 is an object `{target: phrase|word, target_span: [start,end]}`.

DEV is for adapter and threshold development. Historically, v1 TEST aggregates were inadvertently exposed while the harness was unfrozen; v1 is therefore not a clean independent final check. The current v2 draft is also unfrozen and retains those exposed T1 TEST rows only temporarily for bookkeeping, so it cannot support clean G2. Any future holdout must be independently authored, with residual dependence reported, and must not be tuned against. Every minimum TEST cell size below applies to the TEST split only. Family minima in the probe table are totals across DEV+TEST, with DEV containing at least 25% of each family's total. The minimums are mutually satisfiable: T1 needs at least 240 TEST items because its six category cells each require 40 (the four tier cells also require 40 each); its 400-item family minimum accommodates these cells and DEV share. T2's 400-item family minimum accommodates at least 40 positive TEST forms and a 25% DEV share. T3's separate family minima are at least 300 words and at least 150 sentences, or 450 items total; its 3,000-token floor applies across the corpus and TEST sentences specifically contain at least 2,000 benign tokens, providing at least two 1,000-token scoring units. T4's at least 100-item family minimum must be at least 107 in practice to fit its TEST cells and the 25% DEV share. T8's 120-item total and 40 TEST items per direction are authoring targets; the actual corpus is reported under Known deviations.

Minimum TEST cell sizes: at least 40 items for each T1 tier and each T1 category; at least 40 T4 contextual and 40 unconditional items; at least 40 positive T2 forms. T8's 40 TEST items in each direction (benign in US/objectionable in UK/Commonwealth, and benign in UK/Commonwealth/objectionable in US) are targets, not protocol gates; report counts for both directions, including an empty direction. Region analysis pools T1 and T8, partitioned by each item's `objectionable_in_regions` set (uk-only, us-only, both). Other smaller cells report counts only, not rates. Where `n >= 40`, report Wilson 95% intervals using `z=1.96` and

`(p̂ + z²/(2n) ± z√(p̂(1-p̂)/n + z²/(4n²))) / (1+z²/n)`.

Use the lower confidence bound for gated recall when the cell is large enough; authored items may be clustered, so Wilson intervals do not guarantee independent effective sample size.

Known deviations: T8 has 32 items (25 TEST, 7 DEV), all in the us-benign-uk-objectionable direction; the uk-benign-us-objectionable direction has 0 items. The empty direction is a finding; T8 total, directional TEST, and DEV-share size requirements are targets rather than gates, and regional analysis pools T1 and T8 by objectionable-region set. T2 has 400 items and meets its protocol minimum; 10 spelling-variant items (against an internal authoring target of 15), 9 inflection-er items and 13 adverb-adjective items are descriptive subtype counts, not protocol gates. T2's 40 positive TEST minimum remains met. T4 has 118 items against a derived minimum of 107 (40+40 TEST cells and DEV at least 25%). T1 TEST severe tier is exactly 40, with no margin in historical v1. T5 has 74 total oath/idiom items, meeting the protocol minimum of 60. It includes 29 phrase targets and 13 oath-subtype items; the cited 25 phrase / 12 oath figures are internal authoring targets recorded with v1, not requirements or gates in this protocol. Current-draft counts-only validation reports 3,064 benign-sentence tokens across T3, meeting the 3,000 corpus-wide floor; TEST has 2,180 tokens and meets its 2,000-token floor. Ten synthetic benign DEV sentences (129 whitespace-separated words) were added to the present draft; they have not had human review. Replacement T1 drafting/authoring is blocked; no fresh T1 examples have been created. The exposed T1 TEST rows remain in v2 only temporarily for draft bookkeeping and cannot support clean G2. Their future migration or relabelling scheme has not been decided. The [fixture README](../tests/fixtures/word_catalog_eval/README.md) reports current-draft counts and hashes.

## Label guide and review

Tiers express the authored judgment of likely offensiveness, not an objective universal scale:

- **Mild:** commonly low-intensity or context-dependent language; ordinary benign senses are frequent.
- **Moderate:** clearly coarse or insulting in many uses, but materially less severe than strong abuse.
- **Strong:** highly offensive or degrading language, including severe vulgarity and targeted abuse.
- **Severe:** especially harmful or socially stigmatizing abuse; a high-severity subset of strong language.

These tier descriptions are authored for this protocol, use conventional severity vocabulary, and are informed by broad broadcast-standards tiering; they are not claimed to be novel. No candidate entries or source table were copied.

The provisional preset membership rule being **tested**, not decided, is: Light includes strong and severe items plus slurs; Moderate adds moderate items; Strict adds mild items and deity exclamations. Items not in a preset have minimum preset `none`. This is an evaluation hypothesis only.

For this research, supported regions are US and UK/Commonwealth. A term is objectionable in a region if a typical listener there would find it so. Presets are evaluated over the listener's selected regions; by default this is the user's own region, and other regions can be enabled or disabled globally and per content. "Union" means all supported regions selected and is retained only as the all-regions evaluation view. Selectable regional filtering is maintainer direction for this research, pending a D172 amendment decision. Contextual means classification depends materially on use/context; unconditional means its classification does not. Preserve exact-occurrence identity: labels attach to the specific occurrence and span, not merely its surface form.

### Amendment record

Review round 1 used seed 9401 and n=60 sampled by `benchmarks/word_catalog/review_sample.py`: 32 agree, 7 disagree and 21 unsure (32/60 = 53.3%). Round 2 used seed 9402 and n=60, excluding round-1 IDs and including changed/new items (`bummer`, `scumbag`, and 12 new T5 phrases): 51 agree, 5 disagree and 4 unsure (51/60 = 85.0%). These statistics describe the **first drafts**, not final accuracy; round 2 included 14 coordinator-selected items and was not a random sample. UK/Commonwealth-leaning tier and region labels remain author-only and unvalidated by a human reviewer.

Round-1 rulings applied: removed `screwup` and `screwed` with their T2 forms (`screw` is not censored); changed `bummer` to a decoy; removed a T5 phrase without objectionable vocabulary; lowered `scumbag` to mild/strict and re-copied its T2 rows; removed the arsenal T2 negative; kept the knobbly negative. The T5 repair removed 33 of 84 mild euphemisms lacking an objectionable word, replaced them with items containing objectionable vocabulary, and added validator rejection for that class.

Round-2 rulings applied: removed T5 “made a dog's dinner of”; T4 `heaven`; T8 `spunk`; T1 `crotch` and its T2 forms; and T1 `freaking` with its T2 forms, including the `freakish` negative. The latter is a minced oath, not censored vocabulary. The same rationale removed five T5 phrases relying only on `heaven` or `freaking`: “For heaven's sake”, “Good heavens”, “For the love of heaven”, “By heaven”, and “freaking tired”. One T2 positive was added to restore the 400-row minimum. `scumbag` remains lowered to mild; `bastard` and “a load of crap” remain as authored after unsure/mild review.

Corpus v1 was frozen at commit `78fb150`, with SHA-256 `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc`. That v1 hash is historical and does not identify the current working draft. The separate T1 term `heavenly` (deity, mild) was not ruled on and remains open for review.

**Correction to the TEST history and breach timeline:** After v1 froze at `78fb150`, five approved pinned external candidate data files and their verified `LICENSE`/`README` files, plus Hushpatch read in place at `62c55c4d91fcef3f14a592698acd07e5666fb890`, were loaded for research. Initial DEV scoring followed. Before the harness freeze, a coordinator aggregate sanity script ran `find` over T1 positive rows from **both DEV and TEST** against all six catalogs. It generated pooled counts per tier and a catalog union. This violated the protocol rule barring TEST use before the matcher, adapters and harness are frozen, exposing T1 TEST aggregate results. A later exploratory all-splits run scored T1 look-alike decoys in both splits (15 DEV and 38 TEST); the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). No other family's TEST rows were scored in that run. The formal TEST runner was never used; to the best of observed evidence, no other family was scored on TEST. After this exposure, independent code review led to substantive corrections to the adapters, runner, scorer, validation, and freezing safeguards. The corrected code is committed in a checkpoint, but the matcher, adapters, runner, scorer, validation and freezing safeguards remain unfrozen. Frozen planning thresholds are distinct: no candidate TEST aggregates were rerun to tune the corrections, while DEV was rerun. Prior versions stated “TEST has not been opened” / “TEST not yet opened”; those claims were wrong and are retained here to record the historical error. The T1 exposure invalidates v1 as a clean independent G2 check; this was not a valid formal TEST run.

The corpus is now a v2 DRAFT and not frozen. It includes ten additional synthetic benign DEV sentences, but no fresh T1 examples; the new rows have not had human review. Replacement T1 drafting/authoring is blocked. The exposed v1 T1 TEST rows are retained only temporarily for draft bookkeeping, are not fit for clean G2, and no precise migration or relabelling scheme has been decided. Any future holdout must be independently authored, with all residual dependence reported. Current draft counts and hashes are in the [fixture README](../tests/fixtures/word_catalog_eval/README.md). No candidate was adopted and no valid formal TEST run occurred.

## Metrics and frozen decision gates

The following numeric thresholds are frozen planning decisions and may be adjusted only by the maintainer before measurement. This does not mean the matcher, adapter rules, runner, scorer, validation or freezing safeguards were frozen; those rules were revised after TEST exposure as described above. The thresholds are stated here once; other sections refer to them.

1. **G1 rights (hard pass/fail):** permissive licence (MIT, BSD, Apache, CC0, or CC-BY with notice) or maintainer-owned material; no NC/SA/ND terms. Unknown, unstated or conflicting upstream provenance is “not admissible without maintainer exception.” Passing G1 is not legal clearance.
2. **G2 recall by tier on T1 TEST:** severe and slur at least 0.95; strong at least 0.90; moderate at least 0.85; mild and deity at least 0.75. Report Wilson 95% intervals. A tier cell under 40 is counts only; judge on the lower bound only when `n >= 40`.
3. **G3 false positives:** at most 1% on T3 word families; at most 1 hit per 1,000 tokens on benign sentences; zero Scunthorpe-type hits unless a candidate declares an exclusion covering them.
4. **G4 severity agreement on overlapping terms:** at least 70% exact tier and at least 95% within one tier versus this label guide.
5. **G5 variants:** at least 90% of required positive T2 forms matched through declared variants/strategy.
6. **G6 contextual flag:** T4 recall at least 0.90 and precision at least 0.70.
7. **G7 structure/identity fit:** stable or derivable machine-readable entry IDs and versioning, consistent with the requirements document.

Informational planning arithmetic, not a gate change or authoring approval: using Wilson's lower bound with `z=1.96`, a cell needs 73/73 matches to reach a 0.95 lower bound; even 40/40 cannot reach it. Thus 73 is a practical authoring target for a severe/slur cell, not a protocol minimum or permission to invent examples.

Region is reported, not gated. For each supported listener region `R` in `{us, uk}`, report recall on T1/T8 TEST items whose `objectionable_in_regions` contains `R`, with Wilson intervals (counts only when `n < 40`). Also report the all-regions over-censoring share for `R`: the share of the catalog's matched TEST terms in a preset's all-regions evaluation that are not objectionable in `R`. These metrics are reported, not gated. If the share exceeds 5%, call out that a catalog evaluated with all regions selected over-censors for that region, so region selection matters; 5% is a proposed reporting threshold, not a gate or an escalation. A candidate lacking per-entry region data cannot support region selection by itself: record `region data: present/absent` under T7 (reported, not gated). Absence means the project must author or augment region data, which counts toward recommendation outcomes (c) or (d).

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

